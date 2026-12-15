"""Offline asset provider. It never opens a socket."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from opencurator.assets.base import Asset
from opencurator.models import AssetConfig


class MockAssetProvider:
    """Return configured fixtures, or one synthetic asset for any query."""

    def __init__(self, config: AssetConfig) -> None:
        self.config = config

    def search(self, query: str, limit: int = 5) -> list[Asset]:
        """Return up to ``limit`` assets for ``query``."""
        rows = self.config.fixtures.get(query)
        if not rows:
            rows = [
                {
                    "asset_id": "sample-1",
                    "url": "https://example.com/assets/sample-1.jpg",
                    "license_name": "CC0-1.0",
                    "attribution": "Synthetic photo for offline use",
                    "creator": "OpenCurator sample",
                }
            ]
        return [_asset(row) for row in rows[:limit]]


def _asset(row: Mapping[str, Any]) -> Asset:
    return Asset(
        asset_id=str(row.get("asset_id") or ""),
        url=str(row.get("url") or ""),
        license_name=str(row.get("license_name") or ""),
        attribution=str(row.get("attribution") or ""),
        creator=str(row.get("creator") or ""),
    )
