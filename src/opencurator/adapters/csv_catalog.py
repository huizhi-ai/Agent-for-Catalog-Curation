"""CSV file catalog. One header row, one item per line, all values as text."""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from opencurator.adapters.memory import MappingCatalog
from opencurator.errors import AdapterError
from opencurator.ids import validate_id
from opencurator.models import Fault, WriteResult


class CsvCatalog:
    """Read and write a CSV catalog on disk."""

    def __init__(self, path: str | Path, faults: Sequence[Fault] | None = None) -> None:
        self.path = Path(path)
        self._memory = MappingCatalog(_load(self.path), faults=faults, saver=self._save)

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
        rows = [self._memory.items[item_id] for item_id in sorted(self._memory.items)]
        fieldnames = ["item_id"]
        extra: list[str] = []
        seen = {"item_id"}
        for row in rows:
            for key in row:
                if key not in seen:
                    seen.add(key)
                    extra.append(key)
        fieldnames.extend(sorted(extra))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {key: "" if row.get(key) is None else str(row.get(key)) for key in fieldnames}
                )


def _load(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        raise AdapterError(f"Catalog not found: {path}")
    items: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or "item_id" not in reader.fieldnames:
            raise AdapterError("CSV catalog must include an item_id column")
        for index, row in enumerate(reader):
            item_id = (row.get("item_id") or "").strip()
            validate_id(item_id, "item id")
            if item_id in items:
                raise AdapterError(f"Duplicate item id {item_id}")
            items[item_id] = {
                key: value if value is not None else "" for key, value in row.items() if key
            }
            items[item_id]["item_id"] = item_id
            if index > 100_000:
                raise AdapterError("CSV catalog is unexpectedly large")
    return items
