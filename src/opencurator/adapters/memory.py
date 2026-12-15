"""In-memory catalog shared by the JSON and CSV adapters."""

from __future__ import annotations

import copy
import threading
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from opencurator.errors import AdapterError
from opencurator.ids import validate_id
from opencurator.models import Fault, WriteResult


class MappingCatalog:
    """Item store with snapshot copies, one-shot writes, and optional faults."""

    def __init__(
        self,
        items: dict[str, dict[str, Any]],
        *,
        faults: Sequence[Fault] | None = None,
        saver: Callable[[], None] | None = None,
    ) -> None:
        self.items = items
        self.faults = list(faults or [])
        self._saver = saver
        self._lock = threading.Lock()

    def list_ids(self, scope: str | None = None) -> list[str]:
        """Return sorted ids. ``city:Name`` filters on the city field."""
        with self._lock:
            ids = sorted(self.items)
            if scope is None or scope == "":
                return ids
            if scope.startswith("city:"):
                city = scope.split(":", 1)[1]
                return [
                    item_id for item_id in ids if str(self.items[item_id].get("city", "")) == city
                ]
            if scope.startswith("id:"):
                wanted = {part for part in scope.split(":", 1)[1].split(",") if part}
                return [item_id for item_id in ids if item_id in wanted]
            raise AdapterError(f"Unsupported scope: {scope}")

    def fetch_snapshot(self, item_id: str) -> dict[str, Any]:
        """Return a detached copy of the stored item."""
        with self._lock:
            return copy.deepcopy(self._require(item_id))

    def fetch_live(self, item_id: str) -> dict[str, Any]:
        """Return a detached copy of the item as it is now."""
        with self._lock:
            return copy.deepcopy(self._require(item_id))

    def patch(self, item_id: str, fields: Mapping[str, Any]) -> None:
        """Update fields in place. Used to simulate a concurrent edit."""
        with self._lock:
            self._patch(item_id, fields)

    def _patch(self, item_id: str, fields: Mapping[str, Any]) -> None:
        row = self._require(item_id)
        for key, value in fields.items():
            if key == "item_id":
                raise AdapterError("item_id cannot be patched")
            row[key] = value
        self._save()

    def write(self, item_id: str, changes: Mapping[str, str], idem_key: str) -> WriteResult:
        """Apply ``changes`` once. A fault can raise before or after the update."""
        with self._lock:
            return self._write(item_id, changes, idem_key)

    def _write(self, item_id: str, changes: Mapping[str, str], idem_key: str) -> WriteResult:
        self._fire("write", "before")
        row = self._require(item_id)
        for key, value in changes.items():
            row[key] = value
        self._save()
        self._fire("write", "after")
        return WriteResult(ok=True, item_id=item_id, idem_key=idem_key)

    def readback(self, item_id: str, fields: Sequence[str]) -> dict[str, Any]:
        """Return the current values for ``fields``."""
        row = self.fetch_live(item_id)
        return {field: row.get(field) for field in fields}

    def restore(self, item_id: str, baseline: Mapping[str, str]) -> WriteResult:
        """Put baseline values back."""
        with self._lock:
            return self._restore(item_id, baseline)

    def _restore(self, item_id: str, baseline: Mapping[str, str]) -> WriteResult:
        self._fire("restore", "before")
        row = self._require(item_id)
        for key, value in baseline.items():
            row[key] = value
        self._save()
        self._fire("restore", "after")
        return WriteResult(ok=True, item_id=item_id, idem_key="")

    def _require(self, item_id: str) -> dict[str, Any]:
        validate_id(item_id, "item id")
        row = self.items.get(item_id)
        if row is None:
            raise AdapterError(f"Unknown item {item_id}")
        return row

    def _save(self) -> None:
        if self._saver is not None:
            self._saver()

    def _fire(self, op: str, when: str) -> None:
        mode = "raise_before" if when == "before" else "raise_after"
        for fault in self.faults:
            if fault.op == op and fault.mode == mode and fault.remaining > 0:
                fault.remaining -= 1
                raise TimeoutError(f"{op} timed out {when} the catalog was updated")
