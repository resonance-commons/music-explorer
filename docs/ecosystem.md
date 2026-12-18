# Run the complete local chain

This example composes separately installed component CLIs. No sibling checkout is required by any component package or test suite. The example itself is an integration recipe with explicit installation of its dependencies.

## Install the components

Create a Python 3.12 environment with uv, then install the components from the reviewed organization repositories (or their independently built wheels):

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python \
  git+https://github.com/resonance-commons/audio-analysis.git \
  git+https://github.com/resonance-commons/music-catalog.git \
  git+https://github.com/resonance-commons/source-connectors.git \
  git+https://github.com/resonance-commons/library-pipeline.git \
  git+https://github.com/resonance-commons/music-models.git \
  git+https://github.com/resonance-commons/music-search.git \
  git+https://github.com/resonance-commons/taste-profile.git \
  git+https://github.com/resonance-commons/recommendation-engine.git \
  git+https://github.com/resonance-commons/recommendation-evaluation.git \
  git+https://github.com/resonance-commons/music-explorer.git
. .venv/bin/activate
python examples/end_to_end.py --directory ./private/generated-run
```

Use commit-qualified Git URLs (`...git@COMMIT`) for a reproducible checkout; each repository has its own uv.lock for standalone development. The example is distributed in the music-explorer source checkout. FFmpeg must be installed for audio-analysis; its numerical wheels currently target supported macOS and Linux platforms documented in that component. The local explorer and other lightweight modules do not import the analyzer or neural runtimes.

## What actually executes

1. Generate twelve deterministic eighteen-second harmonic/percussive WAV signals and a fictional Exportify-format CSV. Provider identifiers in this fixture are never queried.
2. Import the CSV through source-connectors, establish stable IDs through music-catalog and import those IDs into library-pipeline. CSV availability remains unknown; the example explicitly marks its generated local files as available.
3. Run one real leased pipeline job and verify that repeated enqueue preserves its completed state.
4. Analyze all twelve generated files with audio-analysis --signal-only, obtain open DSP embeddings through music-models and attach results to the canonical records.
5. Build music-search, construct a private profile with a temporal cutoff, retrieve candidates from every positive centroid and combine them.
6. Rank/diversify with recommendation-engine, exclude seeds/dislikes, and measure held-out scripted events with recommendation-evaluation.

All results are JSON/SQLite artifacts in the newly created output directory. Existing directories are refused. No remote provider account, audio download, restricted pretrained weight or third-party recording is used. Runtime histories and audio are ignored by Git.

## Explore the result

```sh
music-explorer serve \
  --catalog ./private/generated-run/recording-array.json \
  --recommendations ./private/generated-run/recommendations.json \
  --feedback ./private/generated-run/feedback.jsonl
```

The server binds to 127.0.0.1 and prints its local URL. Likes, dislikes and neutral not_now feedback are persisted privately. The explorer displays explicit snapshots; recomputing the profile/ranking is a separate, visible operation through the relevant CLIs. Samples use the official Qobuz widget only when a selected real record has an unambiguous source; generated demo signals have no remote sample.

## Evidence and limits

The initial local integration run completed 12 real generated-signal analyses, indexed 12 compatible DSP vectors and produced 5 recommendations with exclusions/deduplication checked. Evaluation ran against 2 scripted held-out likes. These are execution and contract checks, not a validation of human recommendation quality. Similarity/ranking values are not probabilities. The hand-designed DSP baseline is untrained; optional MTG neural weights remain separately restricted and are not needed for this path.
