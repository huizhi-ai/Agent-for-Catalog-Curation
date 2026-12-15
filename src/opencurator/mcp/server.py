"""Zero-dependency stdio MCP server supporting newline & Content-Length framing.

Tools that read, plan, or approve do not publish. Write and restore tools stay
refused unless the caller passes ``write: true``, enforcing the same safety
gates as the CLI.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, BinaryIO, TextIO

from opencurator import __version__
from opencurator.batch import plan_batches
from opencurator.config import load_settings
from opencurator.errors import ConfigError, OpenCuratorError, public_error
from opencurator.ids import validate_id
from opencurator.pipeline import RunContext, open_endpoints, run, summarize
from opencurator.review import approve as approve_proposal
from opencurator.review import proposal_summary
from opencurator.store import ReviewStore, RunFiles

PROTOCOL = "2024-11-05"

_PROMPTS: tuple[dict[str, Any], ...] = (
    {
        "name": "curate-catalog",
        "description": (
            "Run the safe catalog curation workflow: inspect pack/config, draft proposals, "
            "review diffs with the user, and only write after explicit confirmation."
        ),
        "arguments": [
            {
                "name": "run_id",
                "description": "Run identifier (default: curate-1)",
                "required": False,
            }
        ],
    },
    {
        "name": "triage-blocked",
        "description": (
            "Inspect blocked gate findings and register rows for a run and explain concrete "
            "source edits or field drops."
        ),
        "arguments": [
            {"name": "run_id", "description": "Run identifier to triage", "required": True}
        ],
    },
    {
        "name": "review-diff",
        "description": (
            "Summarize pending human-review proposals with before/after copy and approval "
            "fingerprints."
        ),
        "arguments": [
            {"name": "run_id", "description": "Run identifier to summarize", "required": True}
        ],
    },
)


def tool_list() -> list[dict[str, Any]]:
    """Return the tools this server advertises."""
    return [
        _tool(
            "opencurator_plan",
            "Split item ids into deterministic batches. Read only.",
            {"ids": _array("string"), "batch_size": _integer(), "shards": _integer()},
            ["ids"],
        ),
        _tool(
            "opencurator_draft",
            "Snapshot, draft, and propose. Returns approval tokens and summaries without writing.",
            {"run_id": _string(), "ids": _array("string"), "config": _string()},
            ["run_id", "ids"],
        ),
        _tool(
            "opencurator_show_proposal",
            "Read full diff details, blocked findings, and approval token for one proposal.",
            {"run_id": _string(), "item_id": _string(), "config": _string()},
            ["run_id", "item_id"],
        ),
        _tool(
            "opencurator_status",
            "Summarize run stages, open register findings with suggestions, and all proposals.",
            {"run_id": _string(), "config": _string()},
            ["run_id"],
        ),
        _tool(
            "opencurator_approve",
            "Approve or reject a proposal (supports dropping specific fields). Does not publish.",
            {
                "run_id": _string(),
                "item_id": _string(),
                "token": _string(),
                "config": _string(),
                "drop_fields": _array("string"),
                "note": _string(),
                "reject": _boolean(),
            },
            ["run_id", "item_id", "token"],
        ),
        _tool(
            "opencurator_write",
            "Publish approved fields with stale check and readback. Refused unless write is true.",
            {
                "run_id": _string(),
                "ids": _array("string"),
                "write": _boolean(),
                "config": _string(),
            },
            ["run_id", "ids"],
        ),
        _tool(
            "opencurator_restore",
            "Restore fields written by this run unless changed externally. Requires write is true.",
            {
                "run_id": _string(),
                "ids": _array("string"),
                "write": _boolean(),
                "config": _string(),
            },
            ["run_id", "ids"],
        ),
    ]


def resource_list() -> list[dict[str, Any]]:
    """Return read-only MCP resources exposed by this server."""
    return [
        {
            "uri": "opencurator://pack",
            "name": "Active Rule Pack",
            "description": (
                "Fields, capabilities, toggles, and venue zones of the active rule pack."
            ),
            "mimeType": "application/json",
        },
        {
            "uri": "opencurator://config",
            "name": "OpenCurator Configuration",
            "description": (
                "Resolved runtime configuration (secrets remain in environment variables)."
            ),
            "mimeType": "application/json",
        },
    ]


def prompt_list() -> list[dict[str, Any]]:
    """Return reusable MCP workflow prompts."""
    return [dict(item) for item in _PROMPTS]


def handle(message: Mapping[str, Any]) -> dict[str, Any] | None:
    """Answer one JSON-RPC message. Notifications return ``None``."""
    method = str(message.get("method") or "")
    request_id = message.get("id")
    if method.startswith("notifications/"):
        return None
    try:
        result = _dispatch(method, message.get("params"))
    except (ConfigError, OpenCuratorError, ValueError) as exc:
        return _error(request_id, -32000, str(exc))
    except Exception as exc:
        return _error(request_id, -32000, public_error(exc))
    if isinstance(result, _MethodNotFound):
        return _error(request_id, -32601, f"Unknown method {method}.")
    if request_id is None:
        return None
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


class _MethodNotFound:
    pass


def _dispatch(method: str, raw_params: Any) -> Any:
    params = raw_params if isinstance(raw_params, dict) else {}
    if method == "initialize":
        return {
            "protocolVersion": PROTOCOL,
            "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
            "serverInfo": {"name": "opencurator", "version": __version__},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tool_list()}
    if method == "tools/call":
        return _call(str(params.get("name") or ""), params.get("arguments") or {})
    if method == "resources/list":
        return {"resources": resource_list()}
    if method == "resources/read":
        return _read_resource(str(params.get("uri") or ""))
    if method == "prompts/list":
        return {"prompts": prompt_list()}
    if method == "prompts/get":
        return _get_prompt(str(params.get("name") or ""), params.get("arguments"))
    return _MethodNotFound()


def serve(stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    """Serve JSON-RPC over stdio, supporting both newline JSON and Content-Length frames."""
    if stdin is None and stdout is None:
        _serve_bytes(sys.stdin.buffer, sys.stdout.buffer)
        return
    _serve_text(stdin or sys.stdin, stdout or sys.stdout)


def _serve_text(incoming: TextIO, outgoing: TextIO) -> None:
    while True:
        line = incoming.readline()
        if line == "":
            break
        if not line.strip():
            continue
        if line.lower().startswith("content-length:"):
            length = _parse_content_length(line)
            while True:
                hdr = incoming.readline()
                if hdr == "" or hdr.strip() == "":
                    break
            if length is None or length < 0:
                _emit_text(_error(None, -32700, "Invalid Content-Length."), outgoing, framed=True)
                continue
            body = incoming.read(length)
            _handle_payload(body, outgoing, framed=True)
            continue
        _handle_payload(line, outgoing, framed=False)


def _serve_bytes(incoming: BinaryIO, outgoing: BinaryIO) -> None:
    while True:
        raw_line = incoming.readline()
        if raw_line == b"":
            break
        if not raw_line.strip():
            continue
        line_str = raw_line.decode("utf-8", errors="replace")
        if line_str.lower().startswith("content-length:"):
            length = _parse_content_length(line_str)
            while True:
                hdr = incoming.readline()
                if hdr == b"" or hdr.strip() == b"":
                    break
            if length is None or length < 0:
                _emit_bytes(_error(None, -32700, "Invalid Content-Length."), outgoing, framed=True)
                continue
            body_bytes = incoming.read(length)
            _handle_payload_bytes(
                body_bytes.decode("utf-8", errors="replace"), outgoing, framed=True
            )
            continue
        _handle_payload_bytes(line_str, outgoing, framed=False)


def _parse_content_length(line: str) -> int | None:
    _, _, raw_len = line.partition(":")
    try:
        return int(raw_len.strip())
    except ValueError:
        return None


def _handle_payload(text: str, outgoing: TextIO, *, framed: bool) -> None:
    reply, ok = _decode_and_handle(text)
    if reply is not None:
        _emit_text(reply, outgoing, framed=framed and ok)


def _handle_payload_bytes(text: str, outgoing: BinaryIO, *, framed: bool) -> None:
    reply, _ = _decode_and_handle(text)
    if reply is not None:
        _emit_bytes(reply, outgoing, framed=framed)


def _decode_and_handle(text: str) -> tuple[dict[str, Any] | None, bool]:
    try:
        message = json.loads(text)
    except json.JSONDecodeError:
        return _error(None, -32700, "Invalid JSON."), False
    if not isinstance(message, dict):
        return _error(None, -32600, "Request must be an object."), False
    return handle(message), True


def _emit_text(payload: Mapping[str, Any], outgoing: TextIO, *, framed: bool) -> None:
    encoded = json.dumps(payload, ensure_ascii=False)
    if framed:
        raw_bytes = encoded.encode("utf-8")
        outgoing.write(f"Content-Length: {len(raw_bytes)}\r\n\r\n{encoded}")
    else:
        outgoing.write(encoded + "\n")
    outgoing.flush()


def _emit_bytes(payload: Mapping[str, Any], outgoing: BinaryIO, *, framed: bool) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framed:
        outgoing.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
    else:
        outgoing.write(raw + b"\n")
    outgoing.flush()


def _call(name: str, arguments: Any) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise ConfigError("Tool arguments must be an object.")
    if name == "opencurator_plan":
        ids = _ids(arguments.get("ids"))
        planned = plan_batches(
            ids,
            int(arguments.get("batch_size") or 20),
            int(arguments.get("shards") or 2),
        )
        return _text({"batches": planned})
    if name == "opencurator_draft":
        ctx = _context(arguments, write_enabled=False)
        run(ctx, ["prerun", "draft", "propose", "register"])
        return _text(
            {
                "proposals": _proposal_index(ctx.files),
                "register": ctx.store.registrations(ctx.run_id),
                "run_id": ctx.run_id,
            }
        )
    if name == "opencurator_show_proposal":
        files = _files(arguments)
        item_id = validate_id(str(arguments.get("item_id") or ""), "item id")
        proposal = files.load_proposal(item_id)
        if proposal is None:
            raise ConfigError(f"No proposal for {item_id}.")
        return _text(proposal)
    if name == "opencurator_status":
        settings = load_settings(_config_path(arguments))
        run_id = validate_id(str(arguments.get("run_id") or ""), "run id")
        store = ReviewStore(settings.workspace / "state.sqlite")
        files = RunFiles(settings.workspace, run_id)
        return _text(
            {
                "proposals": [proposal_summary(item) for item in files.proposals()],
                "register": store.registrations(run_id),
                "summary": summarize(store, run_id),
            }
        )
    if name == "opencurator_approve":
        files = _files(arguments)
        item_id = validate_id(str(arguments.get("item_id") or ""), "item id")
        token = arguments.get("token")
        if not isinstance(token, str) or not token:
            raise ConfigError("token is required.")
        raw_drops = arguments.get("drop_fields")
        drops = [str(item) for item in raw_drops] if isinstance(raw_drops, list) else None
        proposal = approve_proposal(
            files,
            item_id,
            token,
            reject=bool(arguments.get("reject")),
            note=str(arguments.get("note") or ""),
            drop_fields=drops,
        )
        return _text(
            {
                "dropped_fields": proposal.get("dropped_fields") or [],
                "item_id": item_id,
                "status": proposal.get("status"),
            }
        )
    if name == "opencurator_write":
        if arguments.get("write") is not True:
            raise ConfigError("Refusing to publish. Pass write=true, the same gate as --write.")
        ctx = _context(arguments, write_enabled=True)
        run(ctx, ["write", "readback", "register"])
        return _text(
            {
                "run_id": ctx.run_id,
                "summary": summarize(ctx.store, ctx.run_id),
                "write": True,
            }
        )
    if name == "opencurator_restore":
        if arguments.get("write") is not True:
            raise ConfigError("Refusing to restore. Pass write=true, the same gate as --write.")
        ctx = _context(arguments, write_enabled=True)
        run(ctx, ["restore"])
        return _text(
            {
                "restore": True,
                "run_id": ctx.run_id,
                "summary": summarize(ctx.store, ctx.run_id),
            }
        )
    raise ConfigError(f"Unknown tool {name}.")


def _read_resource(uri: str) -> dict[str, Any]:
    settings = load_settings(None)
    if uri == "opencurator://pack":
        pack = settings.pack
        payload: Any = {
            "cancellation_field": pack.cancellation_field,
            "description": pack.description,
            "fields": [
                {
                    "capability": spec.capability,
                    "instructions": spec.instructions,
                    "name": spec.name,
                }
                for spec in pack.fields
            ],
            "name": pack.name,
            "toggles": {
                "cancellation": pack.toggles.cancellation,
                "evidence": pack.toggles.evidence,
                "reseller_strip": pack.toggles.reseller_strip,
                "venue": pack.toggles.venue,
            },
            "venue_fields": list(pack.venue_fields),
            "version": pack.version,
        }
    elif uri == "opencurator://config":
        payload = {
            "adapters": {
                "source": settings.source.name,
                "target": settings.target.name,
                "target_name": settings.target_name,
            },
            "gates": list(settings.gates),
            "language": settings.language,
            "limits": {"max_items_per_run": settings.max_items},
            "llm": {
                "api_key_env": settings.llm.api_key_env,
                "model": settings.llm.model,
                "provider": settings.llm.provider,
            },
            "pack": settings.pack_name,
            "review_required": settings.review_required,
            "workspace": str(settings.workspace),
        }
    else:
        raise ConfigError(f"Unknown resource {uri}.")
    return {
        "contents": [
            {
                "uri": uri,
                "mimeType": "application/json",
                "text": json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            }
        ]
    }


def _get_prompt(name: str, raw_args: Any) -> dict[str, Any]:
    args = raw_args if isinstance(raw_args, dict) else {}
    run_id = str(args.get("run_id") or "curate-1")
    if name == "curate-catalog":
        text = (
            f"1. Read `opencurator://pack` and `opencurator://config`.\n"
            f"2. Plan items via `opencurator_plan` if needed, then run `opencurator_draft` with "
            f"`run_id={run_id!r}` (read-only: nothing is written).\n"
            f"3. Inspect each proposal and blocked finding via `opencurator_status` / "
            f"`opencurator_show_proposal`, present the before/after diffs to the user, and wait "
            f"for explicit human approval before calling `opencurator_approve`.\n"
            f"4. Only call `opencurator_write(..., write=true)` after the user confirms."
        )
    elif name == "triage-blocked":
        text = (
            f"Call `opencurator_status` for `run_id={run_id!r}`. Group all open register rows by "
            f"`reason_code` (`evidence_number`, `refund_conflict`, `venue_mismatch`, "
            f"`stale_snapshot`) and propose concrete source edits or `drop_fields` actions."
        )
    elif name == "review-diff":
        text = (
            f"Call `opencurator_status` for `run_id={run_id!r}` and format a clean review table "
            f"showing `item_id`, field diffs (`old` vs `new`), blocked notes, and exact "
            f"`approval_token` values."
        )
    else:
        raise ConfigError(f"Unknown prompt {name}.")
    return {
        "description": next(item["description"] for item in _PROMPTS if item["name"] == name),
        "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
    }


def _context(arguments: Mapping[str, Any], *, write_enabled: bool) -> RunContext:
    settings = load_settings(_config_path(arguments))
    source, target, llm, gate, store = open_endpoints(settings)
    raw_ids = arguments.get("ids")
    item_ids = _ids(raw_ids) if raw_ids else source.list_ids(None)
    if len(item_ids) > settings.max_items:
        raise ConfigError(f"Refusing to run {len(item_ids)} items; limit is {settings.max_items}.")
    run_id = validate_id(str(arguments.get("run_id") or ""), "run id")
    return RunContext(
        run_id=run_id,
        settings=settings,
        source=source,
        target=target,
        llm=llm,
        gate=gate,
        store=store,
        files=RunFiles(settings.workspace, run_id),
        item_ids=item_ids,
        write_enabled=write_enabled,
    )


def _files(arguments: Mapping[str, Any]) -> RunFiles:
    settings = load_settings(_config_path(arguments))
    return RunFiles(settings.workspace, validate_id(str(arguments.get("run_id") or ""), "run id"))


def _config_path(arguments: Mapping[str, Any]) -> Path | None:
    raw = arguments.get("config")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return Path(raw)


def _ids(value: Any) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ConfigError("ids must be a non-empty list.")
    return [validate_id(str(item), "item id") for item in value]


def _proposal_index(files: RunFiles) -> list[dict[str, Any]]:
    index: list[dict[str, Any]] = []
    for proposal in files.proposals():
        blocked = proposal.get("blocked") or []
        index.append(
            {
                "approval_token": proposal.get("approval_token"),
                "blocked_codes": [
                    str(note.get("code") or "") for note in blocked if isinstance(note, dict)
                ],
                "blocked_count": len(blocked),
                "changes": len(proposal.get("changes") or []),
                "item_id": proposal.get("item_id"),
                "status": proposal.get("status"),
            }
        )
    return index


def _text(payload: Any) -> dict[str, Any]:
    return {
        "content": [
            {"type": "text", "text": json.dumps(payload, ensure_ascii=False, sort_keys=True)}
        ]
    }


def _tool(
    name: str, description: str, properties: dict[str, Any], required: list[str]
) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": required},
    }


def _string() -> dict[str, str]:
    return {"type": "string"}


def _integer() -> dict[str, str]:
    return {"type": "integer"}


def _boolean() -> dict[str, str]:
    return {"type": "boolean"}


def _array(item_type: str) -> dict[str, Any]:
    return {"type": "array", "items": {"type": item_type}}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
