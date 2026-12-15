"""One-command offline demo of draft, review, stale skip, write, and readback."""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from opencurator.adapters.json_catalog import JsonCatalog
from opencurator.config import load_settings
from opencurator.errors import ConfigError
from opencurator.ids import validate_id
from opencurator.packs import bundled_text, load_yaml_text
from opencurator.pipeline import RunContext, open_endpoints, run
from opencurator.review import approve_all
from opencurator.store import RunFiles


@dataclass
class DemoResult:
    """What the offline demo observed."""

    run_id: str
    workdir: Path
    outcomes: dict[str, str]
    written: int
    stale: tuple[str, ...]
    idempotent_skips: int
    failures: tuple[str, ...]


def run_demo(workdir: Path, *, language: str = "en", run_id: str = "demo") -> DemoResult:
    """Copy the bundled sample, run the pipeline, and check the scenario file."""
    _prepare(workdir)
    validate_id(run_id, "run id")
    catalog_path = workdir / "catalog.json"
    fixtures_path = workdir / "fixtures.yaml"
    scenario_path = workdir / "scenario.yaml"
    catalog_path.write_text(bundled_text("attractions.json"), encoding="utf-8")
    fixtures_path.write_text(bundled_text("llm_fixtures.yaml"), encoding="utf-8")
    scenario_path.write_text(bundled_text("demo_scenario.yaml"), encoding="utf-8")
    config_path = workdir / "demo.yaml"
    config_path.write_text(
        "\n".join(
            [
                f"language: {language}",
                "pack: travel_ticket",
                f"workspace: {workdir.as_posix()}",
                "llm:",
                "  provider: mock",
                f"  fixtures_file: {fixtures_path.as_posix()}",
                "adapters:",
                "  target_name: demo",
                "  source:",
                "    name: json",
                f"    options: {{path: {json.dumps(catalog_path.as_posix())}}}",
                "  target:",
                "    name: json",
                f"    options: {{path: {json.dumps(catalog_path.as_posix())}}}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    scenario = load_yaml_text(scenario_path.read_text(encoding="utf-8"))
    settings = load_settings(config_path)
    source, target, llm, gate, store = open_endpoints(settings)
    files = RunFiles(settings.workspace, run_id)
    item_ids = source.list_ids(None)
    ctx = RunContext(
        run_id=run_id,
        settings=settings,
        source=source,
        target=target,
        llm=llm,
        gate=gate,
        store=store,
        files=files,
        item_ids=item_ids,
        write_enabled=False,
    )
    run(ctx, ["prerun", "draft", "propose"])
    _mutate(catalog_path, scenario)
    source, target, llm, gate, store = open_endpoints(settings)
    files = RunFiles(settings.workspace, run_id)
    approve_all(files, by="demo-reviewer", note="offline demo review")
    ctx = RunContext(
        run_id=run_id,
        settings=settings,
        source=source,
        target=target,
        llm=llm,
        gate=gate,
        store=store,
        files=files,
        item_ids=item_ids,
        write_enabled=True,
    )
    run(ctx, ["write", "readback", "register"])
    run(ctx, ["write"])
    outcomes = {
        item_id: item_outcome(store.events(run_id, item_id), files.load(item_id, "draft"))
        for item_id in item_ids
    }
    idempotent = sum(1 for event in store.events(run_id) if event["status"] == "idempotent_skip")
    written = sum(1 for outcome in outcomes.values() if outcome.startswith("written"))
    stale = tuple(item_id for item_id, outcome in outcomes.items() if outcome == "stale_snapshot")
    failures = tuple(
        _failures(
            scenario, outcomes, catalog_path, store.registrations(run_id), idempotent, written
        )
    )
    return DemoResult(
        run_id=run_id,
        workdir=workdir,
        outcomes=outcomes,
        written=written,
        stale=stale,
        idempotent_skips=idempotent,
        failures=failures,
    )


def item_outcome(events: list[dict[str, Any]], draft: Mapping[str, Any] | None) -> str:
    """Pick the outcome a person should see for one item."""
    write_status = [str(event["status"]) for event in events if event["stage"] == "write"]
    blocked = bool(draft and draft.get("blocked"))
    if "error" in write_status:
        return "error"
    if "stale_snapshot" in write_status:
        return "stale_snapshot"
    if "draft_changed" in write_status:
        return "draft_changed"
    if "write_failed" in write_status or "write_uncertain" in write_status:
        return "write_failed"
    if "ok" in write_status or "ok_after_probe" in write_status:
        return "written_partial" if blocked else "written"
    if "dry_run" in write_status:
        return "dry_run"
    if "waiting_for_human" in write_status:
        return "waiting_for_human"
    if "idempotent_skip" in write_status:
        return "idempotent_skip"
    return "unchanged"


def _prepare(workdir: Path) -> None:
    resolved = workdir.resolve()
    cwd = Path.cwd().resolve()
    if resolved == cwd or cwd not in resolved.parents:
        raise ConfigError("demo workdir must be a directory inside the current working directory")
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)


def _mutate(catalog_path: Path, scenario: Mapping[str, Any]) -> None:
    catalog = JsonCatalog(catalog_path)
    mutations = scenario.get("mutations") or []
    if not isinstance(mutations, list):
        raise ConfigError("scenario mutations must be a list")
    for row in mutations:
        if not isinstance(row, dict):
            raise ConfigError("scenario mutation must be a mapping")
        item_id = row.get("item_id")
        field_name = row.get("field")
        if not isinstance(item_id, str) or not isinstance(field_name, str) or "value" not in row:
            raise ConfigError("scenario mutation needs item_id, field, and value")
        catalog.patch(item_id, {field_name: row["value"]})


def _failures(
    scenario: Mapping[str, Any],
    outcomes: Mapping[str, str],
    catalog_path: Path,
    registrations: list[dict[str, Any]],
    idempotent: int,
    written: int,
) -> list[str]:
    expect = scenario.get("expect") or {}
    if not isinstance(expect, dict):
        return ["scenario expect must be a mapping"]
    problems: list[str] = []
    expected_outcomes = expect.get("outcomes") or {}
    if isinstance(expected_outcomes, dict):
        for item_id, outcome in expected_outcomes.items():
            if outcomes.get(str(item_id)) != outcome:
                problems.append(
                    f"{item_id} outcome is {outcomes.get(str(item_id))!r}, expected {outcome!r}"
                )
    min_written = int(expect.get("min_written") or 0)
    if written < min_written:
        problems.append(f"wrote {written} items, expected at least {min_written}")
    min_idempotent = int(expect.get("min_idempotent_skips") or 0)
    if idempotent < min_idempotent:
        problems.append(f"idempotent skips {idempotent}, expected at least {min_idempotent}")
    codes = {str(row["reason_code"]) for row in registrations}
    for code in expect.get("reason_codes") or []:
        if str(code) not in codes:
            problems.append(f"register is missing {code}")
    catalog = JsonCatalog(catalog_path)
    checks = expect.get("catalog") or []
    if isinstance(checks, list):
        for check in checks:
            if not isinstance(check, dict):
                continue
            item = catalog.fetch_live(str(check["item_id"]))
            value = "" if item.get(check["field"]) is None else str(item.get(check["field"]))
            if "equals" in check and value != check["equals"]:
                problems.append(f"{check['item_id']}.{check['field']} != expected text")
            if "contains" in check and str(check["contains"]).casefold() not in value.casefold():
                problems.append(f"{check['item_id']}.{check['field']} missing expected text")
            if (
                "not_contains" in check
                and str(check["not_contains"]).casefold() in value.casefold()
            ):
                problems.append(
                    f"{check['item_id']}.{check['field']} still contains forbidden text"
                )
    return problems
