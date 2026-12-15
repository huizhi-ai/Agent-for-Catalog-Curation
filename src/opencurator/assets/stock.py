"""Generic stock-photo HTTP provider.

The host and the key variable name both come from configuration. The response
shape is ``{"photos": [{"id", "url", "license", "attribution", "creator"}]}``.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlencode, urlparse

from opencurator.assets.base import Asset
from opencurator.errors import ConfigError, ProviderError
from opencurator.models import AssetConfig


class StockPhotoProvider:
    """Search a stock-photo API once per call. There is no default host."""

    def __init__(self, config: AssetConfig) -> None:
        if not config.base_url.strip():
            raise ConfigError("Stock photo base_url is required. There is no default host.")
        parsed = urlparse(config.base_url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ConfigError("Stock photo base_url must be an absolute http(s) URL.")
        if parsed.username or parsed.password:
            raise ConfigError("Stock photo base_url must not include credentials.")
        if not config.api_key_env.strip():
            raise ConfigError(
                "Stock photo api_key_env is required. The key is not given a default."
            )
        self.config = config
        self._opener = urllib.request.build_opener()

    def search(self, query: str, limit: int = 5) -> list[Asset]:
        """GET the configured endpoint and return license metadata."""
        key = os.environ.get(self.config.api_key_env, "").strip()
        if not key:
            raise ConfigError(
                f"Set {self.config.api_key_env} for the stock photo provider. "
                "The value is not stored."
            )
        query_text = urlencode({"per_page": limit, "query": query})
        separator = "&" if "?" in self.config.base_url else "?"
        url = f"{self.config.base_url}{separator}{query_text}"
        request = urllib.request.Request(  # noqa: S310
            url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {key}",
                "User-Agent": "opencurator",
            },
            method="GET",
        )
        try:
            with self._opener.open(request, timeout=self.config.timeout_sec) as response:  # noqa: S310
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"Stock photo search failed with HTTP {exc.code}.") from None
        except urllib.error.URLError:
            raise ProviderError("Stock photo search failed.") from None
        return _parse(raw, limit)


def _parse(raw: bytes, limit: int) -> list[Asset]:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderError("Stock photo response was not JSON.") from exc
    if not isinstance(payload, dict):
        raise ProviderError("Stock photo response must be a JSON object.")
    photos = payload.get("photos")
    if not isinstance(photos, list):
        raise ProviderError("Stock photo response is missing a photos list.")
    assets: list[Asset] = []
    for row in photos[:limit]:
        if not isinstance(row, dict):
            continue
        assets.append(
            Asset(
                asset_id=str(row.get("id") or ""),
                url=str(row.get("url") or ""),
                license_name=str(row.get("license") or ""),
                attribution=str(row.get("attribution") or ""),
                creator=str(row.get("creator") or ""),
            )
        )
    return assets
