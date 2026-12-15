# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
