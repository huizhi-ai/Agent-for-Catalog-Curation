"""Entry-point lookup with built-in fallbacks so a checkout runs before install."""

from __future__ import annotations

import importlib
from importlib.metadata import entry_points
from typing import Any

from opencurator.errors import ConfigError

_BUILTINS: dict[str, dict[str, str]] = {
    "opencurator.adapters": {
        "json": "opencurator.adapters.json_catalog:JsonCatalog",
        "csv": "opencurator.adapters.csv_catalog:CsvCatalog",
        "http": "opencurator.adapters.http_catalog:HttpCatalog",
    },
    "opencurator.assets": {
        "mock": "opencurator.assets.mock:MockAssetProvider",
        "stock": "opencurator.assets.stock:StockPhotoProvider",
    },
    "opencurator.llm_providers": {
        "mock": "opencurator.llm.mock:MockProvider",
        "openai": "opencurator.llm.openai_compat:OpenAICompatibleProvider",
    },
    "opencurator.gates": {
        "rules": "opencurator.rules.engine:RuleGate",
    },
    "opencurator.packs": {
        "travel_ticket": "opencurator.packs:travel_ticket_path",
    },
}


def iter_entry_points(group: str) -> list[Any]:
    """Return installed entry points for ``group``."""
    selected = entry_points(group=group)
    return list(selected)


def available(group: str) -> list[str]:
    """Names registered for ``group``, including built-ins."""
    names = set(_BUILTINS.get(group, {}))
    names.update(point.name for point in iter_entry_points(group))
    return sorted(names)


def _import_string(path: str) -> Any:
    module_name, separator, attr = path.partition(":")
    if not separator or not module_name or not attr:
        raise ConfigError(f"Invalid plugin path {path!r}")
    module = importlib.import_module(module_name)
    try:
        return getattr(module, attr)
    except AttributeError as exc:
        raise ConfigError(f"Plugin {path!r} is missing {attr}") from exc


def load_symbol(group: str, name: str) -> Any:
    """Load a plugin class or factory. Installed entry points win over built-ins."""
    for point in iter_entry_points(group):
        if point.name == name:
            return point.load()
    dotted = _BUILTINS.get(group, {}).get(name)
    if dotted:
        return _import_string(dotted)
    known = ", ".join(available(group)) or "(none)"
    raise ConfigError(f"Unknown {group} entry {name!r}. Known: {known}")
