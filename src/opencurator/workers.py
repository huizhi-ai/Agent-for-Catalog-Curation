"""A small worker pool for planned batches.

The pool limits concurrency, spaces out starts, records a checkpoint, and
stops accepting new items when asked. A running item is allowed to finish.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from opencurator.errors import ConfigError, public_error
from opencurator.store import read_json, write_json


@dataclass(frozen=True)
class WorkItem:
    """One planned item."""

    item_id: str
    batch: int
    shard: int


@dataclass
class PoolResult:
    """What the pool finished, skipped, or left for a later resume."""

    completed: list[str]
    failed: dict[str, str]
    skipped: list[str]
    stopped: bool


class RateLimiter:
    """Space out acquisitions so starts stay under ``per_second``."""

    def __init__(self, per_second: float) -> None:
        if per_second <= 0:
            raise ConfigError("rate must be a positive number of starts per second")
        self._interval = 1.0 / per_second
        self._lock = threading.Lock()
        self._next = 0.0

    def acquire(self) -> None:
        """Block until the next start slot."""
        with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next - now)
            self._next = max(now, self._next) + self._interval
        if delay:
            time.sleep(delay)


def flatten_plan(planned: Sequence[Sequence[Sequence[str]]]) -> list[WorkItem]:
    """Turn ``plan_batches`` output into work items."""
    items: list[WorkItem] = []
    for batch_index, batch in enumerate(planned):
        for shard_index, shard in enumerate(batch):
            for item_id in shard:
                items.append(WorkItem(item_id, batch_index, shard_index))
    return items


def load_completed(path: Path) -> set[str]:
    """Read completed ids from a checkpoint file."""
    payload = read_json(path)
    if not payload:
        return set()
    raw = payload.get("completed")
    if not isinstance(raw, list):
        return set()
    return {str(item) for item in raw}


def run_pool(
    items: Sequence[WorkItem],
    worker: Callable[[WorkItem], None],
    *,
    concurrency: int,
    rate_per_second: float,
    checkpoint_path: Path,
    stop: threading.Event | None = None,
) -> PoolResult:
    """Run ``worker`` over items that are not already in the checkpoint."""
    if concurrency < 1:
        raise ConfigError("concurrency must be an integer >= 1")
    stop = stop or threading.Event()
    limiter = RateLimiter(rate_per_second)
    done = load_completed(checkpoint_path)
    pending = [item for item in items if item.item_id not in done]
    completed: list[str] = []
    failed: dict[str, str] = {}
    skipped: list[str] = []
    lock = threading.Lock()

    def persist() -> None:
        write_json(checkpoint_path, {"completed": sorted(done)})

    def run_one(item: WorkItem) -> None:
        if stop.is_set():
            with lock:
                skipped.append(item.item_id)
            return
        limiter.acquire()
        if stop.is_set():
            with lock:
                skipped.append(item.item_id)
            return
        try:
            worker(item)
        except Exception as exc:
            with lock:
                failed[item.item_id] = public_error(exc)
            return
        with lock:
            done.add(item.item_id)
            completed.append(item.item_id)
            persist()

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(run_one, item) for item in pending]
        for future in futures:
            future.result()
    return PoolResult(
        completed=completed,
        failed=failed,
        skipped=skipped,
        stopped=stop.is_set(),
    )
