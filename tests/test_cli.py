"""Command line, demo, registry, and batch planning."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from opencurator.batch import plan_batches
from opencurator.cli import main
from opencurator.errors import ConfigError, public_error
from opencurator.packs import bundled_text
from opencurator.registry import available, load_symbol


def test_registry_builtins() -> None:
    assert "json" in available("opencurator.adapters")
    assert "mock" in available("opencurator.llm_providers")
    assert load_symbol("opencurator.packs", "travel_ticket")()
    with pytest.raises(ConfigError):
        load_symbol("opencurator.adapters", "missing")


def test_plan_is_deterministic() -> None:
    first = plan_batches(["b", "a", "a", "c", "d"], batch_size=2, shards=2)
    second = plan_batches(["d", "c", "b", "a"], batch_size=2, shards=2)
    assert first == second
    assert first[0][0][0] == "a"
    with pytest.raises(ConfigError):
        plan_batches(["a"], 0, 1)


def test_check_and_plan_commands() -> None:
    assert main(["version"]) == 0
    assert main(["check"]) == 0
    assert main(["plan", "--ids", "b,a,c", "--batch-size", "2", "--shards", "2"]) == 0
    assert main(["plan"]) == 2


def test_demo_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["demo", "--workdir", "demo", "--lang", "zh"]) == 0
    catalog = json.loads((tmp_path / "demo" / "catalog.json").read_text(encoding="utf-8"))
    stale = next(item for item in catalog["items"] if item["item_id"] == "at-1008")
    assert stale["city"] == "Cape Linden"
    assert "Book on our website" in stale["summary"]
    register = (tmp_path / "demo" / "register" / "demo.csv").read_text(encoding="utf-8")
    assert "stale_snapshot" in register
    assert "refund_conflict" in register


def test_run_approve_status_restore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    catalog = tmp_path / "catalog.json"
    catalog.write_text(bundled_text("attractions.json"), encoding="utf-8")
    config = tmp_path / "config.yaml"
    work = tmp_path / "work"
    config.write_text(
        "\n".join(
            [
                f"workspace: {work}",
                "limits:",
                "  max_items_per_run: 2",
                "adapters:",
                "  target_name: cli",
                "  source:",
                "    name: json",
                f"    options: {{path: {json.dumps(str(catalog))}}}",
                "  target:",
                "    name: json",
                f"    options: {{path: {json.dumps(str(catalog))}}}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    common = ["--config", str(config)]
    assert main(["run", *common, "--run-id", "cli1", "--ids", "at-1001,at-1002"]) == 0
    assert main(["run", *common, "--run-id", "too-many"]) == 2
    status = main(["status", *common, "--run-id", "cli1"])
    assert status == 0
    proposals = list((work / "runs" / "cli1" / "proposals").glob("*.json"))
    assert proposals
    proposal = json.loads(proposals[0].read_text(encoding="utf-8"))
    if proposal["changes"]:
        assert (
            main(
                [
                    "approve",
                    *common,
                    "--run-id",
                    "cli1",
                    "--item",
                    proposal["item_id"],
                    "--token",
                    "wrong-token",
                ]
            )
            == 2
        )
        assert (
            main(
                [
                    "approve",
                    *common,
                    "--run-id",
                    "cli1",
                    "--item",
                    proposal["item_id"],
                    "--token",
                    proposal["approval_token"],
                ]
            )
            == 0
        )
    assert main(["approve", *common, "--run-id", "cli1", "--all"]) == 0
    assert (
        main(
            [
                "run",
                *common,
                "--run-id",
                "cli1",
                "--ids",
                "at-1001,at-1002",
                "--stages",
                "write,readback",
                "--write",
            ]
        )
        == 0
    )
    before = json.loads(catalog.read_text(encoding="utf-8"))
    assert main(["restore", *common, "--run-id", "cli1", "--ids", "at-1001,at-1002"]) == 2
    assert (
        main(
            [
                "restore",
                *common,
                "--run-id",
                "cli1",
                "--ids",
                "at-1001,at-1002",
                "--write",
            ]
        )
        == 0
    )
    after = json.loads(catalog.read_text(encoding="utf-8"))
    assert before["items"][0]["item_id"] == after["items"][0]["item_id"]
    monkeypatch.setenv("OPENCURATOR_LLM_API_KEY", "sentinel-example-value")
    for path in (work / "runs" / "cli1").rglob("*"):
        if path.is_file():
            assert "sentinel-example-value" not in path.read_text(encoding="utf-8")


def test_examples_match_bundle() -> None:
    root = Path(__file__).resolve().parents[1]
    for name in ("attractions.json", "llm_fixtures.yaml", "demo_scenario.yaml"):
        assert (root / "examples" / name).read_text(encoding="utf-8") == bundled_text(name)


def test_public_error_keeps_ordinary_text() -> None:
    assert "TimeoutError" in public_error(
        TimeoutError("write timed out before the catalog was updated")
    )
