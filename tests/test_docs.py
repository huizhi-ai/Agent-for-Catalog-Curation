"""The configuration reference stays aligned with the packaged defaults."""

from __future__ import annotations

from pathlib import Path

import yaml


def test_configuration_doc_mentions_default_keys() -> None:
    root = Path(__file__).resolve().parents[1]
    document = (root / "docs" / "configuration.md").read_text(encoding="utf-8")
    defaults = yaml.safe_load(
        (root / "src" / "opencurator" / "default.yaml").read_text(encoding="utf-8")
    )

    def walk(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                assert f"`{key}`" in document or key in document
                walk(child)

    walk(defaults)
