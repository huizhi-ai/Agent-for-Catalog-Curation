"""Pipeline stages: snapshot, draft, review, guarded write, readback, restore."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from opencurator.config import AdapterSettings, Settings
from opencurator.errors import ConfigError, ProviderError, public_error
from opencurator.hashing import digest, idem_key
from opencurator.interfaces import Gate, LLMProvider, SourceAdapter, TargetAdapter
from opencurator.logging import get_logger
from opencurator.models import ProviderConfig
from opencurator.registry import load_symbol
from opencurator.review import (
    APPROVED,
    WAITING,
    approve,
    build_proposal,
    pairs_from_proposal,
    publication_changes,
)
from opencurator.safety import classify_write, drift_keys
from opencurator.store import ReviewStore, RunFiles, utc_now
from opencurator.textutil import as_text

STAGES: tuple[str, ...] = (
    "prerun",
    "draft",
    "propose",
    "write",
    "readback",
    "restore",
    "register",
)


@dataclass
class RunContext:
    """Everything one run needs. Writes stay off unless ``write_enabled`` is set."""

    run_id: str
    settings: Settings
    source: SourceAdapter
    target: TargetAdapter
    llm: LLMProvider
    gate: Gate
    store: ReviewStore
    files: RunFiles
    item_ids: list[str]
    write_enabled: bool
    approve_token: str | None = None


def build_adapter(spec: AdapterSettings) -> Any:
    """Construct a registered adapter."""
    cls = load_symbol("opencurator.adapters", spec.name)
    try:
        return cls(**spec.options)
    except TypeError as exc:
        raise ConfigError(f"Adapter {spec.name} rejected its options: {exc}") from exc


def build_llm(settings: Settings) -> Any:
    """Construct the configured LLM provider."""
    cls = load_symbol("opencurator.llm_providers", settings.llm.provider)
    config = ProviderConfig(
        model=settings.llm.model,
        api_url=settings.llm.api_url,
        api_key_env=settings.llm.api_key_env,
        timeout_sec=settings.llm.timeout_sec,
        temperature=settings.llm.temperature,
        fixtures=settings.fixtures,
    )
    return cls(config)


def build_gate(settings: Settings) -> Any:
    """Construct the first configured gate."""
    cls = load_symbol("opencurator.gates", settings.gates[0])
    return cls()


def open_endpoints(settings: Settings) -> tuple[Any, Any, Any, Any, ReviewStore]:
    """Build adapters, the provider, the gate, and the review store."""
    source = build_adapter(settings.source)
    target = source if _same_endpoint(settings) else build_adapter(settings.target)
    return (
        source,
        target,
        build_llm(settings),
        build_gate(settings),
        ReviewStore(settings.workspace / "state.sqlite"),
    )


def _same_endpoint(settings: Settings) -> bool:
    if settings.source.name != settings.target.name:
        return False
    left = settings.source.options.get("path")
    right = settings.target.options.get("path")
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    return Path(left).expanduser().resolve() == Path(right).expanduser().resolve()


def run(ctx: RunContext, stages: Sequence[str], *, record_run: bool = True) -> None:
    """Run the named stages for every selected item."""
    unknown = [stage for stage in stages if stage not in STAGES]
    if unknown:
        raise ConfigError("Unknown stages: " + ", ".join(unknown))
    get_logger("pipeline").info(
        "run %s stages=%s items=%s write=%s",
        ctx.run_id,
        ",".join(stages),
        len(ctx.item_ids),
        ctx.write_enabled,
    )
    if record_run:
        _save_run_file(ctx, stages)
    handlers: dict[str, Callable[[RunContext], None]] = {
        "prerun": run_prerun,
        "draft": run_draft,
        "propose": run_propose,
        "write": run_write,
        "readback": run_readback,
        "restore": run_restore,
        "register": run_register,
    }
    for stage in stages:
        handlers[stage](ctx)


def _save_run_file(ctx: RunContext, stages: Sequence[str]) -> None:
    ctx.files.save_run(
        {
            "created_at": utc_now(),
            "item_ids": list(ctx.item_ids),
            "language": ctx.settings.language,
            "pack": ctx.settings.pack.name,
            "pack_version": ctx.settings.pack.version,
            "review_required": ctx.settings.review_required,
            "run_id": ctx.run_id,
            "stages": list(stages),
            "write_enabled": ctx.write_enabled,
        }
    )


def run_prerun(ctx: RunContext) -> None:
    """Snapshot every selected item."""
    _each(ctx, "prerun", _prerun_one)


def run_draft(ctx: RunContext) -> None:
    """Ask the provider for a draft and run the rule gate."""
    _each(ctx, "draft", _draft_one)


def run_propose(ctx: RunContext) -> None:
    """Write review proposals for items that changed or were flagged."""
    _each(ctx, "propose", _propose_one)


def run_write(ctx: RunContext) -> None:
    """Write approved fields when the live record still matches the snapshot."""
    _each(ctx, "write", _write_one)


def run_readback(ctx: RunContext) -> None:
    """Verify writes and restore this run's fields when the record drifted."""
    _each(ctx, "readback", _readback_one)


def run_restore(ctx: RunContext) -> None:
    """Restore fields this run wrote, unless a third value is now present."""
    if not ctx.write_enabled:
        raise ConfigError("restore writes to the target; pass --write")
    _each(ctx, "restore", _restore_one)


def run_register(ctx: RunContext) -> None:
    """Export the register for this run."""
    path = ctx.settings.workspace / "register" / f"{ctx.run_id}.csv"
    count = ctx.store.export_csv(ctx.run_id, path)
    ctx.store.event(ctx.run_id, "*", "register", "ok", {"rows": count, "path": str(path)})


def summarize(store: ReviewStore, run_id: str) -> dict[str, Any]:
    """Count events and register rows for a run."""
    events = store.events(run_id)
    rows = store.registrations(run_id)
    stages: dict[str, dict[str, int]] = {}
    for event in events:
        bucket = stages.setdefault(str(event["stage"]), {})
        status = str(event["status"])
        bucket[status] = bucket.get(status, 0) + 1
    return {
        "register_info": sum(1 for row in rows if row["status"] == "info"),
        "register_open": sum(1 for row in rows if row["status"] == "open"),
        "reason_codes": sorted({str(row["reason_code"]) for row in rows}),
        "run_id": run_id,
        "stages": stages,
    }


def _each(ctx: RunContext, stage: str, handler: Callable[[RunContext, str], None]) -> None:
    for item_id in ctx.item_ids:
        try:
            handler(ctx, item_id)
        except Exception as exc:
            message = public_error(exc)
            ctx.store.event(ctx.run_id, item_id, stage, "error", {"error": message})
            ctx.store.register(ctx.run_id, item_id, "*", "exception", message, stage, "open")


def _prerun_one(ctx: RunContext, item_id: str) -> None:
    snapshot = ctx.source.fetch_snapshot(item_id)
    ctx.files.save(item_id, "snapshot", snapshot)
    ctx.store.event(ctx.run_id, item_id, "prerun", "ok", {})


def _draft_one(ctx: RunContext, item_id: str) -> None:
    snapshot = ctx.files.load(item_id, "snapshot")
    if snapshot is None:
        ctx.store.event(ctx.run_id, item_id, "draft", "skip", {"reason": "no_snapshot"})
        return
    fields = [name for name in ctx.settings.pack.writable() if name in snapshot]
    messages = _messages(ctx, snapshot, fields)
    source_fields = {name: as_text(snapshot.get(name)) for name in fields}
    try:
        completion = ctx.llm.complete(
            messages,
            {"item_id": item_id, "source_fields": source_fields},
        )
        model_fields = parse_model_object(completion.text)
    except ProviderError as exc:
        _save_invalid(ctx, item_id, str(exc))
        return
    assessment = ctx.gate.assess(snapshot, model_fields, ctx.settings.pack)
    draft = {
        "blocked": [
            {"field": note.field, "code": note.code, "reason": note.reason}
            for note in assessment.blocked
        ],
        "changes": dict(assessment.changes),
        "info": [
            {"field": note.field, "code": note.code, "reason": note.reason}
            for note in assessment.info
        ],
        "item_id": item_id,
        "usage": dict(completion.usage),
    }
    ctx.files.save(item_id, "draft", draft)
    for note in assessment.blocked:
        ctx.store.register(ctx.run_id, item_id, note.field, note.code, note.reason, "draft", "open")
    for note in assessment.info:
        ctx.store.register(ctx.run_id, item_id, note.field, note.code, note.reason, "draft", "info")
    ctx.store.event(
        ctx.run_id,
        item_id,
        "draft",
        "ok",
        {
            "blocked": len(assessment.blocked),
            "changes": len(assessment.changes),
            "info": len(assessment.info),
        },
    )
    _attach_assets(ctx, item_id, snapshot)


def _attach_assets(ctx: RunContext, item_id: str, snapshot: Mapping[str, Any]) -> None:
    spec = ctx.settings.assets
    if spec is None:
        return
    from opencurator.models import AssetConfig
    from opencurator.registry import load_symbol

    provider = load_symbol("opencurator.assets", spec.provider)(
        AssetConfig(
            api_key_env=spec.api_key_env,
            base_url=spec.base_url,
            fixtures=spec.fixtures,
        )
    )
    query = as_text(snapshot.get(spec.query_field))
    try:
        found = provider.search(query, spec.limit)
    except Exception as exc:
        ctx.store.event(
            ctx.run_id,
            item_id,
            "draft",
            "asset_skipped",
            {"error": public_error(exc)},
        )
        return
    ctx.files.save(
        item_id,
        "assets",
        {"assets": [item.to_dict() for item in found], "query": query},
    )


def _save_invalid(ctx: RunContext, item_id: str, reason: str) -> None:
    draft = {
        "blocked": [{"field": "*", "code": "model_invalid", "reason": reason}],
        "changes": {},
        "info": [],
        "item_id": item_id,
        "usage": {},
    }
    ctx.files.save(item_id, "draft", draft)
    ctx.store.register(ctx.run_id, item_id, "*", "model_invalid", reason, "draft", "open")
    ctx.store.event(ctx.run_id, item_id, "draft", "model_invalid", {})


def _propose_one(ctx: RunContext, item_id: str) -> None:
    snapshot = ctx.files.load(item_id, "snapshot")
    draft = ctx.files.load(item_id, "draft")
    if snapshot is None or draft is None:
        ctx.store.event(ctx.run_id, item_id, "propose", "skip", {"reason": "no_draft"})
        return
    changes = draft.get("changes") or {}
    blocked = draft.get("blocked") or []
    info = draft.get("info") or []
    if not changes and not blocked and not info:
        ctx.store.event(ctx.run_id, item_id, "propose", "unchanged", {})
        return
    proposal = build_proposal(ctx.run_id, item_id, snapshot, draft)
    existing = ctx.files.load_proposal(item_id)
    if existing is not None and _same_review(existing, proposal):
        ctx.store.event(ctx.run_id, item_id, "propose", "kept", {"status": existing.get("status")})
        return
    ctx.files.save_proposal(item_id, proposal)
    ctx.store.event(
        ctx.run_id,
        item_id,
        "propose",
        WAITING,
        {"changes": len(proposal["changes"])},
    )


def _write_one(ctx: RunContext, item_id: str) -> None:
    draft = ctx.files.load(item_id, "draft")
    snapshot = ctx.files.load(item_id, "snapshot")
    if draft is None or snapshot is None:
        ctx.store.event(ctx.run_id, item_id, "write", "skip", {"reason": "no_draft"})
        return
    changes = _string_map(draft.get("changes"))
    if not changes:
        ctx.store.event(ctx.run_id, item_id, "write", "nothing_to_write", {})
        return
    if ctx.settings.review_required:
        proposal = ctx.files.load_proposal(item_id)
        if (
            proposal
            and proposal.get("status") == WAITING
            and ctx.approve_token
            and proposal.get("approval_token") == ctx.approve_token
        ):
            approve(ctx.files, item_id, ctx.approve_token, by="cli")
            proposal = ctx.files.load_proposal(item_id)
        status, allowed = publication_changes(proposal, changes)
        if status != "ok":
            if ctx.write_enabled and status == "waiting_for_human":
                ctx.store.register(
                    ctx.run_id,
                    item_id,
                    "*",
                    "not_approved",
                    "write requested before approval",
                    "write",
                    "open",
                )
            if status == "draft_changed":
                ctx.store.register(
                    ctx.run_id,
                    item_id,
                    "*",
                    "draft_changed",
                    "draft no longer matches the approved proposal",
                    "write",
                    "open",
                )
            ctx.store.event(ctx.run_id, item_id, "write", status, {})
            return
        changes = allowed
    if not changes:
        ctx.store.event(ctx.run_id, item_id, "write", "nothing_to_write", {})
        return
    live = ctx.source.fetch_live(item_id)
    drifted = drift_keys(snapshot, live, set(changes))
    if drifted:
        reason = "Target fields changed since the snapshot: " + ", ".join(drifted)
        ctx.store.register(ctx.run_id, item_id, "*", "stale_snapshot", reason, "write", "open")
        ctx.store.event(ctx.run_id, item_id, "write", "stale_snapshot", {"fields": drifted})
        return
    ctx.files.save(item_id, "live_before", live)
    original = {field: as_text(live.get(field)) for field in changes}
    pending: dict[str, str] = {}
    skipped: list[str] = []
    for field_name, value in changes.items():
        key = idem_key(ctx.settings.target_name, item_id, field_name, value)
        previous = ctx.store.applied(key)
        if previous:
            skipped.append(field_name)
            ctx.store.register(
                ctx.run_id,
                item_id,
                field_name,
                "idempotent_skip",
                f"already written in run {previous['run_id']}",
                "write",
                "info",
            )
            continue
        pending[field_name] = value
    if not pending:
        ctx.files.save(
            item_id,
            "written",
            {
                "applied": {},
                "dry_run": False,
                "item_id": item_id,
                "real": False,
                "skipped": skipped,
            },
        )
        ctx.store.event(ctx.run_id, item_id, "write", "idempotent_skip", {"fields": skipped})
        return
    if not ctx.write_enabled:
        ctx.files.save(
            item_id,
            "written",
            {"applied": {}, "dry_run": True, "item_id": item_id, "planned": pending, "real": False},
        )
        ctx.store.event(ctx.run_id, item_id, "write", "dry_run", {"fields": sorted(pending)})
        return
    try:
        ctx.target.write(item_id, pending, digest(pending))
    except Exception as exc:
        _recover_write(ctx, item_id, pending, original, exc)
        return
    _mark_written(ctx, item_id, pending, original, skipped)


def _recover_write(
    ctx: RunContext,
    item_id: str,
    pending: Mapping[str, str],
    original: Mapping[str, str],
    exc: BaseException,
) -> None:
    message = public_error(exc)
    try:
        probed = ctx.source.fetch_live(item_id)
    except Exception as probe_exc:
        reason = f"{message}; live check failed: {public_error(probe_exc)}"
        ctx.store.register(ctx.run_id, item_id, "*", "write_uncertain", reason, "write", "open")
        ctx.store.event(ctx.run_id, item_id, "write", "write_uncertain", {})
        return
    verdict = classify_write(probed, pending, original)
    if verdict == "applied":
        _mark_written(ctx, item_id, pending, original, [])
        ctx.store.event(ctx.run_id, item_id, "write", "ok_after_probe", {})
        return
    if verdict == "conflict":
        ctx.store.register(
            ctx.run_id,
            item_id,
            "*",
            "write_uncertain",
            f"{message}; live value matches neither the draft nor the previous text",
            "write",
            "open",
        )
        ctx.store.event(ctx.run_id, item_id, "write", "write_uncertain", {})
        return
    ctx.store.register(ctx.run_id, item_id, "*", "write_failed", message, "write", "open")
    ctx.store.event(ctx.run_id, item_id, "write", "write_failed", {})


def _mark_written(
    ctx: RunContext,
    item_id: str,
    pending: Mapping[str, str],
    original: Mapping[str, str],
    skipped: Sequence[str],
) -> None:
    for field_name, value in pending.items():
        key = idem_key(ctx.settings.target_name, item_id, field_name, value)
        ctx.store.mark_applied(
            key,
            ctx.settings.target_name,
            item_id,
            field_name,
            digest(value),
            ctx.run_id,
        )
    ctx.files.save(
        item_id,
        "written",
        {
            "applied": dict(pending),
            "dry_run": False,
            "item_id": item_id,
            "original": {field: original.get(field, "") for field in pending},
            "real": True,
            "skipped": list(skipped),
        },
    )
    ctx.store.event(ctx.run_id, item_id, "write", "ok", {"fields": sorted(pending)})


def _readback_one(ctx: RunContext, item_id: str) -> None:
    written = ctx.files.load(item_id, "written")
    if not written or not written.get("real"):
        ctx.store.event(ctx.run_id, item_id, "readback", "skip", {"reason": "no_write"})
        return
    applied_text = _string_map(written.get("applied"))
    if not applied_text:
        ctx.store.event(ctx.run_id, item_id, "readback", "skip", {"reason": "no_fields"})
        return
    live = ctx.source.fetch_live(item_id)
    echoed = ctx.target.readback(item_id, list(applied_text))
    live_before = (
        ctx.files.load(item_id, "live_before") or ctx.files.load(item_id, "snapshot") or {}
    )
    target_ok = all(as_text(live.get(field)) == value for field, value in applied_text.items())
    echo_ok = all(as_text(echoed.get(field)) == value for field, value in applied_text.items())
    drifted = drift_keys(live_before, live, set(applied_text))
    ctx.files.save(
        item_id,
        "readback",
        {"echo_ok": echo_ok, "other_fields": drifted, "target_ok": target_ok},
    )
    if target_ok and echo_ok and not drifted:
        ctx.store.event(ctx.run_id, item_id, "readback", "ok", {})
        return
    ctx.store.register(
        ctx.run_id,
        item_id,
        "*",
        "readback_mismatch",
        "readback did not match the write",
        "readback",
        "open",
    )
    ctx.store.event(ctx.run_id, item_id, "readback", "mismatch", {"fields": drifted})
    _restore_fields(ctx, item_id, applied_text, _string_map(written.get("original")))


def _restore_one(ctx: RunContext, item_id: str) -> None:
    written = ctx.files.load(item_id, "written")
    if not written or not written.get("real"):
        ctx.store.event(ctx.run_id, item_id, "restore", "skip", {"reason": "no_write"})
        return
    _restore_fields(
        ctx,
        item_id,
        _string_map(written.get("applied")),
        _string_map(written.get("original")),
    )


def _restore_fields(
    ctx: RunContext,
    item_id: str,
    applied: Mapping[str, str],
    original: Mapping[str, str],
) -> None:
    live = ctx.source.fetch_live(item_id)
    safe: dict[str, str] = {}
    conflicts: list[str] = []
    for field_name, new_value in applied.items():
        current = as_text(live.get(field_name))
        prior = original.get(field_name, "")
        if current == new_value:
            safe[field_name] = prior
        elif current != prior:
            conflicts.append(field_name)
    if conflicts:
        ctx.store.register(
            ctx.run_id,
            item_id,
            ",".join(conflicts),
            "restore_conflict",
            "live value is neither the write nor the previous text",
            "restore",
            "open",
        )
        ctx.store.event(ctx.run_id, item_id, "restore", "conflict", {"fields": conflicts})
    if not safe:
        return
    if not ctx.write_enabled:
        ctx.store.event(ctx.run_id, item_id, "restore", "dry_run", {"fields": sorted(safe)})
        return
    ctx.target.restore(item_id, safe)
    ctx.store.event(ctx.run_id, item_id, "restore", "restored", {"fields": sorted(safe)})


def _messages(
    ctx: RunContext, snapshot: Mapping[str, Any], fields: Sequence[str]
) -> list[dict[str, str]]:
    pack = ctx.settings.pack
    payload = {
        "context": {
            "attraction": as_text(snapshot.get("attraction")),
            "city": as_text(snapshot.get("city")),
        },
        "fields": {name: as_text(snapshot.get(name)) for name in fields},
        "instructions": {
            name: spec.instructions for name in fields if (spec := pack.field(name)) is not None
        },
        "item_id": as_text(snapshot.get("item_id")),
    }
    user = pack.prompts["user"].replace(
        "{payload}", json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    )
    return [
        {"role": "system", "content": pack.prompts["system"]},
        {"role": "user", "content": user},
    ]


def _same_review(existing: dict[str, Any] | None, proposal: Mapping[str, Any]) -> bool:
    if existing is None or existing.get("status") not in {APPROVED, "REJECTED"}:
        return False
    return pairs_from_proposal(existing) == pairs_from_proposal(proposal)


def _string_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items() if isinstance(item, str)}


def parse_model_object(text: str) -> dict[str, str]:
    """Parse a JSON object of strings, accepting a fenced block."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?", "", stripped).strip()
        if stripped.endswith("```"):
            stripped = stripped[:-3].strip()
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        raise ProviderError("Model output was not JSON") from None
    if not isinstance(payload, dict):
        raise ProviderError("Model output must be a JSON object")
    result: dict[str, str] = {}
    for key, value in payload.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ProviderError("Model output must map strings to strings")
        result[key] = value
    return result
