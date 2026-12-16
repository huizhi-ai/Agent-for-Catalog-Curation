<div align="center">

# ⚡ Agent for Catalog Curation

**Safety-gated AI agent for product-catalog content curation: draft with an LLM, enforce deterministic YAML rules, approve word-level diffs in CLI/Web Review Studio/MCP, write only when the live snapshot is fresh, then verify via readback.**

[![Huizhi AI](https://img.shields.io/badge/by-Huizhi%20AI-18181b?style=flat-square)](https://github.com/huizhi-ai)
[![CI](https://github.com/huizhi-ai/OpenCurator/actions/workflows/ci.yml/badge.svg)](https://github.com/huizhi-ai/OpenCurator/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-%3E%3D3.10-3b82f6?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![MCP Ready](https://img.shields.io/badge/MCP-tools%20%2B%20resources%20%2B%20prompts-8b5cf6?style=flat-square)](docs/mcp.md)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-52525b?style=flat-square)](LICENSE)

**English** · [简体中文 (README.zh-CN.md)](README.zh-CN.md) · [Documentation](docs/index.md)

<br />

[Quickstart](#quickstart) · [Review Studio](#review-studio--screenshots) · [Why OpenCurator?](#why-opencurator) · [Safety Model](#safety-model) · [MCP Server](#ai-native--mcp-server) · [Commands](#commands)

<br />

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/review-studio-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/review-studio-light.png" />
  <img alt="OpenCurator Review Studio Workbench" src="docs/screenshots/review-studio-light.png" width="100%" />
</picture>

*Local Review Studio (`opencurator ui --demo`) showing word-level before/after diffs, deterministic RuleGate blocks (`refund_conflict`, `venue_mismatch`, `evidence_benefit`), SHA-256 approval tokens, and the Audit Register.*

</div>

---

## Why `OpenCurator`?

Catalog updates are high-stakes: hallucinated numbers, contradictory refund promises, or overwriting an operator's concurrent edit creates immediate liability. OpenCurator separates **model drafting** from **deterministic policy checks**, **human diff review**, and **transactional write safety**.

| Capability | **OpenCurator** | Ad-hoc LLM Batch Scripts | Generic CMS Bulk Editors |
|---|---|---|---|
| **Write Guard** | **Off by default** (`--write` / `write=true` required) | Scripts often push directly | Immediate overwrite on save |
| **Concurrent Edit Protection** | **Non-target drift check (`stale_snapshot`)** skips moved records | Overwrites operator edits silently | Last-write-wins |
| **Network Failure Handling** | **Zero blind retry**: probes live state once (`write_uncertain` kept safe) | Retries risk duplicate/corrupt writes | Manual cleanup |
| **Hallucination & Policy Gate** | **Deterministic YAML RulePack**: blocks invented numbers, benefits & conflicts | Prompt-only ("please don't lie") | Schema validation only |
| **Human Approval Audit** | **Local Review Studio (`ui`) + SHA-256 fingerprint + SQLite register** | Log files at best | Minimal revision notes |
| **AI-Native Interface** | **Built-in stdio MCP (`tools` + `resources` + `prompts`), `SKILL.md`, `llms.txt`** | Custom glue code | Usually none |

---

## Quickstart

Requires **Python 3.10+**. The default provider is an offline mock and the bundled catalog (`Port Meridian`, `Amber Coast`) is completely fictional — `opencurator demo` and `opencurator ui --demo` run end-to-end with **no network and no API key**.

```bash
# Install cleanly from GitHub
pip install "git+https://github.com/huizhi-ai/OpenCurator.git"

# Or run ephemerally with uvx
uvx --from "git+https://github.com/huizhi-ai/OpenCurator.git" opencurator ui --demo
```

Run the offline CLI demo or launch the interactive Review Studio:

```bash
opencurator demo          # 10 writes, 1 stale skip (at-1008), 10 idempotent skips
opencurator ui --demo     # Opens Review Studio at http://127.0.0.1:8766 (review-only)
```

Expected CLI demo summary:

```text
OpenCurator demo (demo)
at-1001: written
at-1002: unchanged
at-1008: Target changed after the draft snapshot; write skipped.
written: 10
stale: at-1008
idempotent_skips: 10
```

Or run step-by-step on your own starter workspace:

```bash
opencurator init
opencurator run --config opencurator.yaml --run-id local --stages prerun,draft,propose,register
opencurator diff --run-id local --format text
opencurator approve --run-id local --all
opencurator run --config opencurator.yaml --run-id local --stages write,readback,register --write
opencurator status --run-id local
```

Nothing is published unless the final write command includes `--write`. A configuration file alone cannot enable target writes.

---

## AI-Native & MCP Server

Give any MCP-compatible coding agent ([`SKILL.md`](SKILL.md) + [`llms.txt`](llms.txt) + [`.mcp.json`](.mcp.json)) safe catalog curation tools:

```text
Install OpenCurator from https://github.com/huizhi-ai/OpenCurator (follow SKILL.md), connect `opencurator mcp`, run `opencurator demo`, and summarize any blocked RuleGate findings in the register.
```

Print copyable MCP setup commands (`Claude Code`, `Codex CLI`, `Cursor`, `Antigravity`):

```bash
opencurator mcp-config --json
# Or install the skill directly:
npx skills add huizhi-ai/OpenCurator
```

Built-in stdio MCP (`opencurator mcp`) supports both **newline-delimited JSON** and **`Content-Length` framing**:
- **7 Tools**: `opencurator_plan`, `opencurator_draft`, `opencurator_status`, `opencurator_show_proposal`, `opencurator_approve` (supports `drop_fields` & `note`), `opencurator_write` (refused unless `write=true`), `opencurator_restore` (`write=true` required)
- **2 Resources**: `opencurator://pack`, `opencurator://config`
- **3 Prompts**: `curate-catalog`, `triage-blocked`, `review-diff`

---

## Review Studio & Screenshots

`opencurator ui` runs a localhost-only Review Studio (`127.0.0.1`, hardened with `Host` and `Origin` checks). By design it exposes **no target write endpoint** — humans review word diffs, toggle `Drop field`, and sign proposals with SHA-256 `approval_token`, then copy the explicit `--write` CLI command to publish.

<details>
<summary><b>Preview Light, Dark &amp; Bilingual (中文) Review Studio screenshots</b></summary>
<br />
<table>
  <tr>
    <td width="50%" align="center">
      <img alt="OpenCurator Review Studio Light" src="docs/screenshots/review-studio-light.png" width="100%" />
      <br /><sub><b>Light Mode · Word Diff &amp; Audit Register</b></sub>
    </td>
    <td width="50%" align="center">
      <img alt="OpenCurator Review Studio Dark" src="docs/screenshots/review-studio-dark.png" width="100%" />
      <br /><sub><b>Dark Mode · RuleGate Venue Mismatch Block</b></sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img alt="OpenCurator Review Studio Simplified Chinese" src="docs/screenshots/review-studio-zh.png" width="82%" />
      <br /><sub><b>Simplified Chinese UI (`?lang=zh`) · Bilingual Support</b></sub>
    </td>
  </tr>
</table>
</details>

---

## How It Works

```mermaid
flowchart TD
  source[Source adapter] --> prerun[prerun snapshot]
  prerun --> draft[draft]
  llm[LLM provider] --> draft
  pack[Rule pack] --> draft
  draft --> review[Human review: CLI / Web UI / MCP]
  review --> write[write]
  source --> write
  write -->|stale, blocked, or not approved| register[Register CSV & SQLite]
  write --> target[Target adapter]
  target --> readback[readback]
  readback -->|mismatch| restore[restore]
  readback --> register
```

| Stage | What it does |
| --- | --- |
| `prerun` | Saves a snapshot from the source adapter. |
| `draft` | Asks the LLM provider for JSON and runs the deterministic rule pack. |
| `propose` | Writes a review proposal with old value, new value, blocked reasons, and SHA approval fingerprint. |
| `write` | Re-reads live record; skips if non-target fields drifted (`stale_snapshot`); skips applied idempotency keys; calls target once. |
| `readback` | Compares live record and readback echo against the write; restores this run's fields if unexpected drift occurred. |
| `restore` | Restores values written by this run unless the live field is now a third value (`restore_conflict`). |
| `register` | Exports open/info findings with actionable remediation suggestions to CSV. |

---

## Safety Model

- **Writes are off**: Pass `--write` (CLI) or `write=true` (MCP) or the target adapter is never called. Review Studio UI never triggers target writes.
- **Human fingerprint**: With `review.required: true` (default), writes require an approved proposal whose field hashes match the draft (`draft_changed` otherwise).
- **Stale snapshot**: Compares live non-target fields against the draft snapshot; any drift skips the item (`stale_snapshot`).
- **No blind retry**: On write exceptions, probes live state once. Only records success if every field equals the draft; third values are left untouched as `write_uncertain`.
- **Idempotency**: Applied field writes are keyed by `target + item_id + field + content_hash` in SQLite.
- **Evidence gate**: Numbers, benefits, cancellation markers, and venue zones are enforced deterministically by the rule pack (`src/opencurator/rules/engine.py`).
- **Secrets stay in env**: API keys are read from `llm.api_key_env` / `auth_header_env`, never saved in workspace artifacts, and redacted in logged errors.

---

## Adapters, Providers & Packs

Built-in entry points (`pyproject.toml`):

| Group | Names |
| --- | --- |
| `opencurator.adapters` | `json`, `csv`, `http` |
| `opencurator.assets` | `mock`, `stock` |
| `opencurator.llm_providers` | `mock`, `openai` |
| `opencurator.gates` | `rules` |
| `opencurator.packs` | `travel_ticket` |

External plugin packages can add entries to any group via Python entry points using the protocols in `opencurator.interfaces`. See [docs/adapters.md](docs/adapters.md), [docs/packs.md](docs/packs.md), and [docs/configuration.md](docs/configuration.md).

---

## Commands

```text
opencurator check
opencurator init [--dir DIR] [--force]
opencurator demo [--workdir DIR] [--lang en|zh]
opencurator ui [--run-id ID] [--port 8766] [--demo] [--lang en|zh] [--no-open]
opencurator diff --run-id ID [--item ID] [--format text|md|json]
opencurator run --run-id ID [--stages prerun,draft,propose,write,readback,register]
                [--ids a,b] [--ids-file FILE] [--write] [--approve-token FINGERPRINT]
opencurator approve --run-id ID (--all | --item ID --token FINGERPRINT)
                    [--drop-fields a,b] [--reject] [--note TEXT]
opencurator status --run-id ID
opencurator restore --run-id ID --write
opencurator plan --ids a,b,c --batch-size 20 --shards 2 [--execute --concurrency 2 --rate 10]
opencurator mcp
opencurator mcp-config [--json]
```

---

## Development

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
mypy
pytest
mkdocs build --strict
pre-commit install
```

CI enforces `>= 90%` line coverage across Python 3.10–3.13 on Linux plus cross-platform smoke checks on macOS & Windows, `hypothesis` property tests, `pip-audit`, `CodeQL`, and `gitleaks`. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

---
<div align="center">

# Huizhi AI Lab · About Us
汇智 AI 创新部 · 关于我们

**A small team in China building AI applications — focused on putting AI to work in real scenarios, for everyone. Open source, issues welcome.**

**Lightweight, local-first developer tools & AI-native instrumentation built in pure standard libraries.**

我们是来自中国的AI应用小团队——专注让AI在真实场景中发挥作用，普惠每一个人。开源项目，欢迎交个朋友。

基于纯标准库构建的轻量级、本地优先的开发者工具与AI原生仪表盘。
</div>

## Roadmap & License

See [ROADMAP.md](ROADMAP.md) for planned adapter backends, signed releases, and documentation hosting.

Licensed under [Apache-2.0](LICENSE) (see [NOTICE](NOTICE)).


