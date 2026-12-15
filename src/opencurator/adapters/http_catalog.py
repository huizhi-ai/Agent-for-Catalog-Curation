"""Configurable HTTP catalog. There is no default host.

Reads may be retried with exponential backoff. Writes and restores are a
single attempt.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any
from urllib.parse import urlencode, urlparse

from opencurator.errors import AdapterError, ConfigError
from opencurator.ids import validate_id
from opencurator.models import WriteResult

_RETRY_STATUS = {429, 500, 502, 503, 504}


class HttpCatalog:
    """Read and write items over HTTP using paths from configuration."""

    def __init__(
        self,
        base_url: str,
        *,
        auth_header_env: str = "",
        auth_header_name: str = "Authorization",
        item_path: str = "/items/{item_id}",
        list_path: str = "/items",
        id_field: str = "item_id",
        page_param: str = "page",
        page_size_param: str = "page_size",
        page_size: int = 50,
        items_key: str = "items",
        next_key: str = "next",
        timeout_sec: float = 30,
        read_retries: int = 2,
        backoff_sec: float = 0.2,
        field_map: dict[str, str] | None = None,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ConfigError("HTTP catalog base_url is required. There is no default host.")
        self.base_url = _validate_base(base_url.strip())
        self.auth_header_env = auth_header_env
        self.auth_header_name = auth_header_name or "Authorization"
        self.item_path = item_path
        self.list_path = list_path
        self.id_field = id_field
        self.page_param = page_param
        self.page_size_param = page_size_param
        self.page_size = int(page_size)
        self.items_key = items_key
        self.next_key = next_key
        self.timeout_sec = float(timeout_sec)
        self.read_retries = int(read_retries)
        self.backoff_sec = float(backoff_sec)
        self.field_map = dict(field_map or {})
        self._sleep: Callable[[float], None] = time.sleep
        self._opener = urllib.request.build_opener()

    def list_ids(self, scope: str | None = None) -> list[str]:
        """Page through the list endpoint and return ids."""
        found: list[str] = []
        page: int | None = 1
        seen_pages = 0
        while page is not None:
            seen_pages += 1
            if seen_pages > 1000:
                raise AdapterError("HTTP catalog pagination exceeded 1000 pages.")
            query = urlencode({self.page_param: page, self.page_size_param: self.page_size})
            payload = self._request("GET", f"{self.list_path}?{query}", None, retry=True)
            rows = payload.get(self.items_key) or []
            if not isinstance(rows, list):
                raise AdapterError(f"HTTP list field {self.items_key} must be a list.")
            if not rows:
                break
            for row in rows:
                if isinstance(row, dict):
                    found.append(self._id_of(row))
            page = _next_page(payload.get(self.next_key))
        if scope and scope.startswith("id:"):
            wanted = {part for part in scope.split(":", 1)[1].split(",") if part}
            return [item_id for item_id in found if item_id in wanted]
        return found

    def fetch_snapshot(self, item_id: str) -> dict[str, Any]:
        """GET one item."""
        return self._get_item(item_id)

    def fetch_live(self, item_id: str) -> dict[str, Any]:
        """GET one item again. This is the freshness check."""
        return self._get_item(item_id)

    def readback(self, item_id: str, fields: Sequence[str]) -> dict[str, Any]:
        """GET the item and return the requested fields."""
        row = self._get_item(item_id)
        return {field: row.get(field) for field in fields}

    def write(self, item_id: str, changes: Mapping[str, str], idem_key: str) -> WriteResult:
        """PUT changed fields once."""
        self._put_item(item_id, dict(changes))
        return WriteResult(ok=True, item_id=item_id, idem_key=idem_key)

    def restore(self, item_id: str, baseline: Mapping[str, str]) -> WriteResult:
        """PUT the previous values once."""
        self._put_item(item_id, dict(baseline))
        return WriteResult(ok=True, item_id=item_id, idem_key="")

    def _get_item(self, item_id: str) -> dict[str, Any]:
        validate_id(item_id, "item id")
        path = self.item_path.replace("{item_id}", item_id)
        payload = self._request("GET", path, None, retry=True)
        if self.items_key in payload and isinstance(payload[self.items_key], dict):
            payload = payload[self.items_key]
        return self._localize(payload)

    def _put_item(self, item_id: str, fields: Mapping[str, str]) -> None:
        validate_id(item_id, "item id")
        path = self.item_path.replace("{item_id}", item_id)
        self._request("PUT", path, self._remotize(fields), retry=False)

    def _localize(self, row: Mapping[str, Any]) -> dict[str, Any]:
        if not self.field_map:
            return dict(row)
        return {self.field_map.get(str(key), str(key)): value for key, value in row.items()}

    def _remotize(self, fields: Mapping[str, str]) -> dict[str, str]:
        inverse = {local: remote for remote, local in self.field_map.items()}
        return {inverse.get(key, key): value for key, value in fields.items()}

    def _id_of(self, row: Mapping[str, Any]) -> str:
        local = self._localize(row)
        raw = local.get("item_id", row.get(self.id_field))
        if not isinstance(raw, str):
            raise AdapterError("HTTP item is missing an id.")
        return validate_id(raw, "item id")

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": "opencurator"}
        if self.auth_header_env:
            value = os.environ.get(self.auth_header_env, "").strip()
            if not value:
                raise ConfigError(
                    f"Set {self.auth_header_env} for the HTTP catalog. "
                    "The value is not given a default."
                )
            headers[self.auth_header_name] = value
        return headers

    def _request(
        self,
        method: str,
        path: str,
        body: Mapping[str, str] | None,
        *,
        retry: bool,
    ) -> dict[str, Any]:
        url = self.base_url + (path if path.startswith("/") else f"/{path}")
        attempts = (self.read_retries + 1) if retry and method == "GET" else 1
        status = 0
        for attempt in range(attempts):
            status, payload = self._once(method, url, body)
            if status == 200:
                return payload
            if method != "GET" or status not in _RETRY_STATUS:
                break
            if attempt + 1 < attempts:
                self._sleep(self.backoff_sec * (2**attempt))
        if method == "GET":
            raise AdapterError(f"HTTP GET failed with status {status} after {attempts} attempts.")
        raise AdapterError(f"HTTP {method} failed with status {status}. Writes are not retried.")

    def _once(
        self, method: str, url: str, body: Mapping[str, str] | None
    ) -> tuple[int, dict[str, Any]]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=self._headers(), method=method)  # noqa: S310
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with self._opener.open(request, timeout=self.timeout_sec) as response:  # noqa: S310
                raw = response.read()
                status = int(getattr(response, "status", 200))
        except urllib.error.HTTPError as exc:
            return int(exc.code), {}
        except urllib.error.URLError:
            return 0, {}
        return status, _object(raw)


def _validate_base(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ConfigError("HTTP catalog base_url must be an absolute http(s) URL.")
    if parsed.username or parsed.password:
        raise ConfigError(
            "HTTP catalog base_url must not include credentials. Use an environment variable."
        )
    return url.rstrip("/")


def _next_page(value: Any) -> int | None:
    if value in (None, "", 0, False):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    raise AdapterError("HTTP pagination next must be a page number or empty.")


def _object(raw: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AdapterError("HTTP catalog returned a body that is not JSON.") from exc
    if not isinstance(payload, dict):
        raise AdapterError("HTTP catalog JSON must be an object.")
    return payload
