"""Configuration, the review store, and adapters."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.helpers import sample_item, write_catalog

from opencurator.adapters.csv_catalog import CsvCatalog
from opencurator.adapters.json_catalog import JsonCatalog
from opencurator.config import load_settings, parse_set
from opencurator.errors import AdapterError, ConfigError
from opencurator.models import Fault
from opencurator.store import ReviewStore


def test_check_defaults_and_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(Path.cwd())
    settings = load_settings(
        None, ["limits.max_items_per_run=3", "pack.limits.evidence_min_keep=0.6"]
    )
    assert settings.max_items == 3
    assert settings.pack.version.endswith("+local")
    assert settings.pack.evidence_min_keep == 0.6
    assert parse_set("review.required=false")[1] is False


def test_config_rejects_bad_input(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        parse_set("nope")
    with pytest.raises(ConfigError):
        load_settings(None, ["unknown.flag=1"])
    missing = tmp_path / "missing.yaml"
    with pytest.raises(ConfigError):
        load_settings(missing)
    bad = tmp_path / "bad.yaml"
    bad.write_text("pack: [1, 2]\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(bad)
    with pytest.raises(ConfigError):
        load_settings(None, ["pack.fields=nope"])


def test_env_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    target = tmp_path / "from-env"
    monkeypatch.setenv("OPENCURATOR_WORKSPACE", str(target))
    monkeypatch.setenv("OPENCURATOR_PACK", "travel_ticket")
    settings = load_settings(None, [])
    assert settings.workspace == target


def test_store_roundtrip_and_export(tmp_path: Path) -> None:
    store = ReviewStore(tmp_path / "state.sqlite")
    store.event("run1", "at-1", "draft", "ok", {"changes": 1})
    store.register("run1", "at-1", "summary", "evidence_benefit", "new benefits: transfer", "draft")
    store.register("run1", "at-1", "summary", "evidence_benefit", "new benefits: transfer", "draft")
    store.mark_applied("k1", "test", "at-1", "summary", "abc", "run1")
    assert store.applied("missing") is None
    assert store.applied("k1")["run_id"] == "run1"
    assert len(store.events("run1")) == 1
    assert len(store.registrations("run1", status="open")) == 1
    path = tmp_path / "register.csv"
    assert store.export_csv("run1", path) == 1
    assert "evidence_benefit" in path.read_text(encoding="utf-8")
    assert len(store.registrations()) == 1


def test_json_and_csv_catalogs(tmp_path: Path) -> None:
    path = tmp_path / "catalog.json"
    write_catalog(path, [sample_item("at-1"), sample_item("at-2", city="Cape Linden")])
    catalog = JsonCatalog(path)
    assert catalog.list_ids("city:Cape Linden") == ["at-2"]
    assert catalog.list_ids("id:at-1,at-2") == ["at-1", "at-2"]
    with pytest.raises(AdapterError):
        catalog.list_ids("nope")
    catalog.patch("at-1", {"city": "Cape Linden"})
    assert catalog.fetch_live("at-1")["city"] == "Cape Linden"
    catalog.write("at-1", {"summary": "Clean path."}, "idem")
    assert catalog.readback("at-1", ["summary"])["summary"] == "Clean path."
    catalog.restore("at-1", {"summary": "old"})
    assert catalog.fetch_snapshot("at-1")["summary"] == "old"
    with pytest.raises(AdapterError):
        catalog.fetch_live("missing-1")
    with pytest.raises(AdapterError):
        catalog.patch("at-1", {"item_id": "other"})

    broken = tmp_path / "broken.json"
    broken.write_text("[", encoding="utf-8")
    with pytest.raises(AdapterError):
        JsonCatalog(broken)
    dup = tmp_path / "dup.json"
    dup.write_text(
        '{"items": [{"item_id": "at-1"}, {"item_id": "at-1"}]}',
        encoding="utf-8",
    )
    with pytest.raises(AdapterError):
        JsonCatalog(dup)

    csv_path = tmp_path / "catalog.csv"
    csv_path.write_text("item_id,city,summary\nat-9,Port Meridian,Hello\n", encoding="utf-8")
    csv_store = CsvCatalog(csv_path)
    csv_store.write("at-9", {"summary": "Hello again"}, "k")
    reloaded = CsvCatalog(csv_path)
    assert reloaded.fetch_live("at-9")["summary"] == "Hello again"
    with pytest.raises(AdapterError):
        CsvCatalog(tmp_path / "missing.csv")
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("city\nPort\n", encoding="utf-8")
    with pytest.raises(AdapterError):
        CsvCatalog(bad_csv)


def test_write_faults(tmp_path: Path) -> None:
    path = tmp_path / "catalog.json"
    write_catalog(path, [sample_item()])
    before = JsonCatalog(path, faults=[Fault("write", "raise_before")])
    with pytest.raises(TimeoutError):
        before.write("at-1", {"summary": "Changed"}, "k")
    assert "Changed" not in path.read_text(encoding="utf-8")
    after = JsonCatalog(path, faults=[Fault("write", "raise_after")])
    with pytest.raises(TimeoutError):
        after.write("at-1", {"summary": "Changed"}, "k")
    assert JsonCatalog(path).fetch_live("at-1")["summary"] == "Changed"
