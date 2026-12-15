"""Pipeline safety: approval, stale snapshots, idempotency, readback, and faults."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from tests.helpers import make_context, sample_item

from opencurator.adapters.json_catalog import JsonCatalog
from opencurator.errors import ConfigError, public_error
from opencurator.models import Completion, Fault
from opencurator.pipeline import run
from opencurator.review import approve


class Scripted:
    def __init__(self, text: str) -> None:
        self.text = text

    def complete(self, _messages: object, _params: object) -> Completion:
        return Completion(text=self.text, usage={"prompt_tokens": 1, "completion_tokens": 1})


def _prepare(tmp_path: Path, items: list[dict[str, Any]], **kwargs: Any) -> Any:
    ctx, catalog = make_context(tmp_path, items, write_enabled=False, **kwargs)
    run(ctx, ["prerun", "draft", "propose"])
    approve(ctx.files, items[0]["item_id"], _token(ctx, items[0]["item_id"]), by="tester")
    ctx.write_enabled = True
    return ctx, catalog


def _token(ctx: Any, item_id: str) -> str:
    proposal = ctx.files.load_proposal(item_id)
    assert proposal is not None
    return str(proposal["approval_token"])


def test_write_requires_approval_and_then_is_idempotent(tmp_path: Path) -> None:
    item = sample_item()
    ctx, catalog = make_context(tmp_path, [item], write_enabled=True)
    run(ctx, ["prerun", "draft", "propose", "write"])
    assert "not_approved" in {row["reason_code"] for row in ctx.store.registrations(ctx.run_id)}
    assert "Book on our website" in JsonCatalog(catalog).fetch_live("at-1")["summary"]
    approve(ctx.files, "at-1", _token(ctx, "at-1"))
    run(ctx, ["write", "readback"])
    assert "website" not in JsonCatalog(catalog).fetch_live("at-1")["summary"].casefold()
    run(ctx, ["write"])
    statuses = [event["status"] for event in ctx.store.events(ctx.run_id, "at-1")]
    assert "idempotent_skip" in statuses
    assert "ok" in statuses


def test_stale_snapshot_skips_write(tmp_path: Path) -> None:
    ctx, catalog = _prepare(tmp_path, [sample_item("at-9")])
    JsonCatalog(catalog).patch("at-9", {"city": "Cape Linden"})
    ctx.source = JsonCatalog(catalog)
    ctx.target = ctx.source
    run(ctx, ["write"])
    codes = {row["reason_code"] for row in ctx.store.registrations(ctx.run_id)}
    assert "stale_snapshot" in codes
    assert "Book on our website" in JsonCatalog(catalog).fetch_live("at-9")["summary"]


def test_dry_run_does_not_publish(tmp_path: Path) -> None:
    ctx, catalog = _prepare(tmp_path, [sample_item()])
    ctx.write_enabled = False
    run(ctx, ["write"])
    assert "Book on our website" in JsonCatalog(catalog).fetch_live("at-1")["summary"]
    written = ctx.files.load("at-1", "written")
    assert written is not None and written["dry_run"] is True


def test_drop_field_and_draft_changed(tmp_path: Path) -> None:
    ctx, catalog = _prepare(tmp_path, [sample_item()])
    approve(
        ctx.files,
        "at-1",
        _token(ctx, "at-1"),
        drop_fields=["summary"],
        note="drop summary",
    )
    run(ctx, ["write"])
    assert "Book on our website" in JsonCatalog(catalog).fetch_live("at-1")["summary"]
    ctx2, _catalog2 = _prepare(tmp_path / "other", [sample_item("at-3")])
    draft = ctx2.files.load("at-3", "draft")
    assert draft is not None
    draft["changes"]["summary"] = "A different sentence about the path."
    ctx2.files.save("at-3", "draft", draft)
    ctx2.write_enabled = True
    run(ctx2, ["write"])
    assert any(
        row["reason_code"] == "draft_changed" for row in ctx2.store.registrations(ctx2.run_id)
    )


def test_readback_restores_and_conflict_is_kept(tmp_path: Path) -> None:
    ctx, catalog = _prepare(tmp_path, [sample_item()])
    run(ctx, ["write"])
    original = sample_item()["summary"]
    JsonCatalog(catalog).patch("at-1", {"city": "Cape Linden"})
    ctx.source = JsonCatalog(catalog)
    ctx.target = ctx.source
    run(ctx, ["readback"])
    live = JsonCatalog(catalog).fetch_live("at-1")
    assert live["city"] == "Cape Linden"
    assert live["summary"] == original

    ctx2, catalog2 = _prepare(tmp_path / "conflict", [sample_item("at-4")])
    run(ctx2, ["write"])
    JsonCatalog(catalog2).patch("at-4", {"summary": "A third value written by someone else."})
    ctx2.source = JsonCatalog(catalog2)
    ctx2.target = ctx2.source
    run(ctx2, ["restore"])
    assert JsonCatalog(catalog2).fetch_live("at-4")["summary"].startswith("A third")
    assert any(
        row["reason_code"] == "restore_conflict" for row in ctx2.store.registrations(ctx2.run_id)
    )


def test_write_faults_and_invalid_model(tmp_path: Path) -> None:
    ctx, catalog = _prepare(tmp_path, [sample_item()])
    faulty = JsonCatalog(catalog, faults=[Fault("write", "raise_before")])
    ctx.source = faulty
    ctx.target = faulty
    run(ctx, ["write"])
    assert any(row["reason_code"] == "write_failed" for row in ctx.store.registrations(ctx.run_id))

    ctx2, catalog2 = _prepare(tmp_path / "after", [sample_item("at-5")])
    faulty2 = JsonCatalog(catalog2, faults=[Fault("write", "raise_after")])
    ctx2.source = faulty2
    ctx2.target = faulty2
    run(ctx2, ["write"])
    statuses = [event["status"] for event in ctx2.store.events(ctx2.run_id, "at-5")]
    assert "ok" in statuses or "ok_after_probe" in statuses

    ctx3, _catalog3 = make_context(tmp_path / "bad", [sample_item("at-6")])
    ctx3.llm = Scripted("this is not json")
    run(ctx3, ["prerun", "draft"])
    assert any(
        row["reason_code"] == "model_invalid" for row in ctx3.store.registrations(ctx3.run_id)
    )


def test_unknown_stage_and_restore_guard(tmp_path: Path) -> None:
    ctx, _catalog = make_context(tmp_path, [sample_item()])
    with pytest.raises(ConfigError):
        run(ctx, ["nope"])
    with pytest.raises(ConfigError):
        run(ctx, ["restore"])


def test_public_error_redacts_assignments() -> None:
    rendered = public_error(RuntimeError("api_key=sentinel-example-value Bearer abcdefghijklmnop"))
    assert "sentinel-example-value" not in rendered
    assert "abcdefghijklmnop" not in rendered
    assert "redacted" in rendered


def test_review_rejects_bad_fingerprint(tmp_path: Path) -> None:
    ctx, _catalog = make_context(tmp_path, [sample_item()])
    run(ctx, ["prerun", "draft", "propose"])
    from opencurator.errors import ReviewError

    with pytest.raises(ReviewError):
        approve(ctx.files, "at-1", "not-the-fingerprint")
    with pytest.raises(ReviewError):
        approve(ctx.files, "missing", "abcdef1234567890")
