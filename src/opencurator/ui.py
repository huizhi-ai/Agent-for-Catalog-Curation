"""Localhost-only Review Studio web UI for inspecting diffs and approving proposals.

This server is strictly review-only: it displays snapshots, drafts, rule-gate
findings, and register rows, and records signed human approvals or rejections
via ``approval_token``. It never invokes target writes.
"""

from __future__ import annotations

import ipaddress
import json
import sqlite3
import webbrowser
from collections.abc import Mapping
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files as pkg_files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from opencurator import __version__
from opencurator.errors import ConfigError, OpenCuratorError
from opencurator.ids import validate_id
from opencurator.pipeline import summarize
from opencurator.review import APPROVED, REJECTED, WAITING, approve, approve_all, proposal_summary
from opencurator.store import ReviewStore, RunFiles, read_json

_LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}
_STATIC_ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


def is_loopback_hostname(raw_host: str | None) -> bool:
    """Return True only when ``Host`` addresses localhost."""
    if not raw_host:
        return True
    host = raw_host.strip()
    if host.startswith("["):
        end = host.find("]")
        if end == -1:
            return False
        hostname = host[1:end].lower()
    elif host.count(":") == 1:
        hostname = host.split(":", 1)[0].lower()
    else:
        hostname = host.lower()
    if hostname in _LOCAL_HOSTNAMES:
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def is_loopback_origin(origin: str | None) -> bool:
    """Return True when an ``Origin`` header is absent or points to loopback."""
    if not origin:
        return True
    try:
        parsed = urlparse(origin.strip())
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and is_loopback_hostname(parsed.hostname)


def _load_static_asset(filename: str) -> bytes:
    static_dir = Path(__file__).resolve().parent / "static"
    local_path = static_dir / filename
    if local_path.is_file():
        return local_path.read_bytes()
    return pkg_files("opencurator").joinpath("static").joinpath(filename).read_bytes()


def _applied_count(db_path: Path, run_id: str) -> int:
    if not db_path.is_file():
        return 0
    conn = sqlite3.connect(db_path, timeout=5)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM applied WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return int(row[0]) if row else 0
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def list_runs_payload(workspace: Path) -> list[dict[str, Any]]:
    """Return sorted run summaries present in ``workspace``."""
    runs_dir = workspace / "runs"
    store = ReviewStore(workspace / "state.sqlite")
    run_ids: set[str] = set()
    if runs_dir.is_dir():
        for child in runs_dir.iterdir():
            if child.is_dir():
                try:
                    run_ids.add(validate_id(child.name, "run id"))
                except ConfigError:
                    continue
    rows: list[dict[str, Any]] = []
    for run_id in sorted(run_ids, reverse=True):
        files = RunFiles(workspace, run_id)
        meta = read_json(files.root / "run.json") or {}
        proposals = [proposal_summary(item) for item in files.proposals()]
        summary = summarize(store, run_id)
        waiting = sum(1 for item in proposals if item["status"] == WAITING)
        approved = sum(1 for item in proposals if item["status"] == APPROVED)
        rejected = sum(1 for item in proposals if item["status"] == REJECTED)
        blocked = sum(len(item["blocked"]) for item in proposals)
        raw_items = meta.get("item_ids")
        item_count = len(raw_items) if isinstance(raw_items, list) else len(proposals)
        rows.append(
            {
                "approved": approved,
                "blocked": blocked,
                "created_at": str(meta.get("created_at") or ""),
                "items": item_count,
                "proposals": len(proposals),
                "register_open": int(summary["register_open"]),
                "rejected": rejected,
                "run_id": run_id,
                "waiting": waiting,
                "write_enabled": bool(meta.get("write_enabled", False)),
            }
        )
    return rows


def build_run_payload(
    workspace: Path,
    run_id: str,
    *,
    config_path: Path | None = None,
) -> dict[str, Any]:
    """Assemble full Review Studio data for ``run_id`` without triggering target writes."""
    valid_run = validate_id(run_id, "run id")
    files = RunFiles(workspace, valid_run)
    store = ReviewStore(workspace / "state.sqlite")
    meta = read_json(files.root / "run.json") or {}
    proposals: list[dict[str, Any]] = []
    for raw in files.proposals():
        entry = proposal_summary(raw)
        snap = files.load(entry["item_id"], "snapshot") or {}
        entry["context"] = {
            "attraction": str(snap.get("attraction") or ""),
            "city": str(snap.get("city") or ""),
            "title": str(snap.get("title") or ""),
        }
        written = files.load(entry["item_id"], "written")
        entry["written_status"] = (
            "written"
            if written and written.get("real")
            else ("dry_run" if written and written.get("dry_run") else "")
        )
        proposals.append(entry)
    summary = summarize(store, valid_run)
    waiting = sum(1 for item in proposals if item["status"] == WAITING)
    approved = sum(1 for item in proposals if item["status"] == APPROVED)
    rejected = sum(1 for item in proposals if item["status"] == REJECTED)
    blocked = sum(len(item["blocked"]) for item in proposals)
    cfg_flag = f' --config "{config_path}"' if config_path else ""
    write_cmd = (
        f"opencurator run{cfg_flag} --run-id {valid_run} --stages write,readback,register --write"
    )
    return {
        "counts": {
            "applied": _applied_count(workspace / "state.sqlite", valid_run),
            "approved": approved,
            "blocked": blocked,
            "proposals": len(proposals),
            "register_info": int(summary["register_info"]),
            "register_open": int(summary["register_open"]),
            "rejected": rejected,
            "waiting": waiting,
        },
        "events": store.events(valid_run)[-80:],
        "meta": meta,
        "proposals": proposals,
        "register": store.registrations(valid_run),
        "run_id": valid_run,
        "summary": summary,
        "version": __version__,
        "write_command": write_cmd,
    }


def create_review_server(
    workspace: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8766,
    default_run_id: str = "",
    config_path: Path | None = None,
) -> ThreadingHTTPServer:
    """Create a localhost-only Review Studio HTTP server."""
    if not is_loopback_hostname(host):
        raise ConfigError(
            f"Refusing non-loopback host {host!r}. Review Studio only binds to localhost."
        )

    class ReviewHandler(BaseHTTPRequestHandler):
        def _reject_unless_local(self, *, check_origin: bool = False) -> bool:
            if not is_loopback_hostname(self.headers.get("Host")):
                self._send_json({"error": "Forbidden Host"}, status=HTTPStatus.FORBIDDEN)
                return True
            if check_origin and not is_loopback_origin(self.headers.get("Origin")):
                self._send_json({"error": "Forbidden Origin"}, status=HTTPStatus.FORBIDDEN)
                return True
            return False

        def do_GET(self) -> None:  # noqa: N802
            if self._reject_unless_local(check_origin=False):
                return
            parsed = urlparse(self.path)
            path = parsed.path
            if path in _STATIC_ASSETS:
                filename, content_type = _STATIC_ASSETS[path]
                try:
                    data = _load_static_asset(filename)
                except OSError:
                    self._send_json({"error": "Asset not found"}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_bytes(data, content_type)
                return
            if path == "/api/runs":
                runs = list_runs_payload(workspace)
                try:
                    display_ws = str(workspace.resolve().relative_to(Path.cwd().resolve()))
                except ValueError:
                    display_ws = workspace.name or str(workspace)
                self._send_json(
                    {
                        "default_run_id": default_run_id or (runs[0]["run_id"] if runs else ""),
                        "runs": runs,
                        "version": __version__,
                        "workspace": display_ws or ".",
                    }
                )
                return
            if path == "/api/run":
                qs = parse_qs(parsed.query)
                wanted = (qs.get("run_id") or [default_run_id])[0].strip()
                if not wanted:
                    runs = list_runs_payload(workspace)
                    if not runs:
                        self._send_json(
                            {"error": "No runs found in workspace."}, status=HTTPStatus.NOT_FOUND
                        )
                        return
                    wanted = str(runs[0]["run_id"])
                try:
                    payload = build_run_payload(workspace, wanted, config_path=config_path)
                except OpenCuratorError as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                    return
                self._send_json(payload)
                return
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            if self._reject_unless_local(check_origin=True):
                return
            parsed = urlparse(self.path)
            body = self._read_json()
            if body is None:
                return
            if parsed.path == "/api/approve":
                try:
                    run_id = validate_id(str(body.get("run_id") or ""), "run id")
                    item_id = validate_id(str(body.get("item_id") or ""), "item id")
                    token = body.get("token")
                    if not isinstance(token, str) or not token:
                        raise ConfigError("approval token is required")
                    raw_drops = body.get("drop_fields")
                    drops = [str(x) for x in raw_drops] if isinstance(raw_drops, list) else None
                    updated = approve(
                        RunFiles(workspace, run_id),
                        item_id,
                        token,
                        by="review-ui",
                        reject=bool(body.get("reject")),
                        note=str(body.get("note") or ""),
                        drop_fields=drops,
                    )
                except OpenCuratorError as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                    return
                self._send_json({"proposal": proposal_summary(updated)})
                return
            if parsed.path == "/api/approve-all":
                try:
                    run_id = validate_id(str(body.get("run_id") or ""), "run id")
                    raw_ids = body.get("item_ids")
                    item_ids = [str(x) for x in raw_ids] if isinstance(raw_ids, list) else None
                    done = approve_all(
                        RunFiles(workspace, run_id),
                        by="review-ui",
                        note=str(body.get("note") or ""),
                        item_ids=item_ids,
                    )
                except OpenCuratorError as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                    return
                self._send_json({"approved": done})
                return
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def _read_json(self) -> dict[str, Any] | None:
            raw_len = int(self.headers.get("Content-Length") or "0")
            if raw_len <= 0 or raw_len > 1_000_000:
                self._send_json({"error": "Invalid Content-Length"}, status=HTTPStatus.BAD_REQUEST)
                return None
            raw = self.rfile.read(raw_len)
            try:
                loaded = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json({"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)
                return None
            if not isinstance(loaded, dict):
                self._send_json(
                    {"error": "JSON body must be an object"}, status=HTTPStatus.BAD_REQUEST
                )
                return None
            return loaded

        def _send_bytes(
            self,
            data: bytes,
            content_type: str,
            status: HTTPStatus = HTTPStatus.OK,
        ) -> None:
            self.send_response(int(status))
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _send_json(
            self, payload: Mapping[str, Any], status: HTTPStatus = HTTPStatus.OK
        ) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(raw, "application/json; charset=utf-8", status=status)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            del format, args

    return ThreadingHTTPServer((host, port), ReviewHandler)


def launch_review_ui(
    workspace: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8766,
    default_run_id: str = "",
    config_path: Path | None = None,
    open_browser: bool = True,
) -> int:
    """Serve Review Studio until interrupted."""
    server = create_review_server(
        workspace,
        host=host,
        port=port,
        default_run_id=default_run_id,
        config_path=config_path,
    )
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print(f"OpenCurator Review Studio listening on {url} (review-only; writes stay disabled)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
