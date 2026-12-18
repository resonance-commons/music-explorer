"""Validate explicit local snapshots and append private feedback safely."""

import json
import math
import os
import re
import threading
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
FEEDBACK_EVENTS = frozenset({"like", "dislike", "not_now"})
NUMERIC_FEATURES = frozenset(
    {
        "tempo_bpm",
        "rms_dbfs",
        "crest_factor_db",
        "rms_range_db",
        "centroid_hz",
        "flatness",
        "onsets_per_second",
        "beat_interval_cv",
        "chroma_entropy",
        "acousticness",
        "danceability",
        "instrumentalness",
        "valence",
        "arousal",
        "music_presence",
        "speech_presence",
        "singing_presence",
        "applause_presence",
        "cheering_presence",
    }
)


def strict_json(text):
    def reject(_):
        raise ValueError("Non-finite JSON is invalid")

    def object_pairs(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("Duplicate JSON field")
            value[key] = item
        return value

    try:
        return json.loads(text, parse_constant=reject, object_pairs_hook=object_pairs)
    except RecursionError as error:
        raise ValueError("JSON nesting is too deep") from error


def _text(value, field, *, maximum=500, nullable=False):
    if nullable and value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"Invalid {field}")
    return value


def _number(value, field, *, nullable=False):
    if nullable and value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f"Invalid {field}")
    try:
        if not math.isfinite(value):
            raise ValueError(f"Invalid {field}")
    except OverflowError as error:
        raise ValueError(f"Invalid {field}") from error
    return value


def load_json(path):
    source = Path(path)
    if source.stat().st_size > MAX_SNAPSHOT_BYTES:
        raise ValueError("Snapshot exceeds the 64 MiB limit")
    return strict_json(source.read_text(encoding="utf-8"))


def catalog_records(value):
    """Return safe display fields, not arbitrary credentials or model internals."""
    items = value.get("recordings") if isinstance(value, dict) else value
    if not isinstance(items, list):
        raise ValueError("Catalog must be an array or a recordings envelope")
    result, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or item.get("schema_version") != "1.0.0":
            raise ValueError("Expected recording schema 1.0.0")
        rid = _text(item.get("recording_id"), "recording_id", maximum=200)
        if rid in seen:
            raise ValueError("Duplicate recording_id")
        seen.add(rid)
        artists = item.get("artists")
        genres = item.get("genres", [])
        if not isinstance(artists, list) or not artists or not isinstance(genres, list):
            raise ValueError("Artists and genres must be arrays; at least one artist is required")
        artists = [_text(a, "artist", maximum=200) for a in artists]
        genres = [_text(g, "genre", maximum=200) for g in genres]
        available = item.get("available")
        if available is not None and type(available) is not bool:
            raise ValueError("Availability must be true, false or null")
        duration = _number(item.get("duration_seconds"), "duration_seconds", nullable=True)
        if duration is not None and duration <= 0:
            raise ValueError("Duration must be positive")
        features = item.get("features", {})
        if not isinstance(features, dict):
            raise ValueError("Features must be an object")
        display_features = {
            key: _number(number, key, nullable=True)
            for key, number in features.items()
            if key in NUMERIC_FEATURES
        }
        if "key_name" in features:
            display_features["key_name"] = _text(
                features["key_name"], "key_name", maximum=20, nullable=True
            )
        if "mode" in features:
            mode = features["mode"]
            if mode is not None and (type(mode) is not int or mode not in (0, 1)):
                raise ValueError("Mode must be 0 (minor), 1 (major) or null")
            display_features["mode"] = mode
        provider_ids = item.get("provider_ids", {})
        if not isinstance(provider_ids, dict):
            raise ValueError("provider_ids must be an object")
        providers = {}
        for provider, identifiers in provider_ids.items():
            _text(provider, "provider", maximum=50)
            if not re.fullmatch(r"[a-z][a-z0-9_-]*", provider):
                raise ValueError("Invalid provider name")
            if not isinstance(identifiers, list):
                raise ValueError("Provider identifiers must be arrays")
            providers[provider] = [
                _text(v, "provider identifier", maximum=200) for v in identifiers
            ]
        source = item.get("analysis_source")
        if source is not None:
            if not isinstance(source, dict):
                raise ValueError("analysis_source must be an object or null")
            source = {
                "provider": _text(source.get("provider"), "analysis source provider", maximum=50),
                "provider_id": _text(
                    source.get("provider_id"), "analysis source identifier", maximum=200
                ),
            }
            if not re.fullmatch(r"[a-z][a-z0-9_-]*", source["provider"]):
                raise ValueError("Invalid analysis source provider")
        result.append(
            {
                "schema_version": "1.0.0",
                "recording_id": rid,
                "title": _text(item.get("title"), "title"),
                "artists": artists,
                "album": _text(item.get("album"), "album", nullable=True),
                "duration_seconds": duration,
                "available": available,
                "genres": genres,
                "provider_ids": providers,
                "analysis_source": source,
                "features": display_features,
            }
        )
    return result


def recommendation_snapshot(value, recording_ids):
    if not isinstance(value, dict) or value.get("schema_version") != "1.0.0":
        raise ValueError("Expected recommendation schema 1.0.0")
    _text(value.get("space_id"), "space_id")
    if type(value.get("dimensions")) is not int or value["dimensions"] <= 0:
        raise ValueError("Invalid embedding dimensions")
    items = value.get("recommendations")
    if not isinstance(items, list):
        raise ValueError("Recommendations must be an array")
    result, seen, ranks = [], set(), set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Invalid recommendation")
        rid = _text(item.get("recording_id"), "recording_id", maximum=200)
        if rid not in recording_ids or rid in seen:
            raise ValueError("Recommendation references an unknown or duplicate recording")
        rank = item.get("rank")
        if type(rank) is not int or rank <= 0 or rank in ranks:
            raise ValueError("Recommendation ranks must be unique positive integers")
        reasons = item.get("reasons", [])
        if not isinstance(reasons, list):
            raise ValueError("Recommendation reasons must be an array")
        safe_reasons = []
        for reason in reasons:
            if not isinstance(reason, dict):
                raise ValueError("Invalid recommendation reason")
            safe = {"code": _text(reason.get("code"), "reason code", maximum=100)}
            if "value" in reason:
                safe["value"] = _number(reason["value"], "reason value", nullable=True)
            safe_reasons.append(safe)
        seen.add(rid)
        ranks.add(rank)
        result.append(
            {
                "recording_id": rid,
                "rank": rank,
                "score": _number(item.get("score"), "recommendation score"),
                "reasons": safe_reasons,
            }
        )
    return {
        "schema_version": "1.0.0",
        "space_id": value["space_id"],
        "dimensions": value["dimensions"],
        "recommendations": sorted(result, key=lambda item: item["rank"]),
    }


class FeedbackConflict(ValueError):
    """An existing idempotency key refers to another feedback action."""


class FeedbackStore:
    """One local server's append-only, fsynced feedback log."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        if self.path.is_symlink():
            raise ValueError("Feedback destination cannot be a symlink")
        with self._file_lock():
            self.events = self._load_events()

    @contextmanager
    def _file_lock(self):
        """Native OS file locks serialize separate server instances as well as threads."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        lock_path = self.path.with_name(self.path.name + ".lock")
        if lock_path.is_symlink():
            raise ValueError("Feedback lock cannot be a symlink")
        with os.fdopen(os.open(lock_path, flags, 0o600), "r+b") as stream:
            if os.name == "nt":
                import msvcrt

                if stream.seek(0, os.SEEK_END) == 0:
                    stream.write(b"\0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if os.name == "nt":
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream, fcntl.LOCK_UN)

    def _load_events(self):
        events = {}
        if self.path.exists():
            if self.path.is_symlink():
                raise ValueError("Feedback destination cannot be a symlink")
            if self.path.stat().st_size > MAX_SNAPSHOT_BYTES:
                raise ValueError("Feedback log exceeds the 64 MiB startup limit")
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                event = strict_json(line)
                if not isinstance(event, dict) or event.get("schema_version") != "1.0.0":
                    raise ValueError("Invalid persisted feedback schema")
                key = _text(event.get("event_id"), "persisted event_id", maximum=100)
                if key in events:
                    raise ValueError("Duplicate event_id in feedback log")
                if not isinstance(event.get("event"), str) or event["event"] not in FEEDBACK_EVENTS:
                    raise ValueError("Unsupported persisted feedback event")
                _text(event.get("recording_id"), "persisted recording_id", maximum=200)
                stamp = _text(event.get("occurred_at"), "persisted timestamp", maximum=50)
                when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                if when.tzinfo is None or when.utcoffset() is None:
                    raise ValueError("Persisted timestamp must include a timezone")
                events[key] = {
                    "schema_version": "1.0.0",
                    "event_id": key,
                    "recording_id": event["recording_id"],
                    "event": event["event"],
                    "context": _text(
                        event.get("context"), "persisted context", maximum=100, nullable=True
                    ),
                    "occurred_at": stamp,
                }
        return events

    def append(self, request, recording_ids):
        if not isinstance(request, dict):
            raise ValueError("Feedback must be a JSON object")
        rid = _text(request.get("recording_id"), "recording_id", maximum=200)
        if rid not in recording_ids:
            raise ValueError("Unknown recording_id")
        action = request.get("event")
        if not isinstance(action, str) or action not in FEEDBACK_EVENTS:
            raise ValueError("Unsupported feedback event")
        context = _text(request.get("context"), "context", maximum=100, nullable=True)
        key = request.get("event_id", str(uuid.uuid4()))
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9:_-]{1,100}", key):
            raise ValueError("Invalid event_id")
        core = {"recording_id": rid, "event": action, "context": context}
        with self.lock, self._file_lock():
            self.events = self._load_events()
            existing = self.events.get(key)
            if existing is not None:
                if any(existing.get(field) != value for field, value in core.items()):
                    raise FeedbackConflict("event_id was already used for another action")
                return existing, False
            event = {
                "schema_version": "1.0.0",
                "event_id": key,
                **core,
                "occurred_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            }
            encoded = (json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n").encode()
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(self.path, flags, 0o600)
            with os.fdopen(fd, "ab") as stream:
                previous_size = stream.seek(0, os.SEEK_END)
                try:
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
                except OSError:
                    # An interrupted/disk-full append must not leave a partial JSON line.
                    stream.truncate(previous_size)
                    stream.flush()
                    raise
            self.events[key] = event
            return event, True
