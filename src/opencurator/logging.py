"""Process logging. Secrets are not logged."""

from __future__ import annotations

import logging

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
_CONFIGURED = False


def configure_logging(level: str) -> None:
    """Set the ``opencurator`` logger level. Unknown names raise ``ValueError``."""
    global _CONFIGURED
    name = level.upper()
    if name not in LEVELS:
        raise ValueError(f"log level must be one of {', '.join(LEVELS)}")
    logger = logging.getLogger("opencurator")
    logger.setLevel(getattr(logging, name))
    if not _CONFIGURED:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
        logger.propagate = False
        _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a logger under the ``opencurator`` hierarchy."""
    suffix = name.removeprefix("opencurator.")
    return logging.getLogger(f"opencurator.{suffix}" if suffix else "opencurator")
