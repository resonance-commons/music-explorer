# Music Explorer

A local web application for [Resonance Commons](https://github.com/resonance-commons): browse an explicit music catalog and recommendation snapshot, inspect ranking reasons, filter by genre/tempo, listen to a configured official Qobuz excerpt and save explicit feedback privately.

Code: **AGPL-3.0-or-later**. This repository builds and tests independently. It does not need adjacent repositories, third-party accounts, copyrighted audio, model weights, Node, a vector database or a hosted backend.

```sh
uv sync --locked --dev
uv run --locked music-explorer demo --directory ./private/demo
uv run --locked music-explorer serve \
  --catalog ./private/demo/catalog.json \
  --recommendations ./private/demo/recommendations.json \
  --feedback ./private/demo/feedback.jsonl
```

Open the printed local URL (default `http://127.0.0.1:8765`). `--port 0` lets the OS choose an available port. The generated demo is a **synthetic UI fixture**, including a hand-ordered demonstration ranking; it is not a real recommendation/model evaluation and has no external preview IDs. A demo refuses to overwrite existing catalog/recommendation files.

To display actual algorithm output, provide recording schema **1.0.0** catalog JSON and the **1.0.0** recommendation envelope produced by a separately installed recommendation engine. The catalog accepts an array or `{"recordings": [...]}`. Recommendation IDs must exist in the catalog; invalid/duplicate IDs, ranks and non-finite scores are rejected before startup. Shared numeric descriptors and categorical `key_name`/`mode` fields are accepted; additional unconsumed fields are ignored. The API returns an allowlisted display projection and never exposes arbitrary metadata, account credentials, vectors or server file paths.

Snapshots are validated and loaded at startup. Feedback is appended immediately, but this first release **does not retrain a profile or recompute recommendations automatically**. The profile, search and engine components own those operations; generate a new snapshot and restart the explorer. Scores are rankings, not calibrated preference probabilities. Missing features remain unknown; enabling a tempo filter excludes unknown tempos rather than inventing zero.

## Complete ecosystem example

The [end-to-end guide](docs/ecosystem.md) and [executable recipe](examples/end_to_end.py) compose the installed catalog, connector, pipeline, analyzer, DSP model, search, profile, engine and evaluation CLIs. Unlike the UI fixture above, that recipe runs actual signal-only analysis on twelve generated signals and computes its ranking through the recommendation engine. It requires no platform account, downloaded audio or restricted model weights. Its scripted feedback is integration evidence, not a test of human taste quality.

## Feedback and previews

Select a title, recommendation card title or catalog row. The detail panel shows structured ranking reasons and **like**, **dislike** and **not_now** controls. `not_now` is neutral and must not be interpreted as a dislike. Feedback includes schema version, recording ID, server UTC timestamp and a unique idempotency key. The append-only JSONL log remains local; OS file locks serialize writers, append failures roll back the incomplete line, and writes are fsynced. An existing log with invalid records is refused. Keep this log, its `.lock` file and all personal data outside Git. The startup log limit is 64 MiB.

An optional recording `analysis_source: {"provider":"qobuz","provider_id":"123"}` chooses the actual analyzed edition's official sample widget. If that field is absent, exactly one numeric `provider_ids.qobuz` identifier can provide a clearly labeled catalog excerpt, whose mastering is unverified. Ambiguous source IDs or a different explicit analysis source produce no automatic preview. Only one widget exists; selecting another recording or closing it unloads previous audio. Network access to the official widget happens only after selecting a configured track. Availability is controlled by Qobuz; the app does not retrieve full platform audio, sign requests, copy sessions or download previews.

## Local server boundary

The server binds **127.0.0.1 only**. It accepts its exact local Host header and requires a matching HTTP Origin for writes. It sends no permissive CORS headers, rejects chunked/non-JSON/oversized writes, and serves only fixed packaged UI assets. Private paths are configured on the CLI, not supplied by web requests. There are no arbitrary file, shell or command execution endpoints. A content security policy permits only the local UI and official Qobuz frame; untrusted titles are inserted as text, not HTML. Access logging/telemetry is disabled. This is a local tool, **not an Internet-facing authenticated service**; do not expose or reverse-proxy it publicly.

| Endpoint | Contract |
| --- | --- |
| `GET /health` | `{status:"ok",schema_version:"1.0.0"}` |
| `GET /api/state` | `{schema_version,catalog,recommendations}` display snapshot |
| `POST /api/feedback` | JSON `{recording_id,event,context?,event_id?}`; 201 new, 200 identical retry, 409 reused key with different action |

For a CLI API client, send `Origin: http://127.0.0.1:PORT` and `Content-Type: application/json`. The request limit is **16 KiB**; unknown recordings and invalid events cannot be written. The catalog/recommendation file limit is **64 MiB** each. No audio or user data ships with the package.

See [contracts](docs/contracts.md), [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). The initial implementation is AI-assisted. Tests use generated metadata, real local HTTP requests and private temporary feedback logs; they do not prove ranking relevance or successful remote sample playback.

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
uv build --wheel
```
