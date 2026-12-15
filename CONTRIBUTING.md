# Contributing

Thanks for looking at OpenCurator. The bar for a change is small and concrete: the offline demo still runs, writes stay opt-in, and the public tree stays free of real catalog data.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install
```

Python 3.10, 3.11, and 3.12 are the versions CI runs.

## Checks

```bash
ruff check .
ruff format --check .
mypy
pytest
opencurator demo --workdir .opencurator/demo
```

`pytest` enforces 85% line coverage. Tests must not open sockets. The suite replaces `urlopen` and fails if something calls it.

## What to change

- Adapters, providers, and packs are entry points. Add a new one in your own package instead of editing the core for a private system.
- Thresholds, phrases, prompts, and venue lists belong in a YAML pack, not in Python.
- Do not add a default API host, a default key, or a switch that enables writes from a config file alone.
- Sample rows in `examples/` and `src/opencurator/bundled/` are fictional. Do not replace them with real listings, real identifiers, or private addresses.

## Pull requests

Use the pull request template. Describe the behavior change and how you ran the demo or the tests. A review is requested when maintainers are listed; until then, CI is the gate.

## Conduct

See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Report conduct issues to the maintainers through GitHub private vulnerability reporting, as described there.
