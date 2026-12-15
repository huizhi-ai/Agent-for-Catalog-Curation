"""Deterministic batch planning. Workers are intentionally not started here."""

from __future__ import annotations

from collections.abc import Sequence

from opencurator.errors import ConfigError
from opencurator.ids import validate_id


def plan_batches(ids: Sequence[str], batch_size: int, shards: int) -> list[list[list[str]]]:
    """Split sorted unique ids into batches and round-robin shards.

    The result is ``[batch][shard][item_id]``. Empty shards are omitted.
    Scheduling is deterministic and does not call a model.
    """
    if batch_size < 1 or shards < 1:
        raise ConfigError("batch size and shard count must be integers >= 1")
    ordered = sorted({validate_id(item_id, "item id") for item_id in ids})
    batches = [ordered[index : index + batch_size] for index in range(0, len(ordered), batch_size)]
    planned: list[list[list[str]]] = []
    for batch in batches:
        buckets: list[list[str]] = [[] for _ in range(shards)]
        for index, item_id in enumerate(batch):
            buckets[index % shards].append(item_id)
        planned.append([bucket for bucket in buckets if bucket])
    return planned
