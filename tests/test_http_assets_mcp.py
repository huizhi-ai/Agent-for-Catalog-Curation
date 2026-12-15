"""HTTP catalog, asset providers, and the stdio MCP server."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from tests.helpers import sample_item, write_catalog

from opencurator.adapters.http_catalog import HttpCatalog
from opencurator.assets.mock import MockAssetProvider
from opencurator.assets.stock import StockPhotoProvider
from opencurator.cli import main
from opencurator.errors import AdapterError, ConfigError, ProviderError
from opencurator.mcp.server import handle, serve
from opencurator.models import AssetConfig


class _State:
    def __init__(self) -> None:
        self.reads = 0
        self.writes = 0
        self.fail_reads = 0
        self.fail_writes = 0
        self.auth = ""
        self.items = {
            "at-1": {"item_id": "at-1", "remote_title": "Gate"},
            "at-2": {"item_id": "at-2", "remote_title": "Pier"},
        }


def _server(state: _State) -> tuple[ThreadingHTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            state.reads += 1
            if state.fail_reads:
                state.fail_reads -= 1
                self.send_response(503)
                self.end_headers()
                return
            parsed = urlparse(self.path)
            if parsed.path == "/items":
                page = int(parse_qs(parsed.query).get("page", ["1"])[0])
                rows = list(state.items.values())
                chunk = rows[:1] if page == 1 else rows[1:]
                body = {"items": chunk, "next": 2 if page == 1 else None}
            else:
                item_id = parsed.path.rsplit("/", 1)[-1]
                body = state.items[item_id]
            if self.headers.get("X-Test-Auth"):
                state.auth = self.headers.get("X-Test-Auth", "")
            self._send(200, body)

        def do_PUT(self) -> None:  # noqa: N802
            state.writes += 1
            if state.fail_writes:
                state.fail_writes -= 1
                self.send_response(500)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length") or "0")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            item_id = urlparse(self.path).path.rsplit("/", 1)[-1]
            state.items[item_id].update(payload)
            self._send(200, {"ok": True})

        def _send(self, status: int, body: dict[str, Any]) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, _format: str, *_args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    return server, f"http://127.0.0.1:{port}"


def test_http_catalog_pages_maps_and_does_not_retry_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    state = _State()
    server, base = _server(state)
    monkeypatch.setenv("OPENCURATOR_HTTP_TOKEN", "local-demo")
    try:
        catalog = HttpCatalog(
            base,
            auth_header_env="OPENCURATOR_HTTP_TOKEN",
            auth_header_name="X-Test-Auth",
            field_map={"remote_title": "title"},
            read_retries=2,
            backoff_sec=0,
        )
        catalog._sleep = lambda _seconds: None
        state.fail_reads = 1
        assert catalog.list_ids(None) == ["at-1", "at-2"]
        assert state.reads >= 3
        assert state.auth == "local-demo"
        assert catalog.fetch_live("at-1")["title"] == "Gate"
        state.fail_writes = 1
        with pytest.raises(AdapterError, match="not retried"):
            catalog.write("at-1", {"title": "Changed"}, "idem")
        assert state.writes == 1
        assert state.items["at-1"]["remote_title"] == "Gate"
        catalog.write("at-1", {"title": "Changed"}, "idem")
        assert catalog.readback("at-1", ["title"])["title"] == "Changed"
        catalog.restore("at-1", {"title": "Gate"})
        assert catalog.fetch_snapshot("at-1")["title"] == "Gate"
    finally:
        server.shutdown()


def test_http_catalog_rejects_a_missing_host() -> None:
    with pytest.raises(ConfigError, match="no default host"):
        HttpCatalog("")
    with pytest.raises(ConfigError):
        HttpCatalog("http://user:placeholder@example.com")


def test_mock_and_stock_assets(monkeypatch: pytest.MonkeyPatch) -> None:
    mock = MockAssetProvider(AssetConfig(fixtures={}))
    asset = mock.search("lighthouse", limit=1)[0]
    assert asset.license_name == "CC0-1.0"
    assert asset.attribution
    with pytest.raises(ConfigError, match="no default host"):
        StockPhotoProvider(AssetConfig())

    def succeed(*_args: object, **_kwargs: object) -> Any:
        body = json.dumps(
            {
                "photos": [
                    {
                        "id": "photo-1",
                        "url": "https://example.com/photo-1.jpg",
                        "license": "CC-BY-4.0",
                        "attribution": "Photo by Sample",
                        "creator": "Sample",
                    }
                ]
            }
        ).encode()

        class Response:
            def read(self) -> bytes:
                return body

            def __enter__(self) -> Response:
                return self

            def __exit__(self, *_exc: object) -> bool:
                return False

        return Response()

    monkeypatch.setenv("OPENCURATOR_STOCK_TOKEN", "local-demo")
    monkeypatch.setattr(
        "urllib.request.build_opener", lambda: type("Opener", (), {"open": staticmethod(succeed)})()
    )
    provider = StockPhotoProvider(
        AssetConfig(base_url="https://example.com/search", api_key_env="OPENCURATOR_STOCK_TOKEN")
    )
    found = provider.search("pier", limit=1)
    assert found[0].license_name == "CC-BY-4.0"
    assert found[0].creator == "Sample"
    monkeypatch.delenv("OPENCURATOR_STOCK_TOKEN")
    with pytest.raises(ConfigError):
        provider.search("pier")


def test_stock_bad_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    def bad(*_args: object, **_kwargs: object) -> Any:
        class Response:
            def read(self) -> bytes:
                return b'{"nope": 1}'

            def __enter__(self) -> Response:
                return self

            def __exit__(self, *_exc: object) -> bool:
                return False

        return Response()

    monkeypatch.setenv("OPENCURATOR_STOCK_TOKEN", "local-demo")
    monkeypatch.setattr(
        "urllib.request.build_opener", lambda: type("Opener", (), {"open": staticmethod(bad)})()
    )
    provider = StockPhotoProvider(
        AssetConfig(base_url="https://example.com/search", api_key_env="OPENCURATOR_STOCK_TOKEN")
    )
    with pytest.raises(ProviderError, match="photos"):
        provider.search("pier")


def test_mcp_review_flow_and_write_gate(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog.json"
    write_catalog(catalog, [sample_item("at-1")])
    config = tmp_path / "config.yaml"
    work = tmp_path / "work"
    config.write_text(
        "\n".join(
            [
                f"workspace: {work}",
                "assets:",
                "  provider: mock",
                "  query_field: title",
                "adapters:",
                "  target_name: mcp",
                "  source:",
                "    name: json",
                f"    options: {{path: {json.dumps(str(catalog))}}}",
                "  target:",
                "    name: json",
                f"    options: {{path: {json.dumps(str(catalog))}}}",
            ]
        ),
        encoding="utf-8",
    )
    planned = handle(
        {
            "id": 1,
            "method": "tools/call",
            "params": {"name": "opencurator_plan", "arguments": {"ids": ["at-1", "at-2"]}},
        }
    )
    assert planned is not None and "batches" in planned["result"]["content"][0]["text"]
    drafted = handle(
        {
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "opencurator_draft",
                "arguments": {"run_id": "mcp1", "ids": ["at-1"], "config": str(config)},
            },
        }
    )
    assert drafted is not None
    body = json.loads(drafted["result"]["content"][0]["text"])
    token = body["proposals"][0]["approval_token"]
    shown = handle(
        {
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "opencurator_show_proposal",
                "arguments": {"run_id": "mcp1", "item_id": "at-1", "config": str(config)},
            },
        }
    )
    assert shown is not None and "approval_token" in shown["result"]["content"][0]["text"]
    refused = handle(
        {
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "opencurator_write",
                "arguments": {"run_id": "mcp1", "ids": ["at-1"], "config": str(config)},
            },
        }
    )
    assert refused is not None and "write=true" in refused["error"]["message"]
    approved = handle(
        {
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "opencurator_approve",
                "arguments": {
                    "run_id": "mcp1",
                    "item_id": "at-1",
                    "token": token,
                    "config": str(config),
                },
            },
        }
    )
    assert approved is not None
    published = handle(
        {
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "opencurator_write",
                "arguments": {
                    "run_id": "mcp1",
                    "ids": ["at-1"],
                    "write": True,
                    "config": str(config),
                },
            },
        }
    )
    assert published is not None and "error" not in published
    assets = json.loads(
        (work / "runs" / "mcp1" / "at-1" / "assets.json").read_text(encoding="utf-8")
    )
    assert assets["assets"][0]["license_name"] == "CC0-1.0"
    init = handle({"id": 7, "method": "initialize"})
    assert init is not None and init["result"]["serverInfo"]["name"] == "opencurator"
    assert "resources" in init["result"]["capabilities"]
    assert "prompts" in init["result"]["capabilities"]
    listed = handle({"id": 8, "method": "tools/list"})
    assert listed is not None and len(listed["result"]["tools"]) == 7
    status = handle(
        {
            "id": 9,
            "method": "tools/call",
            "params": {
                "name": "opencurator_status",
                "arguments": {"run_id": "mcp1", "config": str(config)},
            },
        }
    )
    assert status is not None and "proposals" in status["result"]["content"][0]["text"]
    refused_restore = handle(
        {
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "opencurator_restore",
                "arguments": {"run_id": "mcp1", "ids": ["at-1"], "config": str(config)},
            },
        }
    )
    assert refused_restore is not None and "write=true" in refused_restore["error"]["message"]
    restored = handle(
        {
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "opencurator_restore",
                "arguments": {
                    "run_id": "mcp1",
                    "ids": ["at-1"],
                    "write": True,
                    "config": str(config),
                },
            },
        }
    )
    assert restored is not None and "error" not in restored
    res_list = handle({"id": 12, "method": "resources/list"})
    assert res_list is not None and len(res_list["result"]["resources"]) == 2
    res_pack = handle(
        {"id": 13, "method": "resources/read", "params": {"uri": "opencurator://pack"}}
    )
    assert res_pack is not None and "travel_ticket" in res_pack["result"]["contents"][0]["text"]
    res_cfg = handle(
        {"id": 14, "method": "resources/read", "params": {"uri": "opencurator://config"}}
    )
    assert res_cfg is not None and "workspace" in res_cfg["result"]["contents"][0]["text"]
    prompts = handle({"id": 15, "method": "prompts/list"})
    assert prompts is not None and len(prompts["result"]["prompts"]) == 3
    for prompt_name in ("curate-catalog", "triage-blocked", "review-diff"):
        prompt_get = handle(
            {
                "id": 16,
                "method": "prompts/get",
                "params": {"name": prompt_name, "arguments": {"run_id": "mcp1"}},
            }
        )
        assert prompt_get is not None and "messages" in prompt_get["result"]
    bad_prompt = handle({"id": 17, "method": "prompts/get", "params": {"name": "unknown-prompt"}})
    assert bad_prompt is not None and "Unknown prompt" in bad_prompt["error"]["message"]
    bad_res = handle(
        {"id": 18, "method": "resources/read", "params": {"uri": "opencurator://nope"}}
    )
    assert bad_res is not None and "Unknown resource" in bad_res["error"]["message"]
    assert handle({"method": "notifications/initialized"}) is None

    from io import StringIO

    msg = json.dumps({"jsonrpc": "2.0", "id": 19, "method": "ping"})
    framed_in = StringIO(f"Content-Length: {len(msg.encode('utf-8'))}\r\n\r\n{msg}")
    framed_out = StringIO()
    serve(framed_in, framed_out)
    assert "Content-Length:" in framed_out.getvalue()
    assert '"result": {}' in framed_out.getvalue()

    bad_len_in = StringIO("Content-Length: nope\r\n\r\n{}")
    bad_len_out = StringIO()
    serve(bad_len_in, bad_len_out)
    assert "Invalid Content-Length" in bad_len_out.getvalue()


def test_mcp_stdio_and_plan_execute(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from io import StringIO

    incoming = StringIO('{"id": 1, "method": "ping"}\nnot-json\n')
    outgoing = StringIO()
    serve(incoming, outgoing)
    text = outgoing.getvalue()
    assert '"result": {}' in text
    assert "Invalid JSON" in text
    catalog = tmp_path / "catalog.json"
    write_catalog(catalog, [sample_item("at-1"), sample_item("at-2")])
    assert (
        main(
            [
                "plan",
                "--ids",
                "at-1,at-2",
                "--execute",
                "--stages",
                "prerun",
                "--run-id",
                "pool1",
                "--concurrency",
                "2",
                "--rate",
                "50",
                "--checkpoint",
                str(tmp_path / "checkpoint.json"),
                "--config",
                str(_config(tmp_path, catalog)),
            ]
        )
        == 0
    )
    second = main(
        [
            "plan",
            "--ids",
            "at-1,at-2",
            "--execute",
            "--stages",
            "prerun",
            "--run-id",
            "pool1",
            "--checkpoint",
            str(tmp_path / "checkpoint.json"),
            "--config",
            str(_config(tmp_path, catalog)),
        ]
    )
    assert second == 0
    completed = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))["completed"]
    assert completed == ["at-1", "at-2"]
    assert '"completed": []' in capsys.readouterr().out


def test_version_and_log_level() -> None:
    from opencurator.logging import configure_logging

    assert main(["version"]) == 0
    assert main(["--log-level", "INFO", "version"]) == 0
    with pytest.raises(SystemExit):
        main(["--log-level", "NOPE", "version"])
    with pytest.raises(ValueError):
        configure_logging("NOPE")


def _config(tmp_path: Path, catalog: Path) -> Path:
    path = tmp_path / "pool.yaml"
    path.write_text(
        "\n".join(
            [
                f"workspace: {tmp_path / 'pool-work'}",
                "adapters:",
                "  target_name: pool",
                "  source:",
                "    name: json",
                f"    options: {{path: {json.dumps(str(catalog))}}}",
                "  target:",
                "    name: json",
                f"    options: {{path: {json.dumps(str(catalog))}}}",
            ]
        ),
        encoding="utf-8",
    )
    return path
