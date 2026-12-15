"""Shared fixtures. Tests stay offline."""

from __future__ import annotations

import os
import urllib.request
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("network is disabled in tests")

    monkeypatch.setattr(urllib.request, "urlopen", blocked)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for key in list(os.environ):
        if key.startswith("OPENCURATOR"):
            monkeypatch.delenv(key, raising=False)
    yield
