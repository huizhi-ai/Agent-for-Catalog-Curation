"""JSON file catalog. One document, one object per item."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from opencurator.adapters.memory import MappingCatalog
from opencurator.errors import AdapterError
from opencurator.ids import validate_id
from opencurator.models import Fault, WriteResult
from opencurator.store import write_json


class JsonCatalog:
    """Read and write a JSON catalog on disk."""

    def __init__(self, path: str | Path, faults: Sequence[Fault] | None = None) -> None:
        self.path = Path(path)
        document = _load(self.path)
        items = _items(document)
        self.meta = {key: value for key, value in document.items() if key != "items"}
        self._memory = MappingCatalog(items, faults=faults, saver=self._save)

    def list_ids(self, scope: str | None = None) -> list[str]:
        """List item ids."""
        return self._memory.list_ids(scope)

    def fetch_snapshot(self, item_id: str) -> dict[str, Any]:
        """Fetch the stored item."""
        return self._memory.fetch_snapshot(item_id)

    def fetch_live(self, item_id: str) -> dict[str, Any]:
        """Fetch the current item."""
        return self._memory.fetch_live(item_id)

    def patch(self, item_id: str, fields: Mapping[str, Any]) -> None:
        """Update fields and save."""
        self._memory.patch(item_id, fields)

    def write(self, item_id: str, changes: Mapping[str, str], idem_key: str) -> WriteResult:
        """Write fields once."""
        return self._memory.write(item_id, changes, idem_key)

    def readback(self, item_id: str, fields: Sequence[str]) -> dict[str, Any]:
        """Read fields back."""
        return self._memory.readback(item_id, fields)

    def restore(self, item_id: str, baseline: Mapping[str, str]) -> WriteResult:
        """Restore fields."""
        return self._memory.restore(item_id, baseline)

    def _save(self) -> None:
        items = [self._memory.items[item_id] for item_id in sorted(self._memory.items)]
        payload = dict(self.meta)
        payload["items"] = items
        write_json(self.path, payload)


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise AdapterError(f"Catalog not found: {path}")
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise AdapterError(f"Catalog is not JSON: {path}") from exc
    if not isinstance(loaded, dict):
        raise AdapterError("Catalog root must be a JSON object")
    return loaded


def _items(document: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    raw = document.get("items")
    if not isinstance(raw, list):
        raise AdapterError("Catalog items must be a list")
    items: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(raw):
        if not isinstance(row, dict):
            raise AdapterError(f"items[{index}] must be an object")
        item_id = row.get("item_id")
        if not isinstance(item_id, str):
            raise AdapterError(f"items[{index}].item_id must be a string")
        validate_id(item_id, "item id")
        if item_id in items:
            raise AdapterError(f"Duplicate item id {item_id}")
        items[item_id] = dict(row)
    return items
