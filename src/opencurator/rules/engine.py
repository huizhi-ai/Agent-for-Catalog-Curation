"""Deterministic publication gates. Every list and threshold comes from the pack."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from opencurator.models import Assessment, FieldNote, RulePack
from opencurator.textutil import (
    as_text,
    contains_phrase,
    matching_phrases,
    normalize,
    number_tokens,
)


def _sentences(text: str) -> list[str]:
    parts = re_split(text)
    return [part.strip() for part in parts if part.strip()]


def re_split(text: str) -> list[str]:
    """Split copy into sentences on Latin and CJK punctuation."""
    return re.split(r"[\n。；;]+|(?<=[.!?])\s+", text)


def _conditional(sentence: str, pack: RulePack) -> bool:
    return contains_phrase(sentence, pack.refund_conditions)


def refund_conflict(text: str, pack: RulePack) -> bool:
    """True when unconditional no-refund and full-refund claims share a field."""
    sentences = _sentences(text)
    blocked = [
        sentence
        for sentence in sentences
        if contains_phrase(sentence, pack.refund_no) and not _conditional(sentence, pack)
    ]
    allowed = [
        sentence
        for sentence in sentences
        if contains_phrase(sentence, pack.refund_yes) and not _conditional(sentence, pack)
    ]
    return bool(blocked and allowed)


def refund_grey(text: str, pack: RulePack) -> bool:
    """True when both sides of a refund claim exist and both are conditional."""
    if refund_conflict(text, pack):
        return False
    sentences = _sentences(text)
    blocked = [
        sentence
        for sentence in sentences
        if contains_phrase(sentence, pack.refund_no) and _conditional(sentence, pack)
    ]
    allowed = [
        sentence
        for sentence in sentences
        if contains_phrase(sentence, pack.refund_yes) and _conditional(sentence, pack)
    ]
    return bool(blocked and allowed)


def _marker_ids(text: str, pack: RulePack) -> set[str]:
    found: set[str] = set()
    for group in pack.cancel_markers:
        if contains_phrase(text, group.phrases):
            found.add(group.id)
    return found


def _zones(text: str, pack: RulePack, group_name: str) -> set[str]:
    for group in pack.venues:
        if group.name != group_name:
            continue
        found: set[str] = set()
        for zone in group.zones:
            names = (zone.name, *zone.aliases)
            if contains_phrase(text, names):
                found.add(zone.name)
        return found
    return set()


def venue_problem(anchor: str, body: str, pack: RulePack) -> str:
    """Return an explanation when the title zone and the body zone disagree."""
    if not pack.toggles.venue:
        return ""
    for group in pack.venues:
        pinned = _zones(anchor, pack, group.name)
        mentioned = _zones(body, pack, group.name)
        extra = mentioned - pinned
        if len(pinned) == 1 and extra:
            pinned_name = sorted(pinned)[0]
            extra_name = sorted(extra)[0]
            return f"{group.name}: title zone {pinned_name} but body names {extra_name}"
    return ""


def _append_block(assessment: Assessment, field: str, code: str, reason: str) -> None:
    assessment.blocked.append(FieldNote(field, code, reason))
    assessment.info = [note for note in assessment.info if note.field != field]
    assessment.changes.pop(field, None)


def assess(
    item: Mapping[str, Any],
    model_fields: Mapping[str, str],
    pack: RulePack,
) -> Assessment:
    """Compare model output with the source item and decide what may be written."""
    assessment = Assessment()
    known = {spec.name for spec in pack.fields}
    candidates: dict[str, str] = {}

    for key in model_fields:
        spec = pack.field(key)
        if spec is None or key not in known:
            _append_block(
                assessment,
                key,
                "unsupported_field",
                f"{key} is not a writable field in pack {pack.name}",
            )
            continue
        if spec.capability == "register_only":
            _append_block(assessment, key, "register_only", f"{key} is review-only")
            continue
        if spec.capability != "write":
            _append_block(assessment, key, "unsupported_field", f"{key} cannot be written")

    for name in pack.writable():
        if name not in item and name not in model_fields:
            continue
        raw = as_text(item.get(name))
        proposed = model_fields.get(name, raw)
        candidate = normalize(proposed, pack)
        candidates[name] = candidate
        if any(note.field == name for note in assessment.blocked):
            continue
        _gate_field(assessment, pack, name, raw, candidate)

    anchor = "\n".join(
        [
            candidates.get("title", as_text(item.get("title"))),
            as_text(item.get("attraction")),
        ]
    )
    for name in pack.venue_fields:
        if name not in candidates:
            continue
        if any(note.field == name for note in assessment.blocked):
            continue
        problem = venue_problem(anchor, candidates[name], pack)
        if problem:
            _append_block(assessment, name, "venue_mismatch", problem)
    return assessment


def _gate_field(
    assessment: Assessment,
    pack: RulePack,
    name: str,
    raw: str,
    candidate: str,
) -> None:
    baseline = normalize(raw, pack)
    if candidate == "" and baseline != "":
        _append_block(assessment, name, "model_empty", "normalized draft is empty")
        return
    if pack.toggles.evidence:
        extra = number_tokens(candidate) - number_tokens(raw)
        if extra:
            shown = ", ".join(sorted(extra)[:8])
            _append_block(assessment, name, "evidence_number", f"new numbers: {shown}")
            return
        novel = [
            group.id
            for group in pack.benefits
            if contains_phrase(candidate, group.phrases) and not contains_phrase(raw, group.phrases)
        ]
        if novel:
            _append_block(
                assessment,
                name,
                "evidence_benefit",
                "new benefits: " + ", ".join(novel),
            )
            return
        if len(baseline) >= pack.evidence_min_source_chars and len(candidate) < (
            pack.evidence_min_keep * len(baseline)
        ):
            _append_block(
                assessment,
                name,
                "evidence_truncated",
                f"kept {len(candidate)} of {len(baseline)} characters",
            )
            return
    left = matching_phrases(candidate, pack.reseller_claims)
    if left:
        _append_block(assessment, name, "reseller_claim", "still present: " + "; ".join(left))
        return
    if pack.toggles.cancellation and name == pack.cancellation_field:
        if refund_conflict(candidate, pack):
            _append_block(
                assessment,
                name,
                "refund_conflict",
                "unconditional refund and no-refund claims conflict",
            )
            return
        missing = _marker_ids(raw, pack) - _marker_ids(candidate, pack)
        if missing:
            _append_block(
                assessment,
                name,
                "cancel_marker_lost",
                "missing conditions: " + ", ".join(sorted(missing)),
            )
            return
        if refund_grey(candidate, pack):
            assessment.info.append(
                FieldNote(name, "cancel_review", "conditional refund language needs a person")
            )
    if candidate != raw:
        assessment.changes[name] = candidate


class RuleGate:
    """Entry-point gate that runs :func:`assess`."""

    def assess(
        self,
        item: Mapping[str, Any],
        model_fields: Mapping[str, str],
        pack: RulePack,
    ) -> Assessment:
        """Return the pack decision for one item."""
        return assess(item, model_fields, pack)
