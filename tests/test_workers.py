"""Worker pool: concurrency, rate limit, checkpoint, and stop."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from opencurator.errors import ConfigError
from opencurator.workers import WorkItem, flatten_plan, run_pool


def test_flatten_plan() -> None:
    items = flatten_plan([[["a", "c"], ["b"]]])
    assert [(item.item_id, item.batch, item.shard) for item in items] == [
        ("a", 0, 0),
        ("c", 0, 0),
        ("b", 0, 1),
    ]


def test_pool_overlaps_and_checkpoints(tmp_path: Path) -> None:
    current = 0
    peak = 0
    lock = threading.Lock()

    def work(_item: WorkItem) -> None:
        nonlocal current, peak
        with lock:
            current += 1
            peak = max(peak, current)
        time.sleep(0.05)
        with lock:
            current -= 1

    items = [WorkItem(f"at-{index}", 0, index) for index in range(4)]
    path = tmp_path / "checkpoint.json"
    result = run_pool(items, work, concurrency=4, rate_per_second=100, checkpoint_path=path)
    assert peak >= 2
    assert sorted(result.completed) == ["at-0", "at-1", "at-2", "at-3"]
    again = run_pool(items, work, concurrency=2, rate_per_second=100, checkpoint_path=path)
    assert again.completed == []


def test_rate_limit_spaces_starts(tmp_path: Path) -> None:
    start = time.monotonic()
    run_pool(
        [WorkItem("at-1", 0, 0), WorkItem("at-2", 0, 0)],
        lambda _item: None,
        concurrency=1,
        rate_per_second=5,
        checkpoint_path=tmp_path / "checkpoint.json",
    )
    assert time.monotonic() - start >= 0.15


def test_stop_skips_work_that_has_not_started(tmp_path: Path) -> None:
    stop = threading.Event()
    stop.set()
    result = run_pool(
        [WorkItem("at-1", 0, 0)],
        lambda _item: None,
        concurrency=1,
        rate_per_second=100,
        checkpoint_path=tmp_path / "checkpoint.json",
        stop=stop,
    )
    assert result.skipped == ["at-1"]
    assert result.stopped is True
    assert result.completed == []


def test_worker_failure_is_recorded(tmp_path: Path) -> None:
    def work(item: WorkItem) -> None:
        if item.item_id == "at-2":
            raise RuntimeError("boom")

    result = run_pool(
        [WorkItem("at-1", 0, 0), WorkItem("at-2", 0, 0)],
        work,
        concurrency=2,
        rate_per_second=100,
        checkpoint_path=tmp_path / "checkpoint.json",
    )
    assert result.completed == ["at-1"] or set(result.completed) == {"at-1"}
    assert "at-2" in result.failed
    assert "boom" in result.failed["at-2"]


def test_pool_rejects_bad_limits(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        run_pool(
            [],
            lambda _item: None,
            concurrency=0,
            rate_per_second=1,
            checkpoint_path=tmp_path / "c.json",
        )
    with pytest.raises(ConfigError):
        run_pool(
            [],
            lambda _item: None,
            concurrency=1,
            rate_per_second=0,
            checkpoint_path=tmp_path / "c.json",
        )
