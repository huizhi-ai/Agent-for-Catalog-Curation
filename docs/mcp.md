# MCP

```bash
opencurator mcp
# Or print client snippets (Claude Code, Codex CLI, Cursor, Antigravity):
opencurator mcp-config --json
```

The process speaks JSON-RPC over stdin and stdout (supporting both newline-delimited JSON and `Content-Length` framing). It does not open a network port.

## Tools

| Tool | Effect |
| --- | --- |
| `opencurator_plan` | Split ids deterministically. Read only. |
| `opencurator_draft` | Snapshot, draft, propose, and register. Does not write. |
| `opencurator_status` | Summarize run counts, open register findings, and all proposals. |
| `opencurator_show_proposal` | Read full diff details and approval token for one proposal. |
| `opencurator_approve` | Approve, drop fields, or reject a proposal. Does not publish. |
| `opencurator_write` | Publish only when `write` is `true`. Approval & stale gates match the CLI. |
| `opencurator_restore` | Restore written fields unless externally modified (`write: true` required). |

## Resources & Prompts

- Resources: `opencurator://pack` (active rule pack schema), `opencurator://config` (non-secret runtime configuration)
- Prompts: `curate-catalog`, `triage-blocked`, `review-diff`

A client that omits `write` or sets it to false on `opencurator_write` or `opencurator_restore` receives an error and the catalog stays untouched.
