"""Command line for opencurator."""

from __future__ import annotations

import argparse
import json
import shutil
import signal
import sys
import threading
from pathlib import Path

from opencurator import __version__
from opencurator.batch import plan_batches
from opencurator.config import load_settings
from opencurator.demo import run_demo
from opencurator.errors import ConfigError, OpenCuratorError
from opencurator.ids import validate_id
from opencurator.interfaces import SourceAdapter
from opencurator.logging import LEVELS, configure_logging
from opencurator.mcp.server import serve
from opencurator.messages import text
from opencurator.packs import bundled_text
from opencurator.pipeline import RunContext, open_endpoints, run, summarize
from opencurator.review import approve, approve_all, format_run_diff
from opencurator.store import ReviewStore, RunFiles, utc_now
from opencurator.ui import launch_review_ui
from opencurator.workers import WorkItem, flatten_plan, run_pool


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return a process status."""
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        configure_logging(args.log_level)
        return int(args.handler(args))
    except (ConfigError, OpenCuratorError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="opencurator", description="Draft, review, and safely write catalog copy."
    )
    parser.add_argument("--version", action="version", version=f"opencurator {__version__}")
    parser.add_argument(
        "--log-level",
        default="WARNING",
        choices=LEVELS,
        help="logging level for the opencurator logger",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    version = sub.add_parser("version", help="print the version")
    version.set_defaults(handler=_cmd_version)

    check = sub.add_parser("check", help="validate configuration, the pack, and adapters")
    _add_config(check)
    check.set_defaults(handler=_cmd_check)

    demo = sub.add_parser("demo", help="run the offline sample, including a stale write skip")
    demo.add_argument(
        "--workdir",
        default=".opencurator/demo",
        help="directory inside the current working directory",
    )
    demo.add_argument("--lang", choices=("en", "zh"), default="en")
    demo.add_argument("--run-id", default="demo")
    demo.set_defaults(handler=_cmd_demo)

    run_parser = sub.add_parser("run", help="run one or more pipeline stages")
    _add_config(run_parser)
    _add_items(run_parser)
    run_parser.add_argument("--run-id", required=True)
    run_parser.add_argument("--stages", default="prerun,draft,propose,write,readback,register")
    run_parser.add_argument(
        "--write", action="store_true", help="publish approved fields; off unless this flag is set"
    )
    run_parser.add_argument(
        "--approve-token", default=None, help="approve a waiting proposal whose fingerprint matches"
    )
    run_parser.add_argument(
        "--allow-bulk", action="store_true", help="allow more items than limits.max_items_per_run"
    )
    run_parser.set_defaults(handler=_cmd_run)

    approve_parser = sub.add_parser("approve", help="approve or reject proposals")
    _add_config(approve_parser)
    approve_parser.add_argument("--run-id", required=True)
    approve_parser.add_argument("--item", default=None)
    approve_parser.add_argument("--token", default=None)
    approve_parser.add_argument("--all", action="store_true")
    approve_parser.add_argument("--reject", action="store_true")
    approve_parser.add_argument("--drop-fields", default="")
    approve_parser.add_argument("--note", default="")
    approve_parser.set_defaults(handler=_cmd_approve)

    status = sub.add_parser("status", help="summarize a run")
    _add_config(status)
    status.add_argument("--run-id", required=True)
    status.set_defaults(handler=_cmd_status)

    restore = sub.add_parser("restore", help="restore fields this run wrote")
    _add_config(restore)
    _add_items(restore)
    restore.add_argument("--run-id", required=True)
    restore.add_argument("--write", action="store_true")
    restore.add_argument("--allow-bulk", action="store_true")
    restore.set_defaults(handler=_cmd_restore)

    plan = sub.add_parser("plan", help="split ids into batches, or execute them in a pool")
    _add_config(plan)
    _add_items(plan)
    plan.add_argument("--batch-size", type=int, default=20)
    plan.add_argument("--shards", type=int, default=2)
    plan.add_argument("--execute", action="store_true", help="run the plan in a worker pool")
    plan.add_argument("--concurrency", type=int, default=2)
    plan.add_argument("--rate", type=float, default=10, help="maximum item starts per second")
    plan.add_argument("--checkpoint", default="", help="JSON file of completed item ids")
    plan.add_argument("--stages", default="prerun,draft,propose")
    plan.add_argument("--run-id", default="plan")
    plan.add_argument("--write", action="store_true")
    plan.add_argument("--allow-bulk", action="store_true")
    plan.set_defaults(handler=_cmd_plan)

    mcp = sub.add_parser("mcp", help="serve the stdio MCP server")
    mcp.set_defaults(handler=_cmd_mcp)

    diff = sub.add_parser("diff", help="display before/after proposal diffs and register rows")
    _add_config(diff)
    diff.add_argument("--run-id", required=True)
    diff.add_argument("--item", default=None, help="show a single item id")
    diff.add_argument("--format", choices=("text", "md", "json"), default="text")
    diff.set_defaults(handler=_cmd_diff)

    init_parser = sub.add_parser("init", help="scaffold a starter opencurator.yaml and catalog")
    init_parser.add_argument("--dir", default=".", help="target directory (default: .)")
    init_parser.add_argument(
        "--force", action="store_true", help="overwrite existing starter files"
    )
    init_parser.set_defaults(handler=_cmd_init)

    mcp_cfg = sub.add_parser("mcp-config", help="print MCP client setup snippets")
    mcp_cfg.add_argument("--json", action="store_true")
    mcp_cfg.set_defaults(handler=_cmd_mcp_config)

    ui_parser = sub.add_parser("ui", help="launch the localhost review-only web UI")
    _add_config(ui_parser)
    ui_parser.add_argument("--run-id", default="", help="initial run id to display")
    ui_parser.add_argument(
        "--host", default="127.0.0.1", help="loopback address (default: 127.0.0.1)"
    )
    ui_parser.add_argument("--port", type=int, default=8766)
    ui_parser.add_argument("--demo", action="store_true", help="run offline demo and preview it")
    ui_parser.add_argument("--workdir", default=".opencurator/demo")
    ui_parser.add_argument("--lang", choices=("en", "zh"), default="en")
    ui_parser.add_argument("--no-open", action="store_true", help="do not auto-open browser")
    ui_parser.set_defaults(handler=_cmd_ui)
    return parser


def _add_config(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config", default=None, help="YAML file layered on top of packaged defaults"
    )
    parser.add_argument(
        "--set", dest="sets", action="append", default=[], help="dotted KEY=VALUE override"
    )


def _add_items(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--ids", default=None, help="comma-separated item ids")
    parser.add_argument("--ids-file", default=None, help="one item id per line")
    parser.add_argument("--scope", default=None, help="adapter scope, for example city:NAME")


def _cmd_version(_args: argparse.Namespace) -> int:
    print(f"opencurator {__version__}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    settings = load_settings(_config_path(args), args.sets)
    source, target, llm, gate, _store = open_endpoints(settings)
    count = len(source.list_ids(None))
    print(
        json.dumps(
            {
                "adapters": {"source": settings.source.name, "target": settings.target.name},
                "gate": settings.gates[0],
                "items": count,
                "llm": settings.llm.provider,
                "ok": True,
                "pack": settings.pack.name,
                "pack_version": settings.pack.version,
                "provider_type": type(llm).__name__,
                "target_type": type(target).__name__,
                "gate_type": type(gate).__name__,
            },
            sort_keys=True,
        )
    )
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    result = run_demo(Path(args.workdir), language=args.lang, run_id=args.run_id)
    lang = args.lang
    print(f"OpenCurator demo ({result.run_id})")
    print(f"workdir: {result.workdir}")
    for item_id, outcome in result.outcomes.items():
        label = (
            text(outcome, lang)
            if outcome in {"stale_snapshot", "unchanged", "dry_run"}
            else outcome
        )
        print(f"{item_id}: {label}")
    print(f"written: {result.written}")
    print(f"stale: {', '.join(result.stale) if result.stale else '-'}")
    print(f"idempotent_skips: {result.idempotent_skips}")
    if result.failures:
        print("demo checks failed:", file=sys.stderr)
        for failure in result.failures:
            print(f"- {failure}", file=sys.stderr)
        return 1
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    ctx = _context(args, write_enabled=bool(args.write), approve_token=args.approve_token)
    stages = [part.strip() for part in str(args.stages).split(",") if part.strip()]
    run(ctx, stages)
    summary = summarize(ctx.store, ctx.run_id)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    errors = 0
    for counts in summary["stages"].values():
        errors += int(counts.get("error", 0))
    return 1 if errors else 0


def _cmd_approve(args: argparse.Namespace) -> int:
    settings = load_settings(_config_path(args), args.sets)
    files = RunFiles(settings.workspace, validate_id(args.run_id, "run id"))
    drops = [part.strip() for part in str(args.drop_fields).split(",") if part.strip()]
    if args.all:
        done = approve_all(files, note=args.note, drop_fields=drops)
        print(json.dumps({"approved": done}, sort_keys=True))
        return 0
    if not args.item or not args.token:
        raise ConfigError("approve requires --item and --token, or --all")
    proposal = approve(
        files,
        validate_id(args.item, "item id"),
        args.token,
        reject=bool(args.reject),
        note=args.note,
        drop_fields=drops,
    )
    print(
        json.dumps(
            {
                "approval_token": proposal.get("approval_token"),
                "item_id": proposal.get("item_id"),
                "status": proposal.get("status"),
            },
            sort_keys=True,
        )
    )
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    settings = load_settings(_config_path(args), args.sets)
    run_id = validate_id(args.run_id, "run id")
    store = ReviewStore(settings.workspace / "state.sqlite")
    print(json.dumps(summarize(store, run_id), ensure_ascii=False, sort_keys=True))
    return 0


def _cmd_restore(args: argparse.Namespace) -> int:
    ctx = _context(args, write_enabled=bool(args.write), approve_token=None)
    run(ctx, ["restore"])
    print(json.dumps(summarize(ctx.store, ctx.run_id), sort_keys=True))
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    ids = _raw_ids(args)
    if not ids:
        raise ConfigError("plan requires --ids or --ids-file")
    planned = plan_batches(ids, args.batch_size, args.shards)
    if not args.execute:
        print(json.dumps({"batches": planned}, sort_keys=True))
        return 0
    settings = load_settings(_config_path(args), args.sets)
    if len(ids) > settings.max_items and not args.allow_bulk:
        raise ConfigError(
            f"Refusing to run {len(ids)} items; limit is {settings.max_items}. "
            "Pass --allow-bulk to raise it."
        )
    source, target, llm, gate, store = open_endpoints(settings)
    run_id = validate_id(args.run_id, "run id")
    files = RunFiles(settings.workspace, run_id)
    stages = [part.strip() for part in str(args.stages).split(",") if part.strip()]
    files.save_run(
        {
            "created_at": utc_now(),
            "item_ids": ids,
            "run_id": run_id,
            "stages": stages,
            "write_enabled": bool(args.write),
        }
    )
    stop = threading.Event()

    def _stop(_signum: int, _frame: object) -> None:
        stop.set()

    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, _stop)
    checkpoint = (
        Path(args.checkpoint)
        if args.checkpoint
        else settings.workspace / f"{run_id}.checkpoint.json"
    )

    def work(item: WorkItem) -> None:
        item_id = item.item_id
        child = RunContext(
            run_id=run_id,
            settings=settings,
            source=source,
            target=target,
            llm=llm,
            gate=gate,
            store=store,
            files=files,
            item_ids=[item_id],
            write_enabled=bool(args.write),
        )
        run(child, stages, record_run=False)

    try:
        result = run_pool(
            flatten_plan(planned),
            work,
            concurrency=args.concurrency,
            rate_per_second=args.rate,
            checkpoint_path=checkpoint,
            stop=stop,
        )
    finally:
        signal.signal(signal.SIGINT, previous)
    print(
        json.dumps(
            {
                "completed": result.completed,
                "failed": result.failed,
                "skipped": result.skipped,
                "stopped": result.stopped,
            },
            sort_keys=True,
        )
    )
    return 1 if result.failed else 0


def _cmd_mcp(_args: argparse.Namespace) -> int:
    serve()
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    settings = load_settings(_config_path(args), args.sets)
    run_id = validate_id(args.run_id, "run id")
    item_id = validate_id(args.item, "item id") if args.item else None
    files = RunFiles(settings.workspace, run_id)
    store = ReviewStore(settings.workspace / "state.sqlite")
    print(format_run_diff(files, store, item_id=item_id, fmt=str(args.format)))
    return 0


def _cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    catalog_path = root / "catalog.json"
    config_path = root / "opencurator.yaml"
    if not args.force and (catalog_path.exists() or config_path.exists()):
        raise ConfigError(
            "Starter files already exist. Pass --force to overwrite "
            "opencurator.yaml and catalog.json."
        )
    catalog_path.write_text(bundled_text("attractions.json"), encoding="utf-8")
    config_path.write_text(
        "\n".join(
            [
                "pack: travel_ticket",
                "workspace: .opencurator",
                "language: en",
                "limits:",
                "  max_items_per_run: 50",
                "review:",
                "  required: true",
                "llm:",
                "  provider: mock",
                '  model: ""',
                '  api_url: ""',
                "  api_key_env: OPENCURATOR_LLM_API_KEY",
                "adapters:",
                "  target_name: local",
                "  source:",
                "    name: json",
                "    options:",
                "      path: catalog.json",
                "  target:",
                "    name: json",
                "    options:",
                "      path: catalog.json",
                "gates:",
                "  - rules",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "catalog": str(catalog_path),
                "config": str(config_path),
                "next": (
                    f"opencurator run --config {config_path} --run-id local-1 "
                    "--stages prerun,draft,propose"
                ),
            },
            sort_keys=True,
        )
    )
    return 0


def _mcp_command_spec() -> tuple[str, list[str]]:
    exe = shutil.which("opencurator")
    if exe:
        return exe, ["mcp"]
    return sys.executable, ["-m", "opencurator", "mcp"]


def _cmd_mcp_config(args: argparse.Namespace) -> int:
    command, cmd_args = _mcp_command_spec()
    payload = {
        "claude_code": f"claude mcp add opencurator -- {command} {' '.join(cmd_args)}",
        "codex_cli": f"codex mcp add opencurator -- {command} {' '.join(cmd_args)}",
        "mcpServers": {
            "opencurator": {
                "command": command,
                "args": cmd_args,
            }
        },
    }
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(f"Claude Code: {payload['claude_code']}")
        print(f"Codex CLI:   {payload['codex_cli']}")
        print("JSON snippet (Cursor / Claude Desktop / Antigravity):")
        print(json.dumps({"mcpServers": payload["mcpServers"]}, indent=2))
    return 0


def _cmd_ui(args: argparse.Namespace) -> int:
    cfg_path = _config_path(args)
    if args.demo:
        workdir = Path(args.workdir)
        result = run_demo(workdir, language=args.lang, run_id="demo")
        workspace = result.workdir
        pending_cat = workspace / "pending_catalog.json"
        pending_cat.write_text(bundled_text("attractions.json"), encoding="utf-8")
        pending_cfg = load_settings(
            workspace / "demo.yaml",
            [
                f"adapters.source.options.path={pending_cat.as_posix()}",
                f"adapters.target.options.path={pending_cat.as_posix()}",
            ],
        )
        src, tgt, llm, gate, store = open_endpoints(pending_cfg)
        ctx = RunContext(
            run_id="review-queue",
            settings=pending_cfg,
            source=src,
            target=tgt,
            llm=llm,
            gate=gate,
            store=store,
            files=RunFiles(workspace, "review-queue"),
            item_ids=src.list_ids(None),
            write_enabled=False,
        )
        run(ctx, ["prerun", "draft", "propose", "register"])
        default_run = args.run_id or "review-queue"
    else:
        settings = load_settings(cfg_path, args.sets)
        workspace = settings.workspace
        default_run = args.run_id
    return launch_review_ui(
        workspace,
        host=str(args.host),
        port=int(args.port),
        default_run_id=default_run,
        config_path=cfg_path,
        open_browser=not args.no_open,
    )


def _context(
    args: argparse.Namespace, *, write_enabled: bool, approve_token: str | None
) -> RunContext:
    settings = load_settings(_config_path(args), args.sets)
    source, target, llm, gate, store = open_endpoints(settings)
    item_ids = _selected_ids(args, source, settings.max_items)
    return RunContext(
        run_id=validate_id(args.run_id, "run id"),
        settings=settings,
        source=source,
        target=target,
        llm=llm,
        gate=gate,
        store=store,
        files=RunFiles(settings.workspace, validate_id(args.run_id, "run id")),
        item_ids=item_ids,
        write_enabled=write_enabled,
        approve_token=approve_token,
    )


def _selected_ids(args: argparse.Namespace, source: SourceAdapter, max_items: int) -> list[str]:
    chosen = _raw_ids(args)
    if not chosen:
        chosen = list(source.list_ids(args.scope))
    clean: list[str] = []
    seen: set[str] = set()
    for item_id in chosen:
        validate_id(item_id, "item id")
        if item_id not in seen:
            seen.add(item_id)
            clean.append(item_id)
    allow_bulk = bool(getattr(args, "allow_bulk", False))
    if len(clean) > max_items and not allow_bulk:
        raise ConfigError(
            f"Refusing to run {len(clean)} items; limit is {max_items}. "
            "Pass --allow-bulk to raise it."
        )
    if not clean:
        raise ConfigError("No items selected")
    return clean


def _raw_ids(args: argparse.Namespace) -> list[str]:
    chosen: list[str] = []
    if getattr(args, "ids", None):
        chosen.extend(part.strip() for part in str(args.ids).split(",") if part.strip())
    ids_file = getattr(args, "ids_file", None)
    if ids_file:
        for line in Path(ids_file).read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                chosen.append(stripped)
    return chosen


def _config_path(args: argparse.Namespace) -> Path | None:
    if args.config:
        return Path(args.config)
    return None
