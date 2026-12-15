# Quickstart

Python 3.10 or newer.

```bash
pip install "git+https://github.com/huizhi-ai/OpenCurator.git"
opencurator --version
opencurator demo
```

## Review Studio UI (Local & Review-Only)

Inspect diffs, RuleGate blocked findings, and audit register rows in a clean browser workbench (`http://127.0.0.1:8766`):

```bash
opencurator ui --demo
```

The Review Studio validates `Host` / `Origin` headers for localhost-only access and never runs target catalog writes; approved proposals are published explicitly with `--write`.

## Starter Workspace (`init`) & Step-by-Step CLI

```bash
opencurator init
opencurator run --config opencurator.yaml --run-id local --stages prerun,draft,propose,register
opencurator diff --run-id local --format text
opencurator approve --run-id local --all
opencurator run --config opencurator.yaml --run-id local --stages write,readback,register --write
opencurator status --run-id local
```

Logs accept `DEBUG`, `INFO`, `WARNING` (default), and `ERROR` via `--log-level`.
