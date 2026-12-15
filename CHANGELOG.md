# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-15

### Added

- **Local Review Studio UI (`opencurator ui`)**: Zero-dependency localhost workbench (`Host` + `Origin` guarded, review-only with writes strictly disabled) featuring word-level before/after diffs, RuleGate finding alerts, field-drop toggles, reviewer notes, Light/Dark themes, EN/中文 UI toggle, and audit register/event tables.
- **CLI Ergonomics (`diff`, `init`, `mcp-config`)**:
  - `opencurator diff` displays human-readable text, Markdown, or JSON proposal diffs and register rows.
  - `opencurator init` scaffolds a starter `opencurator.yaml` and sample catalog.
  - `opencurator mcp-config` prints copyable Claude Code / Codex / MCP JSON client snippets.
- **AI-Native Ecosystem & Upgraded MCP (`opencurator mcp`)**:
  - Added dual newline-JSON and `Content-Length` stdio framing, dynamic package version reporting, `opencurator_status`, `opencurator_restore` (gated behind `write=true`), `drop_fields`/`note` support in `opencurator_approve`, MCP resources (`opencurator://pack`, `opencurator://config`), and prompts (`curate-catalog`, `triage-blocked`, `review-diff`).
  - Added `SKILL.md`, `llms.txt`, `.mcp.json`, `server.json`, `.claude-plugin/`, and repository screenshots (`1280x640` Social Preview).
- **CI/CD Cross-Platform & GitHub Releases**: Added `macos-latest` and `windows-latest` smoke tests, Python 3.13 matrix, Node 24 actions (`checkout@v7`, `setup-python@v7`, `codeql-action@v4`), and automated GitHub Releases with `.whl` / `.tar.gz` assets (`softprops/action-gh-release@v3`).

### Fixed

- Added `self._lock` guards to `MappingCatalog.list_ids`, `fetch_snapshot`, and `fetch_live` for thread-safe concurrent reads alongside `opencurator plan --execute`.

## [0.1.0] - 2026-12-15

First public release.

### Added

- Worker pool for `opencurator plan --execute` with concurrency, rate limit, checkpoint resume, and graceful stop
- HTTP catalog adapter with configurable host, auth header, pagination, and read-only retries
- Asset providers (`mock` and `stock`) that record license and attribution metadata
- Stdio MCP server: plan, draft, show proposal, approve, and a write tool gated like the CLI
- MkDocs documentation, release workflow for PyPI trusted publishing, and a coverage artifact in CI
- Package and `opencurator` command for a draft, review, write, readback, and register loop
- Protocols and entry points for source/target adapters, LLM providers, gates, and rule packs
- JSON and CSV catalog adapters, a mock LLM provider, and an OpenAI-compatible provider with no default host
- Travel-ticket rule pack for evidence, cancellation conflicts, venue zones, and reseller-phrase cleanup
- Human review with approval fingerprints, field drops, stale-snapshot skips, idempotent writes, and restore-on-conflict
- Offline `opencurator demo` on fictional attraction copy, including one stale write
- Tooling: ruff, mypy, pytest with an 85% coverage floor, pre-commit, gitleaks, and GitHub Actions on Python 3.10–3.12
