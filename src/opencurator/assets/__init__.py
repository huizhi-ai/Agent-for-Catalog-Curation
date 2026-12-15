"""Asset providers."""

from opencurator.assets.base import Asset
from opencurator.assets.mock import MockAssetProvider
from opencurator.assets.stock import StockPhotoProvider

__all__ = ["Asset", "MockAssetProvider", "StockPhotoProvider"]
