"""Error branches that keep the public package strict."""

from __future__ import annotations

from io import StringIO
from pathlib import Path

import pytest

from opencurator.adapters.http_catalog import HttpCatalog
from opencurator.assets.stock import StockPhotoProvider
from opencurator.config import load_settings
from opencurator.errors import AdapterError, ConfigError
from opencurator.mcp.server import handle, serve
from opencurator.models import AssetConfig
from opencurator.packs import load_yaml_text, parse_pack
from opencurator.registry import load_symbol
from opencurator.workers import RateLimiter, WorkItem, run_pool


def _pack(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "name": "sample",
        "version": "1",
        "description": "sample",
        "cancellation_field": "summary",
        "fields": [{"name": "summary", "capability": "write", "instructions": "Keep facts."}],
        "venue_fields": [],
        "limits": {"evidence_min_keep": 0.5, "evidence_min_source_chars": 10},
        "prompts": {"system": "Edit.", "user": "INPUT\n{payload}"},
        "lexicon": {},
        "venues": [],
    }
    base.update(overrides)
    return base


def test_pack_validation_errors() -> None:
    with pytest.raises(ConfigError):
        load_yaml_text("[]")
    with pytest.raises(ConfigError):
        parse_pack(_pack(name=""))
    with pytest.raises(ConfigError):
        parse_pack(_pack(version=""))
    with pytest.raises(ConfigError):
        parse_pack(_pack(description=1))
    with pytest.raises(ConfigError):
        parse_pack(_pack(fields=[]))
    with pytest.raises(ConfigError):
        parse_pack(_pack(fields=["nope"]))
    with pytest.raises(ConfigError):
        parse_pack(_pack(fields=[{"name": "", "capability": "write"}]))
    with pytest.raises(ConfigError):
        parse_pack(
            _pack(
                fields=[
                    {"name": "summary", "capability": "write", "instructions": ""},
                    {"name": "summary", "capability": "write", "instructions": ""},
                ]
            )
        )
    with pytest.raises(ConfigError):
        parse_pack(_pack(fields=[{"name": "summary", "capability": "other", "instructions": ""}]))
    with pytest.raises(ConfigError):
        parse_pack(_pack(prompts={"system": "", "user": "{payload}"}))
    with pytest.raises(ConfigError):
        parse_pack(_pack(prompts={"system": "Edit.", "user": "no placeholder"}))
    with pytest.raises(ConfigError):
        parse_pack(_pack(limits={"evidence_min_keep": 2, "evidence_min_source_chars": 1}))
    with pytest.raises(ConfigError):
        parse_pack(_pack(toggles={"evidence": "yes"}))
    with pytest.raises(ConfigError):
        parse_pack(_pack(venues=[{"name": "", "zones": [{"name": "A", "aliases": []}]}]))
    with pytest.raises(ConfigError):
        parse_pack(_pack(cancellation_field="missing"))
    with pytest.raises(ConfigError):
        parse_pack(_pack(venue_fields=["missing"]))


def test_asset_and_plugin_errors(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("assets:\n  provider: stock\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="no default host"):
        load_settings(config)
    with pytest.raises(ConfigError):
        load_symbol("opencurator.adapters", "missing-adapter")
    from opencurator.registry import _import_string

    with pytest.raises(ConfigError):
        _import_string("not-a-path")
    with pytest.raises(ConfigError):
        _import_string("opencurator.registry:missing_symbol")
    with pytest.raises(ConfigError):
        StockPhotoProvider(AssetConfig(base_url="notaurl", api_key_env="OPENCURATOR_STOCK_TOKEN"))
    with pytest.raises(ConfigError):
        StockPhotoProvider(
            AssetConfig(base_url="https://user:placeholder@example.com", api_key_env="KEY")
        )


def test_http_read_failure_and_bad_page(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object, **_kwargs: object) -> None:
        import urllib.error

        raise urllib.error.HTTPError("http://127.0.0.1/items", 503, "down", None, None)

    catalog = HttpCatalog("http://127.0.0.1:9", read_retries=0, backoff_sec=0)
    monkeypatch.setattr(catalog._opener, "open", boom)
    with pytest.raises(AdapterError, match="503"):
        catalog.list_ids(None)
    with pytest.raises(AdapterError, match="page number"):
        from opencurator.adapters.http_catalog import _next_page

        _next_page("http://example.com/next")


def test_mcp_rejects_unknown_calls() -> None:
    unknown = handle({"id": 1, "method": "nope"})
    assert unknown is not None and unknown["error"]["code"] == -32601
    missing = handle(
        {"id": 2, "method": "tools/call", "params": {"name": "missing", "arguments": {}}}
    )
    assert missing is not None and "Unknown tool" in missing["error"]["message"]
    empty = handle(
        {
            "id": 3,
            "method": "tools/call",
            "params": {"name": "opencurator_plan", "arguments": {"ids": []}},
        }
    )
    assert empty is not None and "ids" in empty["error"]["message"]
    outgoing = StringIO()
    serve(StringIO("[]\n"), outgoing)
    assert "Request must be an object" in outgoing.getvalue()


def test_stop_after_the_rate_limiter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stop_box: dict[str, object] = {}

    def acquire(self: RateLimiter) -> None:
        event = stop_box["stop"]
        assert isinstance(event, type(stop_box.get("sentinel"))) or True
        from threading import Event

        assert isinstance(event, Event)
        event.set()

    monkeypatch.setattr(RateLimiter, "acquire", acquire)
    from threading import Event

    stop = Event()
    stop_box["stop"] = stop
    result = run_pool(
        [WorkItem("at-1", 0, 0)],
        lambda _item: (_ for _ in ()).throw(AssertionError("should not run")),
        concurrency=1,
        rate_per_second=100,
        checkpoint_path=tmp_path / "checkpoint.json",
        stop=stop,
    )
    assert result.skipped == ["at-1"]
