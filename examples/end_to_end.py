"""Compose installed Resonance Commons CLIs using generated synthetic signals.

This is execution/integration evidence, not a benchmark of human music preferences.
It deliberately uses real signal-only audio analysis and the open DSP baseline.
"""

from __future__ import annotations

import argparse
import array
import csv
import json
import math
import os
import random
import shutil
import subprocess
import sys
import wave
from pathlib import Path

COMMANDS = (
    "audio-analysis",
    "music-catalog",
    "source-connectors",
    "library-pipeline",
    "music-models",
    "music-search",
    "taste-profile",
    "recommendation-engine",
    "recommendation-evaluation",
)


def save(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


def read(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def run(name: str, *args: object) -> object:
    command = [name, *(str(arg) for arg in args)]
    environment = os.environ.copy()
    environment.update(
        OMP_NUM_THREADS="2",
        OPENBLAS_NUM_THREADS="2",
        TF_NUM_INTRAOP_THREADS="2",
        TF_NUM_INTEROP_THREADS="1",
    )
    result = subprocess.run(command, capture_output=True, text=True, env=environment)
    if result.returncode:
        raise RuntimeError(f"{name} failed ({result.returncode}): {result.stderr.strip()}")
    return json.loads(result.stdout) if result.stdout.strip() else None


def make_signal(path: Path, index: int) -> None:
    """Generate a deterministic eighteen-second pulsed harmonic/noise signal."""
    sample_rate, seconds = 22050, 18
    family, variant = divmod(index, 4)
    fundamental = (110.0, 330.0, 550.0)[family] * (1 + variant * 0.025)
    tempo = (90.0, 125.0, 170.0)[family] + variant
    noise = (0.005, 0.06, 0.20)[family]
    generator = random.Random(7300 + index)
    samples = array.array("h")
    for frame in range(sample_rate * seconds):
        time = frame / sample_rate
        phase = (time * tempo / 60) % 1
        envelope = 0.08 + math.exp(-phase * (7 + family * 4))
        harmonic = (
            math.sin(2 * math.pi * fundamental * time)
            + 0.25 * math.sin(2 * math.pi * fundamental * 2 * time)
            + 0.10 * math.sin(2 * math.pi * fundamental * 3 * time)
        )
        value = 0.5 * envelope * (0.6 * harmonic + noise * generator.uniform(-1, 1))
        samples.append(round(max(-1, min(1, value)) * 32767))
    if sys.byteorder != "little":
        samples.byteswap()
    with path.open("xb") as stream, wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(samples.tobytes())


def make_export(path: Path) -> None:
    headers = [
        "Track URI",
        "Track Name",
        "Artist URI(s)",
        "Artist Name(s)",
        "Album URI",
        "Album Name",
        "Album Release Date",
        "Track Duration (ms)",
        "Track Preview URL",
        "ISRC",
        "Added By",
        "Added At",
    ]
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers)
        writer.writeheader()
        for index in range(12):
            writer.writerow(
                {
                    "Track URI": f"spotify:track:{index + 1:022d}",
                    "Track Name": f"Synthetic pulse {index:02d}",
                    "Artist URI(s)": f"spotify:artist:{100 + index // 2:022d}",
                    "Artist Name(s)": f"Synthetic artist {index // 2:02d}",
                    "Album URI": f"spotify:album:{1000 + index // 4:022d}",
                    "Album Name": f"Generated signal family {index // 4}",
                    "Album Release Date": "2026-01-01",
                    "Track Duration (ms)": "18000",
                    "Added By": "synthetic-fixture",
                    "Added At": "2026-01-01T00:00:00Z",
                }
            )


def recording_array(value: object) -> list[dict]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("recordings"), list):
        return value["recordings"]
    raise ValueError("Expected an enriched recording array or recordings envelope")


def spotify_id(record: dict) -> str:
    identifiers = record.get("provider_ids", {}).get("spotify", [])
    if not isinstance(identifiers, list) or len(identifiers) != 1:
        raise ValueError("Synthetic demo record must retain exactly one Spotify fixture ID")
    return identifiers[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path("demo-output"))
    args = parser.parse_args()
    missing = [name for name in COMMANDS if shutil.which(name) is None]
    if missing:
        parser.error("Install the component CLIs first: " + ", ".join(missing))
    root = args.directory.expanduser().resolve()
    if root.exists():
        parser.error("Use a new output directory; existing directories are never replaced")
    root.mkdir(parents=True, exist_ok=False)
    (root / "audio").mkdir()
    (root / "analysis").mkdir()
    (root / "embeddings").mkdir()
    for index in range(12):
        make_signal(root / "audio" / f"signal_{index:02d}.wav", index)
    make_export(root / "synthetic-export.csv")
    run(
        "source-connectors",
        "spotify-csv",
        root / "synthetic-export.csv",
        "--collection-id",
        "generated-demo",
        "--name",
        "Generated signal demonstration",
        "--output",
        root / "collection.json",
    )
    run(
        "music-catalog",
        "import",
        "--database",
        root / "catalog.sqlite",
        "--input",
        root / "collection.json",
    )
    run(
        "music-catalog",
        "export",
        "--database",
        root / "catalog.sqlite",
        "--output",
        root / "catalog.json",
    )
    records = recording_array(read(root / "catalog.json"))
    # A CSV export does not establish provider playability. These demo sources
    # are confirmed available because we generated the local files above.
    for record in records:
        index = int(spotify_id(record)) - 1
        local_id = f"signal_{index:02d}.wav"
        record["provider_ids"]["local"] = [local_id]
        record["analysis_source"] = {"provider": "local", "provider_id": local_id}
        record["available"] = True
    save(root / "local-recordings.json", records)
    run(
        "library-pipeline",
        "import-recordings",
        "--database",
        root / "library.sqlite",
        "--input",
        root / "local-recordings.json",
    )
    by_provider = {spotify_id(record): record for record in records}
    first_id = by_provider[f"{1:022d}"]["recording_id"]
    queued_args = (
        "enqueue",
        "--database",
        root / "library.sqlite",
        "--recording-id",
        first_id,
        "--audio",
        root / "audio" / "signal_00.wav",
        "--analysis-key",
        "audio-analysis-0.1.0:signal-only:demo-v1",
    )
    run("library-pipeline", *queued_args)
    worker = run("library-pipeline", "run", "--database", root / "library.sqlite", "--signal-only")
    if worker["runs"][0]["state"] != "done":
        raise AssertionError("Real queued audio analysis did not complete")
    repeated = run("library-pipeline", *queued_args)
    if repeated["state"] != "done":
        raise AssertionError("Repeated enqueue did not preserve the completed job")
    for index in range(12):
        print(f"Analyzing generated signal {index + 1}/12", file=sys.stderr, flush=True)
        source = root / "audio" / f"signal_{index:02d}.wav"
        analysis = root / "analysis" / f"signal_{index:02d}.json"
        embedding = root / "embeddings" / f"signal_{index:02d}.json"
        run("audio-analysis", "analyze", source, "--signal-only", "-o", analysis)
        run("music-models", "embed", analysis, "--output", embedding)
        record = by_provider[f"{index + 1:022d}"]
        run(
            "library-pipeline",
            "ingest-analysis",
            "--database",
            root / "library.sqlite",
            "--recording-id",
            record["recording_id"],
            "--input",
            analysis,
            "--embedding",
            embedding,
        )
    run(
        "library-pipeline",
        "export",
        "--database",
        root / "library.sqlite",
        "--output",
        root / "recordings.json",
    )
    records = recording_array(read(root / "recordings.json"))
    save(root / "recording-array.json", records)
    by_provider = {spotify_id(record): record for record in records}
    run(
        "music-search",
        "build",
        "--input",
        root / "recording-array.json",
        "--database",
        root / "index.sqlite",
    )
    events = []
    for index, event, date in [
        (0, "like", "2026-01-01T01:00:00Z"),
        (4, "like", "2026-01-01T02:00:00Z"),
        (8, "dislike", "2026-01-01T03:00:00Z"),
        (2, "not_now", "2026-01-01T04:00:00Z"),
        (1, "like", "2026-01-03T01:00:00Z"),
        (5, "like", "2026-01-03T02:00:00Z"),
    ]:
        events.append(
            {
                "schema_version": "1.0.0",
                "event_id": f"synthetic-{index}-{event}",
                "user_id": "synthetic-user",
                "recording_id": by_provider[f"{index + 1:022d}"]["recording_id"],
                "event": event,
                "occurred_at": date,
                "context": None,
            }
        )
    with (root / "events.jsonl").open("x", encoding="utf-8") as stream:
        for event in events:
            stream.write(json.dumps(event, allow_nan=False) + "\n")
    cutoff = "2026-01-02T00:00:00Z"
    run(
        "recommendation-evaluation",
        "split",
        "--events",
        root / "events.jsonl",
        "--recordings",
        root / "recording-array.json",
        "--cutoff",
        cutoff,
        "--output",
        root / "split.json",
    )
    run(
        "taste-profile",
        "build",
        "--events",
        root / "events.jsonl",
        "--recordings",
        root / "recording-array.json",
        "--as-of",
        cutoff,
        "--output",
        root / "profile.json",
    )
    profile = read(root / "profile.json")
    candidates = {}
    for index, centroid in enumerate(profile["positive_centroids"]):
        vector = {
            "space_id": profile["space_id"],
            "dimensions": profile["dimensions"],
            "values": centroid["values"],
        }
        save(root / f"query-{index}.json", vector)
        run(
            "music-search",
            "query",
            "--database",
            root / "index.sqlite",
            "--vector",
            root / f"query-{index}.json",
            "--top-k",
            "20",
            "--output",
            root / f"search-{index}.json",
        )
        for candidate in read(root / f"search-{index}.json")["results"]:
            key = candidate["recording_id"]
            if key not in candidates or candidate["similarity"] > candidates[key]["similarity"]:
                candidates[key] = candidate
    save(
        root / "candidates.json",
        {
            "schema_version": "1.0.0",
            "space_id": profile["space_id"],
            "dimensions": profile["dimensions"],
            "results": sorted(
                candidates.values(), key=lambda item: (-item["similarity"], item["recording_id"])
            ),
        },
    )
    run(
        "recommendation-engine",
        "recommend",
        "--profile",
        root / "profile.json",
        "--candidates",
        root / "candidates.json",
        "--top-k",
        "5",
        "--output",
        root / "recommendations.json",
    )
    recommendation = read(root / "recommendations.json")
    ranked = [item["recording_id"] for item in recommendation["recommendations"]]
    forbidden = set(profile["seed_recording_ids"]) | set(profile["excluded_recording_ids"])
    if set(ranked) & forbidden or len(ranked) != len(set(ranked)):
        raise AssertionError("Recommendation exclusion/deduplication invariant failed")
    heldout = read(root / "split.json")["heldout_by_user"].get("synthetic-user", [])
    runs = [
        {
            "user_id": "synthetic-user",
            "ranked_recording_ids": ranked,
            "relevant_recording_ids": heldout,
            "training_recording_ids": profile["seen_recording_ids"],
        }
    ]
    save(root / "runs.json", runs)
    run(
        "recommendation-evaluation",
        "evaluate",
        "--runs",
        root / "runs.json",
        "--catalog",
        root / "recording-array.json",
        "--top-k",
        "5",
        "--output",
        root / "metrics.json",
    )
    summary = {
        "schema_version": "1.0.0",
        "evidence": "real signal analysis of generated synthetic audio",
        "recordings": len(records),
        "embedding_space": profile["space_id"],
        "recommendations": len(ranked),
        "queued_analysis_verified": True,
        "no_restricted_weights": True,
        "metrics": read(root / "metrics.json"),
        "limitation": "Synthetic signals and scripted preferences do not validate human recommendation quality",
        "explorer_command": f"music-explorer serve --catalog {root / 'recording-array.json'} --recommendations {root / 'recommendations.json'} --feedback {root / 'feedback.jsonl'}",
    }
    save(root / "summary.json", summary)
    print(json.dumps(summary, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, AssertionError) as error:
        print(f"End-to-end demo failed: {error}", file=sys.stderr)
        raise SystemExit(2) from error
