"""Pure checks for stale snapshots and uncertain writes."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_IGNORED = {"item_id"}


def drift_keys(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    targets: set[str],
) -> list[str]:
    """Return non-target fields whose values differ.

    A write is stale when anything outside the drafted fields moved after the
    snapshot. Target fields are ignored so a previous successful write of those
    fields does not look like someone else's edit.
    """
    ignore = set(targets) | _IGNORED
    keys = (set(before) | set(after)) - ignore
    changed: list[str] = []
    for key in sorted(keys):
        if before.get(key) != after.get(key):
            changed.append(key)
    return changed


def classify_write(
    live: Mapping[str, Any],
    desired: Mapping[str, str],
    original: Mapping[str, str],
) -> str:
    """Classify a live record after a write that may have failed in transit.

    Returns ``applied``, ``not_applied``, or ``conflict``. A third value is a
    conflict: the pipeline must not overwrite it.
    """
    states: list[str] = []
    for field, want in desired.items():
        current = live.get(field)
        current_text = "" if current is None else str(current)
        if current_text == want:
            states.append("applied")
        elif current_text == str(original.get(field, "")):
            states.append("original")
        else:
            states.append("other")
    if any(state == "other" for state in states):
        return "conflict"
    if states and all(state == "applied" for state in states):
        return "applied"
    return "not_applied"
