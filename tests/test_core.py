"""Fingerprints, drift checks, and text evidence."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from opencurator.errors import ConfigError
from opencurator.hashing import approval_token, digest, idem_key
from opencurator.ids import validate_id
from opencurator.messages import MESSAGES, SUGGESTIONS, text
from opencurator.packs import load_pack
from opencurator.rules.engine import assess, refund_conflict, refund_grey
from opencurator.safety import classify_write, drift_keys
from opencurator.textutil import normalize, number_tokens


def test_digest_and_approval_ignore_order() -> None:
    assert digest({"b": 1, "a": 2}) == digest({"a": 2, "b": 1})
    left = approval_token({"summary": "A", "title": "B"})
    right = approval_token([("title", "B"), ("summary", "A")])
    assert left == right
    assert left != approval_token({"summary": "C", "title": "B"})


def test_idem_key_changes_with_value() -> None:
    assert idem_key("demo", "at-1", "summary", "Same") == idem_key(
        "demo", "at-1", "summary", "Same"
    )
    assert idem_key("demo", "at-1", "summary", "Same") != idem_key(
        "demo", "at-1", "summary", "Other"
    )


def test_ids_reject_paths() -> None:
    validate_id("at-1001", "item id")
    with pytest.raises(ConfigError):
        validate_id("../secret", "item id")


def test_messages_cover_suggestions() -> None:
    assert set(SUGGESTIONS) == set(MESSAGES)
    assert "snapshot" in text("stale_snapshot", "en").lower() or "Target" in text(
        "stale_snapshot", "en"
    )
    assert text("stale_snapshot", "zh") != text("stale_snapshot", "en")
    assert text("not-a-code") == "not-a-code"


def test_clock_equivalence_and_measures() -> None:
    assert (
        number_tokens("Gates close at 18:00.") - number_tokens("Gates close at 6:00 PM.") == set()
    )
    assert "18" in number_tokens("下午6点关门")
    assert "2" in number_tokens("两人入场")
    assert number_tokens("1,500 guests") == {"1500"}
    assert "10" in number_tokens("Open at 10:00.")
    assert "10" not in number_tokens("Open at 09:00.")


def test_normalize_strips_markup_and_reseller_phrase() -> None:
    pack = load_pack("travel_ticket")
    raw = "Visit.  Book on our website for the best price.  <b>Open 09:00</b>"
    cleaned = normalize(raw, pack)
    assert "website" not in cleaned.casefold()
    assert "<b>" not in cleaned
    assert normalize(cleaned, pack) == cleaned


def test_refund_and_venue_and_benefit_gates() -> None:
    pack = load_pack("travel_ticket")
    hard = "This ticket is non-refundable. A full refund is available at any time."
    grey = (
        "Non-refundable within 24 hours of the visit. "
        "Full refund if the attraction closes for severe weather."
    )
    assert refund_conflict(hard, pack)
    assert not refund_conflict(grey, pack)
    assert refund_grey(grey, pack)
    item = {
        "item_id": "at-1",
        "title": "North Jetty Sunset Cruise",
        "attraction": "North Jetty",
        "summary": "Sail the South Lagoon at sunset.",
        "cancellation_policy": hard,
    }
    result = assess(
        item,
        {
            "summary": "Sail the South Lagoon at sunset.",
            "highlights": "Private transfer is included.",
            "cancellation_policy": hard,
            "price": "10",
            "internal_note": "desk",
        },
        pack,
    )
    codes = {note.code for note in result.blocked}
    assert "evidence_benefit" in codes
    assert "refund_conflict" in codes
    assert "venue_mismatch" in codes
    assert "unsupported_field" in codes
    assert "register_only" in codes
    assert "summary" not in result.changes
    assert "cancellation_policy" not in result.changes


def test_truncation_marker_loss_and_toggles() -> None:
    pack = load_pack("travel_ticket")
    long_text = "Arrive at 09:00 and keep this sentence about the east gate and the west stairs."
    short = assess({"summary": long_text}, {"summary": "Hi"}, pack)
    assert any(note.code == "evidence_truncated" for note in short.blocked)
    lost = assess(
        {"cancellation_policy": "Full refund if the attraction closes for severe weather."},
        {"cancellation_policy": "Full refund if the attraction closes."},
        pack,
    )
    assert any(note.code == "cancel_marker_lost" for note in lost.blocked)
    pack.toggles.evidence = False
    pack.toggles.cancellation = False
    pack.toggles.venue = False
    pack.toggles.reseller_strip = False
    opened = assess(
        {
            "title": "North Jetty",
            "attraction": "North Jetty",
            "summary": "Sail the bay.",
            "highlights": "Book on our website.",
        },
        {"summary": "Sail somewhere at 99:00.", "highlights": "Book on our website."},
        pack,
    )
    assert "summary" in opened.changes
    assert any(note.code == "reseller_claim" for note in opened.blocked)


def test_empty_model_field() -> None:
    pack = load_pack("travel_ticket")
    result = assess(
        {"summary": "A long enough visit description for the empty check."},
        {"summary": "   "},
        pack,
    )
    assert any(note.code == "model_empty" for note in result.blocked)


@given(
    st.dictionaries(
        st.sampled_from(["city", "summary", "title", "desk"]),
        st.text(alphabet="abc ", max_size=12),
        min_size=1,
        max_size=4,
    ),
    st.sets(st.sampled_from(["city", "summary", "title", "desk"])),
)
def test_drift_ignores_targets_only(base: dict[str, str], targets: set[str]) -> None:
    assert drift_keys(base, dict(base), targets) == []
    edited = dict(base)
    for key in targets:
        if key in edited:
            edited[key] = edited[key] + "x"
    assert drift_keys(base, edited, targets) == []
    outside = [key for key in base if key not in targets]
    if not outside:
        return
    changed = dict(base)
    changed[outside[0]] = changed[outside[0]] + "z"
    assert outside[0] in drift_keys(base, changed, targets)


@given(st.text(max_size=30), st.text(max_size=30))
def test_idem_key_property(field: str, value: str) -> None:
    assert idem_key("t", "item", field, value) == idem_key("t", "item", field, value)


def test_classify_write_outcomes() -> None:
    assert classify_write({"summary": "new"}, {"summary": "new"}, {"summary": "old"}) == "applied"
    assert (
        classify_write({"summary": "old"}, {"summary": "new"}, {"summary": "old"}) == "not_applied"
    )
    assert (
        classify_write({"summary": "other"}, {"summary": "new"}, {"summary": "old"}) == "conflict"
    )
    assert classify_write({}, {}, {}) == "not_applied"
