"""Human review proposals and approval fingerprints."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from opencurator.errors import ReviewError
from opencurator.hashing import approval_token
from opencurator.store import RunFiles, utc_now
from opencurator.textutil import as_text

WAITING = "WAITING_FOR_HUMAN"
APPROVED = "APPROVED"
REJECTED = "REJECTED"


def build_proposal(
    run_id: str,
    item_id: str,
    snapshot: Mapping[str, Any],
    draft: Mapping[str, Any],
) -> dict[str, Any]:
    """Create a review document from a draft."""
    changes: list[dict[str, str]] = []
    loaded = draft.get("changes")
    raw_changes: dict[str, Any] = loaded if isinstance(loaded, dict) else {}
    for field_name in sorted(raw_changes):
        new_value = raw_changes[field_name]
        if not isinstance(new_value, str):
            continue
        changes.append(
            {"field": field_name, "old": as_text(snapshot.get(field_name)), "new": new_value}
        )
    pairs = {row["field"]: row["new"] for row in changes}
    return {
        "approval_token": approval_token(pairs),
        "approved_by": "",
        "blocked": list(draft.get("blocked") or []),
        "changes": changes,
        "dropped_fields": [],
        "info": list(draft.get("info") or []),
        "item_id": item_id,
        "note": "",
        "run_id": run_id,
        "status": WAITING,
    }


def pairs_from_proposal(proposal: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Return the field values a reviewer can still publish."""
    dropped = {str(field) for field in proposal.get("dropped_fields") or []}
    pairs: list[tuple[str, str]] = []
    for change in proposal.get("changes") or []:
        if not isinstance(change, dict):
            continue
        field_name = str(change.get("field") or "")
        if not field_name or field_name in dropped or change.get("status") == REJECTED:
            continue
        pairs.append((field_name, str(change.get("new") or "")))
    pairs.sort()
    return pairs


def approve(
    files: RunFiles,
    item_id: str,
    token: str | None,
    *,
    by: str = "human",
    reject: bool = False,
    note: str = "",
    drop_fields: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Approve or reject a proposal. The fingerprint must match before any edit."""
    proposal = files.load_proposal(item_id)
    if proposal is None:
        raise ReviewError(f"No proposal for {item_id}")
    if token is not None and token != proposal.get("approval_token"):
        raise ReviewError(f"Approval fingerprint does not match for {item_id}")
    if token is None:
        raise ReviewError(f"An approval fingerprint is required for {item_id}")
    drops = {field.strip() for field in (drop_fields or []) if field and field.strip()}
    if drops and not reject:
        for change in proposal.get("changes") or []:
            if isinstance(change, dict) and str(change.get("field")) in drops:
                change["status"] = REJECTED
        existing = {str(field) for field in proposal.get("dropped_fields") or []}
        proposal["dropped_fields"] = sorted(existing | drops)
        draft = files.load(item_id, "draft") or {"changes": {}}
        changes = dict(draft.get("changes") or {})
        for field_name in drops:
            changes.pop(field_name, None)
        draft["changes"] = changes
        files.save(item_id, "draft", draft)
    proposal["approved_at"] = utc_now()
    proposal["approved_by"] = by
    proposal["note"] = note
    proposal["status"] = REJECTED if reject else APPROVED
    files.save_proposal(item_id, proposal)
    return proposal


def approve_all(
    files: RunFiles,
    *,
    by: str = "human",
    note: str = "",
    drop_fields: Sequence[str] | None = None,
    item_ids: Sequence[str] | None = None,
) -> list[str]:
    """Approve waiting proposals. Each call uses that proposal's own fingerprint."""
    done: list[str] = []
    for proposal in files.proposals():
        item_id = str(proposal.get("item_id") or "")
        if item_ids is not None and item_id not in item_ids:
            continue
        if proposal.get("status") != WAITING:
            continue
        token = proposal.get("approval_token")
        if not isinstance(token, str):
            continue
        approve(files, item_id, token, by=by, note=note, drop_fields=drop_fields)
        done.append(item_id)
    return done


def publication_changes(
    proposal: Mapping[str, Any] | None, draft_changes: Mapping[str, str]
) -> tuple[str, dict[str, str]]:
    """Decide whether a draft may be written.

    Returns a status of ``ok``, ``waiting_for_human``, or ``draft_changed`` and
    the field map that is still approved.
    """
    if proposal is None or proposal.get("status") != APPROVED:
        return "waiting_for_human", {}
    allowed = dict(pairs_from_proposal(proposal))
    if sorted(draft_changes.items()) != sorted(allowed.items()):
        return "draft_changed", {}
    return "ok", allowed
