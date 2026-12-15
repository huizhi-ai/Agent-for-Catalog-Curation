"""Minimal stdio MCP server.

Tools that only read or review do not publish. The write tool stays off
unless the caller passes ``write: true``, and then the same approval gate
as the CLI applies.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TextIO

from opencurator.batch import plan_batches
from opencurator.config import load_settings
from opencurator.errors import ConfigError, OpenCuratorError, public_error
from opencurator.ids import validate_id
from opencurator.pipeline import RunContext, open_endpoints, run
from opencurator.review import approve as approve_proposal
from opencurator.store import RunFiles

PROTOCOL = "2024-11-05"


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
            "Snapshot, draft, and propose. Does not write to the catalog.",
            {"run_id": _string(), "ids": _array("string"), "config": _string()},
            ["run_id", "ids"],
        ),
        _tool(
            "opencurator_show_proposal",
            "Read one proposal.",
            {"run_id": _string(), "item_id": _string(), "config": _string()},
            ["run_id", "item_id"],
        ),
        _tool(
            "opencurator_approve",
            "Approve or reject a proposal. This does not publish the catalog.",
            {
                "run_id": _string(),
                "item_id": _string(),
                "token": _string(),
                "config": _string(),
                "reject": _boolean(),
            },
            ["run_id", "item_id", "token"],
        ),
        _tool(
            "opencurator_write",
            "Publish approved fields. Refused unless write is true.",
            {
                "run_id": _string(),
                "ids": _array("string"),
                "write": _boolean(),
                "config": _string(),
            },
            ["run_id", "ids"],
        ),
    ]


def handle(message: Mapping[str, Any]) -> dict[str, Any] | None:
    """Answer one JSON-RPC message. Notifications return ``None``."""
    method = str(message.get("method") or "")
    request_id = message.get("id")
    if method.startswith("notifications/"):
        return None
    try:
        if method == "initialize":
            result: Any = {
                "protocolVersion": PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "opencurator", "version": "0.1.0"},
            }
        elif method == "tools/list":
            result = {"tools": tool_list()}
        elif method == "tools/call":
            raw_params = message.get("params")
            params = raw_params if isinstance(raw_params, dict) else {}
            result = _call(str(params.get("name") or ""), params.get("arguments") or {})
        elif method == "ping":
            result = {}
        else:
            return _error(request_id, -32601, f"Unknown method {method}.")
    except (ConfigError, OpenCuratorError, ValueError) as exc:
        return _error(request_id, -32000, str(exc))
    except Exception as exc:
        return _error(request_id, -32000, public_error(exc))
    if request_id is None:
        return None
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def serve(stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    """Read JSON-RPC lines from stdin and write replies to stdout."""
    incoming = stdin or sys.stdin
    outgoing = stdout or sys.stdout
    for line in incoming:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            outgoing.write(json.dumps(_error(None, -32700, "Invalid JSON.")) + "\n")
            continue
        if not isinstance(message, dict):
            outgoing.write(json.dumps(_error(None, -32600, "Request must be an object.")) + "\n")
            continue
        reply = handle(message)
        if reply is not None:
            outgoing.write(json.dumps(reply) + "\n")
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
        run(ctx, ["prerun", "draft", "propose"])
        return _text({"run_id": ctx.run_id, "proposals": _proposal_index(ctx.files)})
    if name == "opencurator_show_proposal":
        files = _files(arguments)
        item_id = validate_id(str(arguments.get("item_id") or ""), "item id")
        proposal = files.load_proposal(item_id)
        if proposal is None:
            raise ConfigError(f"No proposal for {item_id}.")
        return _text(proposal)
    if name == "opencurator_approve":
        files = _files(arguments)
        item_id = validate_id(str(arguments.get("item_id") or ""), "item id")
        token = arguments.get("token")
        if not isinstance(token, str) or not token:
            raise ConfigError("token is required.")
        proposal = approve_proposal(
            files,
            item_id,
            token,
            reject=bool(arguments.get("reject")),
        )
        return _text({"item_id": item_id, "status": proposal.get("status")})
    if name == "opencurator_write":
        if arguments.get("write") is not True:
            raise ConfigError("Refusing to publish. Pass write=true, the same gate as --write.")
        ctx = _context(arguments, write_enabled=True)
        run(ctx, ["write", "readback", "register"])
        return _text({"run_id": ctx.run_id, "write": True})
    raise ConfigError(f"Unknown tool {name}.")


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
        index.append(
            {
                "approval_token": proposal.get("approval_token"),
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
