"""SQLite review store and on-disk run artifacts."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from opencurator.ids import validate_id
from opencurator.messages import suggestion


def utc_now() -> str:
    """Return a UTC timestamp without microseconds."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Any) -> None:
    """Atomically replace ``path`` with pretty JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
        os.replace(temporary, path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def read_json(path: Path) -> dict[str, Any] | None:
    """Return a JSON object, or ``None`` when the file is absent."""
    if not path.is_file():
        return None
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return None
    return loaded


class ReviewStore:
    """Idempotency keys, item events, and the review register."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS applied (
                    idem_key TEXT PRIMARY KEY,
                    target TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    field TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS register (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    field TEXT NOT NULL,
                    reason_code TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    suggestion TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def event(
        self,
        run_id: str,
        item_id: str,
        stage: str,
        status: str,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        """Append one stage event."""
        encoded = json.dumps(detail, ensure_ascii=False, sort_keys=True) if detail else None
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO events (run_id, item_id, stage, status, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (run_id, item_id, stage, status, encoded, utc_now()),
            )

    def events(self, run_id: str, item_id: str | None = None) -> list[dict[str, Any]]:
        """Return events for a run, oldest first."""
        with self._conn() as conn:
            if item_id is None:
                rows = conn.execute(
                    """
                    SELECT run_id, item_id, stage, status, detail, created_at
                    FROM events WHERE run_id = ? ORDER BY id
                    """,
                    (run_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT run_id, item_id, stage, status, detail, created_at
                    FROM events WHERE run_id = ? AND item_id = ? ORDER BY id
                    """,
                    (run_id, item_id),
                ).fetchall()
        return [_event_row(row) for row in rows]

    def register(
        self,
        run_id: str,
        item_id: str,
        field: str,
        code: str,
        reason: str,
        stage: str,
        status: str = "open",
    ) -> None:
        """Insert a register row unless the same open finding is already there."""
        if status not in {"open", "info", "resolved"}:
            status = "open"
        with self._conn() as conn:
            existing = conn.execute(
                """
                SELECT id FROM register
                WHERE run_id = ? AND item_id = ? AND field = ?
                  AND reason_code = ? AND stage = ? AND status = ?
                """,
                (run_id, item_id, field, code, stage, status),
            ).fetchone()
            if existing is not None:
                return
            conn.execute(
                """
                INSERT INTO register (
                    run_id, item_id, field, reason_code, reason, suggestion,
                    stage, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, item_id, field, code, reason, suggestion(code), stage, status, utc_now()),
            )

    def registrations(
        self,
        run_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return register rows, optionally filtered."""
        columns = (
            "SELECT run_id, item_id, field, reason_code, reason, suggestion, "
            "stage, status, created_at FROM register "
        )
        both = columns + "WHERE run_id = ? AND status = ? ORDER BY id"
        by_run = columns + "WHERE run_id = ? ORDER BY id"
        by_status = columns + "WHERE status = ? ORDER BY id"
        everything = columns + "ORDER BY id"
        if run_id is not None and status is not None:
            query, args = both, [run_id, status]
        elif run_id is not None:
            query, args = by_run, [run_id]
        elif status is not None:
            query, args = by_status, [status]
        else:
            query, args = everything, []
        with self._conn() as conn:
            rows = conn.execute(query, args).fetchall()
        return [dict(row) for row in rows]

    def mark_applied(
        self,
        idem_key: str,
        target: str,
        item_id: str,
        field_name: str,
        content_hash: str,
        run_id: str,
    ) -> None:
        """Remember a successful field write."""
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO applied (
                    idem_key, target, item_id, field, content_hash, run_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (idem_key, target, item_id, field_name, content_hash, run_id, utc_now()),
            )

    def applied(self, idem_key: str) -> dict[str, Any] | None:
        """Return the previous write for ``idem_key``, if any."""
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT idem_key, target, item_id, field, content_hash, run_id, created_at
                FROM applied WHERE idem_key = ?
                """,
                (idem_key,),
            ).fetchone()
        if row is None:
            return None
        return dict(row)

    def export_csv(self, run_id: str, path: Path) -> int:
        """Write the run register to CSV. Returns the number of rows."""
        import csv

        rows = self.registrations(run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "item_id",
            "field",
            "reason_code",
            "reason",
            "suggestion",
            "stage",
            "status",
            "run_id",
            "created_at",
        ]
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: row.get(key, "") for key in fieldnames})
        return len(rows)


def _event_row(row: sqlite3.Row) -> dict[str, Any]:
    detail = json.loads(row["detail"]) if row["detail"] else None
    return {
        "run_id": row["run_id"],
        "item_id": row["item_id"],
        "stage": row["stage"],
        "status": row["status"],
        "detail": detail,
        "created_at": row["created_at"],
    }


class RunFiles:
    """JSON artifacts for one run, kept beside the database for reviewers."""

    def __init__(self, workspace: Path, run_id: str) -> None:
        self.run_id = validate_id(run_id, "run id")
        self.root = workspace / "runs" / self.run_id
        self.root.mkdir(parents=True, exist_ok=True)

    def item_dir(self, item_id: str) -> Path:
        """Directory for one item's artifacts."""
        return self.root / validate_id(item_id, "item id")

    def save(self, item_id: str, name: str, payload: Mapping[str, Any]) -> None:
        """Write ``name``.json for an item."""
        write_json(self.item_dir(item_id) / f"{name}.json", dict(payload))

    def load(self, item_id: str, name: str) -> dict[str, Any] | None:
        """Read ``name``.json for an item."""
        return read_json(self.item_dir(item_id) / f"{name}.json")

    def save_proposal(self, item_id: str, payload: Mapping[str, Any]) -> None:
        """Write the human-review proposal."""
        folder = self.root / "proposals"
        write_json(folder / f"{validate_id(item_id, 'item id')}.json", dict(payload))

    def load_proposal(self, item_id: str) -> dict[str, Any] | None:
        """Read a proposal."""
        return read_json(self.root / "proposals" / f"{validate_id(item_id, 'item id')}.json")

    def proposals(self) -> list[dict[str, Any]]:
        """Return every proposal in this run."""
        folder = self.root / "proposals"
        if not folder.is_dir():
            return []
        found: list[dict[str, Any]] = []
        for path in sorted(folder.glob("*.json")):
            payload = read_json(path)
            if payload is not None:
                found.append(payload)
        return found

    def save_run(self, payload: Mapping[str, Any]) -> None:
        """Write run-level metadata."""
        write_json(self.root / "run.json", dict(payload))
