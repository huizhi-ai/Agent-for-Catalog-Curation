"""Builders for pipeline tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from opencurator.config import load_settings
from opencurator.pipeline import RunContext, open_endpoints
from opencurator.store import RunFiles


def write_catalog(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"catalog": "test", "items": items}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def sample_item(item_id: str = "at-1", **overrides: str) -> dict[str, str]:
    item = {
        "item_id": item_id,
        "title": "Sample Visit",
        "attraction": "Sample Point",
        "city": "Port Meridian",
        "summary": "Walk the marked path.  Book on our website.",
        "highlights": "One viewpoint.",
        "inclusions": "Path entry.",
        "exclusions": "Transport.",
        "cancellation_policy": "Cancel by 24 hours before the visit.",
        "meeting_point": "Main gate.",
        "duration": "60 minutes",
        "age_policy": "Ages 6 and older.",
    }
    item.update(overrides)
    return item


def make_context(
    tmp_path: Path,
    items: list[dict[str, Any]],
    *,
    run_id: str = "run1",
    write_enabled: bool = False,
    fixtures: dict[str, dict[str, str]] | None = None,
    sets: list[str] | None = None,
) -> tuple[RunContext, Path]:
    catalog = tmp_path / "catalog.json"
    write_catalog(catalog, items)
    config: dict[str, Any] = {
        "workspace": str(tmp_path / "work"),
        "adapters": {
            "target_name": "test",
            "source": {"name": "json", "options": {"path": str(catalog)}},
            "target": {"name": "json", "options": {"path": str(catalog)}},
        },
    }
    if fixtures:
        fix_path = tmp_path / "fixtures.yaml"
        import yaml

        fix_path.write_text(yaml.safe_dump(fixtures), encoding="utf-8")
        config["llm"] = {"provider": "mock", "fixtures_file": str(fix_path)}
    config_path = tmp_path / "config.yaml"
    import yaml

    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    settings = load_settings(config_path, sets)
    source, target, llm, gate, store = open_endpoints(settings)
    ctx = RunContext(
        run_id=run_id,
        settings=settings,
        source=source,
        target=target,
        llm=llm,
        gate=gate,
        store=store,
        files=RunFiles(settings.workspace, run_id),
        item_ids=[str(item["item_id"]) for item in items],
        write_enabled=write_enabled,
    )
    return ctx, catalog
