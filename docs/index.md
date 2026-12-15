# OpenCurator

OpenCurator drafts product-catalog copy, evaluates deterministic YAML rules, asks a person to approve the diff, writes it back only when the live record still matches the snapshot, and verifies the result via readback.

The default model is a fake. The sample catalog is fictional. Nothing is published unless you pass `--write` (or `write: true` in MCP).

- [Quickstart](quickstart.md)
- [Concepts](concepts.md)
- [Configuration](configuration.md)
- [Adapters](adapters.md)
- [Writing a rule pack](packs.md)
- [MCP](mcp.md)
- [Safety model](safety.md)
- [Releasing](releasing.md)
