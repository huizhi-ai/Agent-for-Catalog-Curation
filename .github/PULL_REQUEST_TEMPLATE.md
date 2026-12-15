## Summary

-

## Safety

- [ ] Writes still require `--write` and, by default, an approved proposal
- [ ] Sample data is synthetic
- [ ] No new secrets, private addresses, or real catalog identifiers

## Checks

- [ ] `ruff check .` and `ruff format --check .`
- [ ] `mypy`
- [ ] `pytest` coverage stays at or above 85%
- [ ] `opencurator demo` still shows a stale skip
