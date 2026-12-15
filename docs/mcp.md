# MCP

```bash
opencurator mcp
```

The process speaks JSON-RPC over stdin and stdout. It does not open a network port.

| Tool | Effect |
| --- | --- |
| `opencurator_plan` | Split ids. Read only. |
| `opencurator_draft` | Snapshot, draft, and propose. Does not write. |
| `opencurator_show_proposal` | Read one proposal. |
| `opencurator_approve` | Approve or reject. Does not publish. |
| `opencurator_write` | Publish only when `write` is `true`. Approval rules match the CLI. |

A client that omits `write` or sets it to false receives an error and the catalog is left unchanged.

Pass `config` when the packaged defaults do not point at the catalog you want. `run_id` and `ids` select the run.
