# OpenCurator

Draft catalog copy, have a person review it, write it back only if the target is still the snapshot you drafted from, then read it back.

[![CI](https://github.com/huizhi-ai/OpenCurator/actions/workflows/ci.yml/badge.svg)](https://github.com/huizhi-ai/OpenCurator/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/opencurator)](https://pypi.org/project/opencurator/)

OpenCurator is an open-source agent for product-catalog content curation. A model may propose edits. Deterministic rules decide what is allowed to ship. A person approves the diff. The write is skipped when the live record has moved, and a later readback checks that the target matches what was written.

The default provider is a fake. The default catalog is fictional. `opencurator demo` runs the whole loop on your machine with no network and no API key.

中文说明：[README.zh-CN.md](README.zh-CN.md)

## Quickstart

Python 3.10 or newer.

```bash
pip install -e ".[dev]"
opencurator demo
```

You should see a line for each sample item, ten writes, one stale skip, and a second pass that records idempotent skips:

```text
OpenCurator demo (demo)
at-1001: written
at-1002: unchanged
at-1008: Target changed after the draft snapshot; write skipped.
written: 10
stale: at-1008
idempotent_skips: 10
```

The demo copies the bundled catalog into `.opencurator/demo/`, drafts it, approves the proposals as the stand-in reviewer, changes one item's city after the snapshot, and then writes. That city change is the stale case: the write for that item is skipped and the original summary is left in place. Run artifacts, proposals, and `register/demo.csv` stay in the demo directory.

The same flow, one command at a time:

```bash
opencurator run --run-id local --stages prerun,draft,propose
opencurator approve --run-id local --all
opencurator run --run-id local --stages write,readback,register --write
opencurator status --run-id local
```

Nothing is published unless the last command includes `--write`. A config file cannot turn writes on.

## How it works

```mermaid
flowchart TD
  source[Source adapter] --> prerun[prerun snapshot]
  prerun --> draft[draft]
  llm[LLM provider] --> draft
  pack[Rule pack] --> draft
  draft --> review[Human review]
  review --> write[write]
  source --> write
  write -->|stale, blocked, or not approved| register[Register]
  write --> target[Target adapter]
  target --> readback[readback]
  readback -->|mismatch| restore[restore]
  readback --> register
```

| Stage | What it does |
| --- | --- |
| prerun | Saves a snapshot from the source adapter. |
| draft | Asks the LLM provider for JSON and runs the rule pack. |
| propose | Writes a proposal with the old value, the new value, and an approval fingerprint. |
| write | Re-reads the live record. Skips the item when a non-target field changed. Skips fields already written. Calls the target once. |
| readback | Compares the live record with the write. Restores this run's fields when something else moved. |
| restore | Puts back values this run wrote, unless the live value is now a third value. |
| register | Exports the review queue to CSV. |

## Safety model

- **Writes are off.** Pass `--write` or the target is not called.
- **Review is on.** With `review.required: true` (the default), a write also needs an approved proposal whose field values still match the draft.
- **Stale snapshot.** Before writing, the pipeline compares the live record with the snapshot and ignores the fields this draft wants to change. Any other difference is `stale_snapshot`. The write is skipped.
- **No blind retry.** If the target raises, the pipeline reads the live record once. It records success only when every field already matches the draft. A third value is `write_uncertain` and is not overwritten.
- **Idempotency.** A successful field write is stored as target + item + field + content hash. The same value is not sent again.
- **Restore conflict.** Restore and readback recovery only touch a field whose live value is still the value this run wrote.
- **Evidence gate.** Numbers, benefits, cancellation conditions, and venue zones come from the rule pack. A draft may not introduce a number or a benefit the source does not already support.
- **Secrets stay in the environment.** The OpenAI-compatible provider reads the variable named by `llm.api_key_env`. There is no default host and no default key.

## Features

- Source and target adapters, an LLM provider, a gate, and rule packs, registered with Python entry points
- JSON, CSV, and a configurable HTTP catalog adapter (no default host; writes are not retried)
- Image asset providers, including an offline mock, that keep license and attribution metadata
- A mock LLM provider and fixture overrides for offline tests
- An OpenAI-compatible chat provider for when you want a real model
- A generic travel-ticket and attraction rule pack: evidence, cancellation conflicts, venue zones, and reseller-phrase cleanup
- Human review with per-proposal fingerprints, field drops, and batch approval
- SQLite review store for events, the register, and idempotency keys
- `opencurator plan --execute` runs a worker pool with a concurrency cap, a start rate, a checkpoint, and graceful stop
- A stdio MCP server for plan, draft, proposal review, and a write tool that stays off until `write` is true
- English CLI, English register text, and short Chinese messages via `--lang zh`

## Configuration

Layers, from lowest to highest: packaged defaults, `--config` file, `OPENCURATOR_PACK` and `OPENCURATOR_WORKSPACE`, then repeatable `--set key=value` (the value is YAML). Keys prefixed with `pack.` patch the rule pack and mark its version `+local`.

```yaml
pack: travel_ticket
workspace: .opencurator
language: en
limits:
  max_items_per_run: 50
review:
  required: true
llm:
  provider: mock
  model: ""
  api_url: ""
  api_key_env: OPENCURATOR_LLM_API_KEY
  timeout_sec: 30
  temperature: 0
adapters:
  target_name: sample
  source:
    name: json
    options:
      path: examples/attractions.json
  target:
    name: json
    options:
      path: examples/attractions.json
gates:
  - rules
```

`opencurator check` loads this, constructs the adapters and the provider, and counts items. It does not call the network.

Paths are relative to the current working directory. The sample catalog is fictional: Port Meridian, Amber Coast, and the other names are not real places or suppliers.

## Adapters and packs

Built-in entry points:

| Group | Names |
| --- | --- |
| `opencurator.adapters` | `json`, `csv` |
| `opencurator.llm_providers` | `mock`, `openai` |
| `opencurator.gates` | `rules` |
| `opencurator.packs` | `travel_ticket` |

A plugin package can add another name to the same group. The core only calls the protocols in `opencurator.interfaces`: `list_ids`, `fetch_snapshot`, `fetch_live`, `write`, `readback`, `restore`, and `complete`.

`fetch_live` must see writes made by the target. When the source and target point at the same file, OpenCurator uses one adapter instance so the stale check and the write share state.

The travel-ticket pack lives at `src/opencurator/bundled/travel_ticket.yaml`. Field lists, benefit phrases, cancellation wording, venue zones, prompts, and thresholds are all in that file. See [docs/packs.md](docs/packs.md) and [docs/adapters.md](docs/adapters.md).

JSON scope filters: `city:NAME` and `id:a,b`. A run with more items than `limits.max_items_per_run` is refused unless you pass `--allow-bulk`.

## Commands

```text
opencurator check
opencurator demo [--workdir DIR] [--lang en|zh]
opencurator run --run-id ID [--stages prerun,draft,propose,write,readback,register]
                [--ids a,b] [--ids-file FILE] [--write] [--approve-token FINGERPRINT]
opencurator approve --run-id ID (--all | --item ID --token FINGERPRINT)
                    [--drop-fields a,b] [--reject]
opencurator status --run-id ID
opencurator restore --run-id ID --write
opencurator plan --ids a,b,c --batch-size 20 --shards 2
```

## Development

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
mypy
pytest
pre-commit install
```

Coverage fails under 90%. Tests do not use the network. `hypothesis` covers stale detection and idempotency keys. `mkdocs build --strict` builds the docs.

## Roadmap

- Worker processes for the batch plan (`opencurator plan` only splits ids today)
- More catalog adapters behind the same protocols
- Optional image and asset providers
- A stdio MCP server for the read and propose tools
- Published packages on PyPI once a release process is in place

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

## Support

This is a first public release. Issues and pull requests are welcome; a response is not guaranteed. Report security problems using [SECURITY.md](SECURITY.md).
