"""Tests for Review Studio UI security/API, CLI extras, and concurrent MappingCatalog."""

from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from tests.helpers import make_context, sample_item

from opencurator.adapters.memory import MappingCatalog
from opencurator.cli import main
from opencurator.errors import ConfigError
from opencurator.pipeline import run
from opencurator.ui import (
    create_review_server,
    is_loopback_hostname,
    is_loopback_origin,
    list_runs_payload,
)


def _request(
    port: int,
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, str, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    raw = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = dict(headers or {})
    if raw is not None:
        req_headers.setdefault("Content-Type", "application/json")
        req_headers.setdefault("Content-Length", str(len(raw)))
    conn.request(method, path, body=raw, headers=req_headers)
    resp = conn.getresponse()
    data = resp.read()
    ctype = str(resp.getheader("Content-Type") or "")
    status = int(resp.status)
    conn.close()
    return status, ctype, data


def test_mapping_catalog_concurrent_reads_and_patches() -> None:
    items = {f"at-{idx}": sample_item(f"at-{idx}") for idx in range(25)}
    catalog = MappingCatalog(items)
    errors: list[BaseException] = []

    def reader() -> None:
        try:
            for idx in range(40):
                ids = catalog.list_ids(None)
                assert ids
                snap = catalog.fetch_snapshot(f"at-{idx % 25}")
                live = catalog.fetch_live(f"at-{idx % 25}")
                assert snap["item_id"] == live["item_id"]
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    def writer() -> None:
        try:
            for idx in range(40):
                catalog.patch(f"at-{idx % 25}", {"city": f"City-{idx}"})
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=reader) for _ in range(3)] + [
        threading.Thread(target=writer) for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []


def test_cli_init_diff_and_mcp_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "starter"
    assert main(["init", "--dir", str(project)]) == 0
    out_init = json.loads(capsys.readouterr().out)
    assert Path(out_init["config"]).is_file()
    assert Path(out_init["catalog"]).is_file()
    assert main(["init", "--dir", str(project)]) == 2
    assert main(["init", "--dir", str(project), "--force"]) == 0
    capsys.readouterr()

    monkeypatch.chdir(project)
    cfg = project / "opencurator.yaml"
    assert (
        main(
            [
                "run",
                "--config",
                str(cfg),
                "--run-id",
                "r1",
                "--stages",
                "prerun,draft,propose,register",
            ]
        )
        == 0
    )
    capsys.readouterr()

    assert main(["diff", "--config", str(cfg), "--run-id", "r1", "--format", "text"]) == 0
    diff_text = capsys.readouterr().out
    assert "OpenCurator diff (run: r1)" in diff_text

    assert main(["diff", "--config", str(cfg), "--run-id", "r1", "--format", "md"]) == 0
    assert "# OpenCurator Diff" in capsys.readouterr().out

    assert (
        main(
            [
                "diff",
                "--config",
                str(cfg),
                "--run-id",
                "r1",
                "--item",
                "at-1001",
                "--format",
                "json",
            ]
        )
        == 0
    )
    diff_json = json.loads(capsys.readouterr().out)
    assert diff_json["run_id"] == "r1"
    assert len(diff_json["proposals"]) <= 1

    assert main(["diff", "--config", str(cfg), "--run-id", "empty-run", "--format", "md"]) == 0
    assert "No proposals" in capsys.readouterr().out
    assert main(["diff", "--config", str(cfg), "--run-id", "empty-run", "--format", "text"]) == 0
    assert "No proposals" in capsys.readouterr().out

    assert main(["mcp-config", "--json"]) == 0
    mcp_cfg = json.loads(capsys.readouterr().out)
    assert "opencurator" in mcp_cfg["mcpServers"]
    assert main(["mcp-config"]) == 0
    assert "Claude Code" in capsys.readouterr().out


def test_loopback_helpers_and_review_ui_server(tmp_path: Path) -> None:
    assert is_loopback_hostname("127.0.0.1:8766")
    assert is_loopback_hostname("localhost:8766")
    assert is_loopback_hostname("[::1]:8766")
    assert not is_loopback_hostname("evil.example:8766")
    assert not is_loopback_hostname("[::1")
    assert is_loopback_origin(None)
    assert is_loopback_origin("http://127.0.0.1:8766")
    assert not is_loopback_origin("https://evil.example")

    with pytest.raises(ConfigError, match="loopback"):
        create_review_server(tmp_path, host="192.0.2.1", port=0)

    ctx, _catalog = make_context(
        tmp_path,
        [sample_item("at-1"), sample_item("at-2")],
        run_id="ui1",
    )
    run(ctx, ["prerun", "draft", "propose", "register"])
    runs = list_runs_payload(ctx.settings.workspace)
    assert len(runs) == 1 and runs[0]["run_id"] == "ui1"

    server = create_review_server(ctx.settings.workspace, port=0, default_run_id="ui1")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = int(server.server_address[1])
    try:
        status, ctype, body = _request(port, "GET", "/")
        assert status == 200 and "text/html" in ctype and b"Review Studio" in body

        status_css, ctype_css, _ = _request(port, "GET", "/static/styles.css")
        assert status_css == 200 and "text/css" in ctype_css

        status_js, ctype_js, _ = _request(port, "GET", "/static/app.js")
        assert status_js == 200 and "javascript" in ctype_js

        status_runs, _, raw_runs = _request(port, "GET", "/api/runs")
        assert status_runs == 200 and json.loads(raw_runs)["default_run_id"] == "ui1"

        status_run, _, raw_run = _request(port, "GET", "/api/run?run_id=ui1")
        assert status_run == 200
        payload = json.loads(raw_run)
        assert payload["counts"]["waiting"] == 2
        prop1 = payload["proposals"][0]

        # Guard against DNS rebinding and cross-site POST attacks
        bad_host, _, _ = _request(port, "GET", "/api/runs", headers={"Host": "evil.example:8766"})
        assert bad_host == 403
        bad_origin, _, _ = _request(
            port,
            "POST",
            "/api/approve",
            body={"run_id": "ui1", "item_id": prop1["item_id"], "token": prop1["approval_token"]},
            headers={"Origin": "https://evil.example"},
        )
        assert bad_origin == 403

        # Ensure Web UI never exposes a target write endpoint
        no_write, _, _ = _request(port, "POST", "/api/write", body={"run_id": "ui1"})
        assert no_write == 404

        # Wrong token returns 400, valid token approves with optional dropped fields
        bad_tok, _, _ = _request(
            port,
            "POST",
            "/api/approve",
            body={"run_id": "ui1", "item_id": prop1["item_id"], "token": "wrong"},
        )
        assert bad_tok == 400

        ok_approve, _, raw_app = _request(
            port,
            "POST",
            "/api/approve",
            body={
                "run_id": "ui1",
                "item_id": prop1["item_id"],
                "token": prop1["approval_token"],
                "note": "checked in UI",
            },
        )
        assert ok_approve == 200 and json.loads(raw_app)["proposal"]["status"] == "APPROVED"

        ok_all, _, raw_all = _request(
            port,
            "POST",
            "/api/approve-all",
            body={"run_id": "ui1", "note": "batch checked"},
        )
        assert ok_all == 200 and len(json.loads(raw_all)["approved"]) == 1

        not_found_get, _, _ = _request(port, "GET", "/api/missing")
        assert not_found_get == 404
        bad_run_id, _, _ = _request(port, "GET", "/api/run?run_id=../bad")
        assert bad_run_id == 400
        auto_run, _, raw_auto = _request(port, "GET", "/api/run")
        assert auto_run == 200 and json.loads(raw_auto)["run_id"] == "ui1"
        bad_all, _, _ = _request(port, "POST", "/api/approve-all", body={"run_id": "../bad"})
        assert bad_all == 400
    finally:
        server.shutdown()
        server.server_close()


def test_cli_ui_demo_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from http.server import ThreadingHTTPServer

    monkeypatch.chdir(tmp_path)
    called: list[str] = []
    monkeypatch.setattr(
        ThreadingHTTPServer,
        "serve_forever",
        lambda self: called.append(str(self.server_address[1])),
    )
    assert main(["ui", "--demo", "--workdir", "demo-ui", "--port", "0", "--no-open"]) == 0
    assert called and (tmp_path / "demo-ui" / "runs" / "demo" / "run.json").is_file()
