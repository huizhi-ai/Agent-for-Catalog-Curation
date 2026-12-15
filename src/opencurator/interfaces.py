"""Protocols for adapters, providers, and gates.

Third-party packages register implementations through entry points. The core
depends only on these methods.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from opencurator.models import Assessment, Completion, RulePack, WriteResult


class SourceAdapter(Protocol):
    """Read a catalog. ``fetch_live`` is the freshness check before a write."""

    def list_ids(self, scope: str | None = None) -> list[str]:
        """Return item ids, optionally filtered by ``scope``."""

    def fetch_snapshot(self, item_id: str) -> dict[str, Any]:
        """Return a copy of the item as the draft baseline."""

    def fetch_live(self, item_id: str) -> dict[str, Any]:
        """Return a copy of the item as it exists now."""


class TargetAdapter(Protocol):
    """Write a catalog. Failures must not be retried by the adapter."""

    def write(self, item_id: str, changes: Mapping[str, str], idem_key: str) -> WriteResult:
        """Apply ``changes`` once."""

    def readback(self, item_id: str, fields: Sequence[str]) -> dict[str, Any]:
        """Return the current values of ``fields``."""

    def restore(self, item_id: str, baseline: Mapping[str, str]) -> WriteResult:
        """Put ``baseline`` values back."""


class LLMProvider(Protocol):
    """Turn a chat request into text. A mock implementation needs no network."""

    def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        params: Mapping[str, Any],
    ) -> Completion:
        """Return the model text and usage counters."""


class Gate(Protocol):
    """Decide which drafted fields may be published."""

    def assess(
        self,
        item: Mapping[str, Any],
        model_fields: Mapping[str, str],
        pack: RulePack,
    ) -> Assessment:
        """Return writable changes plus blocked and informational notes."""
