import concurrent.futures
import http.client
import json
import threading
from pathlib import Path

import pytest

from music_explorer import ExplorerServer
from music_explorer.data import FeedbackConflict, FeedbackStore, catalog_records, strict_json
from music_explorer.demo import create_demo


@pytest.fixture
def running(tmp_path):
    demo = create_demo(tmp_path / "demo")
    server = ExplorerServer(demo["catalog"], demo["recommendations"], demo["feedback"], port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, demo
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def request(server, method="GET", path="/api/state", body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    supplied = dict(headers or {})
    if body is not None and not isinstance(body, (bytes, str)):
        body = json.dumps(body)
        supplied.setdefault("Content-Type", "application/json")
    connection.request(method, path, body=body, headers=supplied)
    response = connection.getresponse()
    data = response.read()
    content_type = response.getheader("Content-Type")
    result = (
        response.status,
        json.loads(data) if content_type.startswith("application/json") else data,
    )
    connection.close()
    return result


def test_real_local_http_and_packaged_assets(running):
    server, _ = running
    assert server.server_address[0] == "127.0.0.1"
    status, state = request(server)
    assert status == 200
    assert len(state["catalog"]) == 12
    assert len(state["recommendations"]["recommendations"]) == 8
    assert request(server, path="/health")[1]["status"] == "ok"
    for route in ("/", "/app.js", "/styles.css"):
        status, body = request(server, path=route)
        assert status == 200 and len(body) > 100
    for path in ("/../LICENSE", "/%2e%2e/README.md", "/private/catalog.json"):
        assert request(server, path=path)[0] == 404


def test_host_origin_and_request_bounds(running):
    server, _ = running
    payload = {"recording_id": "synthetic:1", "event": "like"}
    assert request(server, headers={"Host": "attacker.invalid"})[0] == 403
    assert request(server, headers={"Origin": "https://attacker.invalid"})[0] == 403
    assert request(server, "POST", "/api/feedback", payload)[0] == 403
    assert (
        request(
            server,
            "POST",
            "/api/feedback",
            payload,
            {"Origin": f"http://localhost:{server.server_address[1]}"},
        )[0]
        == 403
    )
    origin = {"Origin": server.url}
    assert (
        request(
            server,
            "POST",
            "/api/feedback",
            b"a" * 17000,
            origin | {"Content-Type": "application/json"},
        )[0]
        == 413
    )
    assert (
        request(
            server, "POST", "/api/feedback", "text/plain", origin | {"Content-Type": "text/plain"}
        )[0]
        == 415
    )
    assert (
        request(
            server,
            "POST",
            "/api/feedback",
            b'{"event":NaN}',
            origin | {"Content-Type": "application/json"},
        )[0]
        == 400
    )


def test_feedback_is_local_idempotent_and_ignores_opaque_fields(running):
    server, demo = running
    payload = {
        "recording_id": "synthetic:1",
        "event": "like",
        "event_id": "request-1",
        "unused_private_field": "not persisted",
    }
    headers = {"Origin": server.url}
    first_status, first = request(server, "POST", "/api/feedback", payload, headers)
    retry_status, retry = request(server, "POST", "/api/feedback", payload, headers)
    assert first_status == 201 and retry_status == 200
    assert first["event"] == retry["event"]
    assert first["event"]["occurred_at"].endswith("Z")
    assert first["event"]["schema_version"] == "1.0.0"
    lines = Path(demo["feedback"]).read_text().splitlines()
    assert len(lines) == 1 and "unused_private_field" not in lines[0]
    assert (
        request(server, "POST", "/api/feedback", payload | {"event": "dislike"}, headers)[0] == 409
    )
    assert (
        request(server, "POST", "/api/feedback", payload | {"recording_id": "unknown"}, headers)[0]
        == 400
    )
    assert request(server, "POST", "/api/feedback", payload | {"event": {}}, headers)[0] == 400


def test_concurrent_writers_share_idempotency_lock(tmp_path):
    path = tmp_path / "events.jsonl"
    stores = [FeedbackStore(path), FeedbackStore(path)]
    payload = {"recording_id": "r1", "event": "not_now", "event_id": "same-request"}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda i: stores[i % 2].append(payload, {"r1"}), range(16)))
    assert sum(created for _, created in results) == 1
    assert len(path.read_text().splitlines()) == 1
    assert all(result[0]["event"] == "not_now" for result in results)
    with pytest.raises(FeedbackConflict):
        FeedbackStore(path).append(payload | {"event": "dislike"}, {"r1"})


def test_invalid_catalog_and_json_are_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        strict_json('{"x":1,"x":2}')
    with pytest.raises(ValueError, match="Non-finite"):
        strict_json('{"x":Infinity}')
    with pytest.raises(ValueError):
        catalog_records(
            [
                {
                    "schema_version": "1.0.0",
                    "recording_id": "r1",
                    "title": "Track",
                    "artists": ["Artist"],
                    "duration_seconds": float("nan"),
                }
            ]
        )


def test_allowlisted_display_data_has_no_arbitrary_metadata(tmp_path):
    demo = create_demo(tmp_path / "demo")
    records = json.loads(Path(demo["catalog"]).read_text())
    records[0]["account_token"] = "synthetic-do-not-return"
    records[0]["features"].update(
        {"key_name": "C#", "mode": 0, "opaque_feature": {"private": "ignored"}}
    )
    records[0]["analysis_source"] = {"provider": "qobuz", "provider_id": "123"}
    display = catalog_records(records)
    assert "account_token" not in display[0]
    assert display[0]["analysis_source"]["provider_id"] == "123"
    assert display[0]["features"]["key_name"] == "C#"
    assert display[0]["features"]["mode"] == 0
    assert "opaque_feature" not in display[0]["features"]


def test_bad_recommendations_and_symlinked_feedback_do_not_start(tmp_path):
    demo = create_demo(tmp_path / "demo")
    path = Path(demo["recommendations"])
    value = json.loads(path.read_text())
    value["recommendations"][0]["recording_id"] = "unknown"
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="unknown"):
        ExplorerServer(demo["catalog"], path, demo["feedback"], port=0)
    target = tmp_path / "target"
    target.write_text("")
    link = tmp_path / "link.jsonl"
    link.symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        FeedbackStore(link)


def test_existing_invalid_log_is_not_silently_overwritten(tmp_path):
    path = tmp_path / "events.jsonl"
    path.write_text('{"broken":true}\n')
    before = path.read_bytes()
    with pytest.raises(ValueError):
        FeedbackStore(path)
    assert path.read_bytes() == before


def test_failed_feedback_flush_does_not_leave_an_unacknowledged_line(tmp_path, monkeypatch):
    import music_explorer.data as data

    path = tmp_path / "events.jsonl"
    store = FeedbackStore(path)

    def unavailable_disk(_):
        raise OSError("synthetic storage failure")

    monkeypatch.setattr(data.os, "fsync", unavailable_disk)
    with pytest.raises(OSError):
        store.append({"recording_id": "r1", "event": "like", "event_id": "failed"}, {"r1"})
    assert path.read_bytes() == b""
    assert "failed" not in store.events
