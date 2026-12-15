# Quickstart

Python 3.10 or newer.

```bash
pip install -e ".[dev]"
opencurator --version
opencurator demo
```

`opencurator demo` copies the bundled fictional catalog into `.opencurator/demo/`, drafts it, approves the proposals, changes one item after the snapshot, and writes. That item is skipped with `stale_snapshot`.

The same steps by hand:

```bash
opencurator run --run-id local --stages prerun,draft,propose
opencurator approve --run-id local --all
opencurator run --run-id local --stages write,readback,register --write
opencurator status --run-id local
```

Logs:

```bash
opencurator --log-level INFO run --run-id local --stages prerun
```

Levels are `DEBUG`, `INFO`, `WARNING`, and `ERROR`.
