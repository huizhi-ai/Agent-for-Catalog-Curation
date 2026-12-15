"""Public exceptions and redacted error text."""

from __future__ import annotations

import re

_ASSIGNED_SECRET = re.compile(
    r"(?i)\b(api[_-]?key|passwd|password|secret|authorization)\b\s*[:=]\s*\S+"
)
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}")


class OpenCuratorError(Exception):
    """Base error for expected failures."""


class ConfigError(OpenCuratorError):
    """Configuration, pack, or plugin setup is invalid."""


class AdapterError(OpenCuratorError):
    """A source or target adapter could not complete an operation."""


class ReviewError(OpenCuratorError):
    """A human-review action was rejected."""


class ProviderError(OpenCuratorError):
    """An LLM provider failed without writing."""


def public_error(exc: BaseException) -> str:
    """Return a short error string safe to store in the run log."""
    text = _ASSIGNED_SECRET.sub(lambda match: f"{match.group(1)}=[redacted]", str(exc))
    text = _BEARER.sub("Bearer [redacted]", text)
    text = " ".join(text.split())
    return f"{type(exc).__name__}: {text[:180]}"
