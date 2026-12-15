---
name: opencurator
description: Safety-gated AI product catalog curation pipeline, local Review Studio UI, CLI, and stdio MCP server by Huizhi AI. Use when the user asks to install OpenCurator, connect its MCP server, run an offline catalog curation demo, inspect proposal diffs and RuleGate blocks (refund conflicts, new numbers/benefits, venue mismatches), review/approve items by SHA fingerprint, or safely publish changes with stale-snapshot protection and readback verification.
---

# OpenCurator

Safe AI agent for product-catalog content curation (`Python >= 3.10`, Apache-2.0) by [Huizhi AI](https://github.com/huizhi-ai).

## Safety Invariants (Never Bypass)

- **Writes stay OFF by default**: `opencurator_draft` and `opencurator_approve` never modify the target catalog. Target writes require explicit `write=true` in `opencurator_write` or `--write` on CLI, after human confirmation.
- **Show diffs & wait for human approval**: Present old/new diffs and any `blocked` / `open` register findings before calling `opencurator_approve`.
- **Stale protection**: Non-target field drift triggers `stale_snapshot` and skips writing.

## 1. Verify or Install

Check if installed:

```bash
opencurator --version 2>/dev/null
```

Install cleanly from GitHub (or try immediately via `uvx`):

```bash
pip install "git+https://github.com/huizhi-ai/OpenCurator.git"
# Or ephemeral run:
uvx --from "git+https://github.com/huizhi-ai/OpenCurator.git" opencurator demo
```

## 2. Connect via Stdio MCP (`opencurator mcp`)

Print copyable registration commands and JSON snippets:

```bash
opencurator mcp-config --json
```

Or register directly:
- **Claude Code**: `claude mcp add opencurator -- opencurator mcp`
- **Codex CLI**: `codex mcp add opencurator -- opencurator mcp`

## 3. MCP Primitives & CLI Equivalents

| Goal | MCP Primitive | CLI Equivalent |
|---|---|---|
| Try complete offline demo / web review | — | `opencurator demo` / `opencurator ui --demo` |
| Initialize starter config & catalog | — | `opencurator init` |
| Batch split item ids deterministically | `opencurator_plan` | `opencurator plan --ids a,b,c` |
| Snapshot, draft via LLM/mock, run RuleGate | `opencurator_draft` | `opencurator run --run-id ID --stages prerun,draft,propose,register` |
| Inspect run counts, register, proposals | `opencurator_status` | `opencurator status --run-id ID` / `opencurator diff --run-id ID` |
| Read single proposal full diff | `opencurator_show_proposal` | `opencurator diff --run-id ID --item ITEM_ID --format md` |
| Record human approval / drop fields / reject | `opencurator_approve` | `opencurator approve --run-id ID --item ITEM_ID --token TOKEN` |
| Publish approved diffs (requires `write=true`) | `opencurator_write` | `opencurator run --run-id ID --stages write,readback,register --write` |
| Roll back run fields (requires `write=true`) | `opencurator_restore` | `opencurator restore --run-id ID --write` |
| Read active rule pack / config | `opencurator://pack`, `opencurator://config` | `opencurator check` |
| Guided prompts | `curate-catalog`, `triage-blocked`, `review-diff` | — |
