"""Content fingerprints used for approval and idempotency.

These fingerprints identify a payload. They are not credentials.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any


def canonical(value: Any) -> str:
    """Serialize ``value`` to a stable JSON string."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any, length: int = 16) -> str:
    """Return the leading hex characters of the SHA-256 of ``value``."""
    raw = hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()
    return raw[:length]


def idem_key(target: str, item_id: str, field: str, value: str) -> str:
    """Build a permanent idempotency key for one field write."""
    return f"{target}:{item_id}:{field}:{digest(value)}"


def approval_token(changes: Sequence[tuple[str, str]] | Mapping[str, str]) -> str:
    """Fingerprint the approved field values.

    The token changes when a new value changes. Field order does not matter.
    """
    if isinstance(changes, Mapping):
        pairs = sorted((str(key), str(value)) for key, value in changes.items())
    else:
        pairs = sorted((str(field), str(value)) for field, value in changes)
    body = [{"field": field, "new": value} for field, value in pairs]
    return digest(body)
