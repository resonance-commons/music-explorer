# Explorer contracts

## Input snapshots

`music-explorer serve --catalog RECORDINGS.json --recommendations RECOMMENDATIONS.json --feedback EVENTS.jsonl` reads two local JSON snapshots, each limited to 64 MiB. Catalog is a recording array or `{recordings:[...]}`. Each recording has schema 1.0.0, a unique nonempty `recording_id`, title, nonempty artist array, nullable album/duration/availability, genre array, optional shared numeric/null descriptors plus categorical `key_name` and `mode` (0/1/null) features and `provider_ids` mapping safe provider names to opaque identifier arrays. Null availability stays unknown.

Optional `analysis_source:{provider,provider_id}` identifies the actual analyzed source. The UI uses a numeric Qobuz analysis source for the official sample widget. Without an explicit source, a single numeric Qobuz catalog ID can provide an excerpt labeled as unverified mastering. Multiple candidate IDs or another explicit analysis source produce no automatic preview. No credential or signed stream URL belongs in these contracts.

Recommendation envelope is `{schema_version:"1.0.0",space_id,dimensions,recommendations:[...]}`. Each result declares a known recording ID, unique positive rank, finite score and structured `reasons:[{code,value?}]`. Scores are not preference probabilities. The explorer displays provided results; ranking remains owned by the recommendation engine. Catalog/recommendation unknown optional fields are tolerated and ignored. The HTTP display projection excludes vectors, arbitrary extra metadata and credentials.

## HTTP API

- `GET /health` returns `{schema_version:"1.0.0",status:"ok"}`.
- `GET /api/state` returns `{schema_version:"1.0.0",catalog:[display_records],recommendations:envelope}`.
- `POST /api/feedback` consumes `{recording_id,event,context?,event_id?}`. Accepted events are `like`, `dislike`, `not_now`. Unknown optional fields are discarded. Context is null or a nonempty string up to 100 characters. IDs are bounded; supplied event IDs match `[A-Za-z0-9:_-]{1,100}`.

The server stamps schema version 1.0.0 and an aware UTC `occurred_at` timestamp. It generates an event ID when absent. A new action returns 201, an identical retry with the same event ID returns 200 and the original event, and a changed action with an existing key returns 409. `not_now` is neutral, never an implicit dislike. No passive homepage, preview or navigation action becomes a like.

The API binds only 127.0.0.1, checks the exact local Host, and requires the matching HTTP Origin for writes. It has no permissive CORS, file browser or subprocess endpoints. JSON bodies need Content-Length and application/json and are limited to 16 KiB; duplicate keys, non-finite JSON, unsupported events and unknown recording IDs are rejected. Chunked requests are rejected. Static routes are a fixed allowlist; path traversal is not resolved into filesystem paths.

## Private feedback lifecycle

The JSONL log and its native OS lock file stay outside Git. Writers are serialized across threads and server instances; successful writes are flushed and fsynced, incomplete failed appends are truncated back to their original size. Existing malformed/duplicate events are refused. Startup loads at most 64 MiB. The UI takes snapshots at startup; feedback does not automatically retrain profiles or alter ranking. Restart with newly generated algorithm snapshots to review a new recommendation run.

The synthetic `demo` command produces hand-ordered UI fixtures without audio/accounts/provider IDs. It is not an inference run or a held-out recommendation evaluation. HTTP tests use these generated fixtures and temporary private logs.
