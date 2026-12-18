"""Generated UI fixtures, not recommendations measured on real listening data."""

import json
from pathlib import Path


def create_demo(directory):
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    records = []
    for i in range(12):
        records.append(
            {
                "schema_version": "1.0.0",
                "recording_id": f"synthetic:{i + 1}",
                "title": f"Synthetic track {i + 1}",
                "artists": [f"Synthetic artist {i % 5 + 1}"],
                "album": "Generated UI fixture",
                "duration_seconds": 120 + i * 15,
                "available": True,
                "genres": [["Electronic", "Jazz", "Folk"][i % 3]],
                "provider_ids": {},
                "features": {"tempo_bpm": 80 + i * 6, "danceability": round(i / 12, 3)},
            }
        )
    recommendations = {
        "schema_version": "1.0.0",
        "space_id": "synthetic-ui-fixture:v1",
        "dimensions": 3,
        "recommendations": [
            {
                "recording_id": r["recording_id"],
                "rank": i + 1,
                "score": round(1 - i * 0.05, 3),
                "reasons": [{"code": "synthetic_ui_fixture", "value": 1}],
            }
            for i, r in enumerate(records[:8])
        ],
    }
    for filename, value in (("catalog.json", records), ("recommendations.json", recommendations)):
        with root.joinpath(filename).open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
    return {
        "catalog": str(root / "catalog.json"),
        "recommendations": str(root / "recommendations.json"),
        "feedback": str(root / "feedback.jsonl"),
        "synthetic": True,
    }
