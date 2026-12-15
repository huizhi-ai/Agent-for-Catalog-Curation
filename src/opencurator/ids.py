"""Identifiers accepted in paths, runs, and catalog rows."""

from __future__ import annotations

import re

from opencurator.errors import ConfigError

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def validate_id(value: str, label: str = "id") -> str:
    """Reject ids that could escape a directory or carry spaces."""
    if not isinstance(value, str) or _ID.fullmatch(value) is None:
        raise ConfigError(f"Invalid {label}: {value!r}")
    return value
