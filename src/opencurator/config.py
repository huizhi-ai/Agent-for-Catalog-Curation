"""Layered configuration: packaged defaults, a user file, environment, then --set."""

from __future__ import annotations

import copy
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

import yaml

from opencurator.errors import ConfigError
from opencurator.models import RulePack
from opencurator.packs import load_yaml_text, pack_document, parse_pack

_ROOTS = {
    "adapters",
    "assets",
    "gates",
    "language",
    "limits",
    "llm",
    "pack",
    "review",
    "workspace",
}


@dataclass
class AdapterSettings:
    """Which adapter to construct and the options it accepts."""

    name: str
    options: dict[str, Any]


@dataclass
class LLMSettings:
    """Provider selection. The API key is read later from ``api_key_env``."""

    provider: str
    model: str
    api_url: str
    api_key_env: str
    timeout_sec: float
    temperature: float


@dataclass
class AssetSettings:
    """Optional image search. Absent means the pipeline does not search."""

    provider: str
    query_field: str
    limit: int
    base_url: str
    api_key_env: str
    fixtures: dict[str, list[dict[str, str]]]


@dataclass
class Settings:
    """Resolved runtime settings and the validated rule pack."""

    pack_name: str
    workspace: Path
    max_items: int
    review_required: bool
    language: str
    llm: LLMSettings
    source: AdapterSettings
    target: AdapterSettings
    target_name: str
    gates: tuple[str, ...]
    pack: RulePack
    fixtures: dict[str, dict[str, str]] = field(default_factory=dict)
    assets: AssetSettings | None = None


def default_document() -> dict[str, Any]:
    """Return the packaged default configuration."""
    text = files("opencurator").joinpath("default.yaml").read_text(encoding="utf-8")
    return load_yaml_text(text)


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Merge mappings. Nested mappings combine; other values replace."""
    merged = copy.deepcopy(dict(base))
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(value, dict) and isinstance(current, dict):
            merged[key] = deep_merge(cast(dict[str, Any], current), cast(dict[str, Any], value))
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def parse_set(raw: str) -> tuple[str, Any]:
    """Parse one ``KEY=VALUE`` override. ``VALUE`` is YAML."""
    if "=" not in raw:
        raise ConfigError(f"--set needs KEY=VALUE, got {raw!r}")
    key, value = raw.split("=", 1)
    key = key.strip()
    if not key or key.startswith(".") or key.endswith(".") or ".." in key:
        raise ConfigError(f"Invalid --set key {raw!r}")
    loaded: Any = yaml.safe_load(value) if value.strip() else ""
    return key, loaded


def set_path(document: dict[str, Any], dotted: str, value: Any) -> None:
    """Set a dotted key, creating mappings along the way."""
    cursor = document
    parts = dotted.split(".")
    for part in parts[:-1]:
        nxt = cursor.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cursor[part] = nxt
        cursor = cast(dict[str, Any], nxt)
    cursor[parts[-1]] = value


def _apply_env(document: dict[str, Any]) -> None:
    pack = os.environ.get("OPENCURATOR_PACK", "").strip()
    workspace = os.environ.get("OPENCURATOR_WORKSPACE", "").strip()
    if pack:
        document["pack"] = pack
    if workspace:
        document["workspace"] = workspace


def _fixtures(llm_doc: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    loaded: dict[str, Any] = {}
    path_value = llm_doc.get("fixtures_file")
    if isinstance(path_value, str) and path_value.strip():
        path = Path(path_value)
        if not path.is_absolute():
            path = Path.cwd() / path
        if not path.is_file():
            raise ConfigError(f"Fixture file not found: {path}")
        raw = load_yaml_text(path.read_text(encoding="utf-8"))
        loaded.update(raw)
    inline = llm_doc.get("fixtures") or {}
    if not isinstance(inline, dict):
        raise ConfigError("llm.fixtures must be a mapping")
    loaded = deep_merge(loaded, cast(dict[str, Any], inline))
    clean: dict[str, dict[str, str]] = {}
    for item_id, fields in loaded.items():
        if not isinstance(item_id, str) or not isinstance(fields, dict):
            raise ConfigError("llm fixtures must map item ids to field mappings")
        row: dict[str, str] = {}
        for field_name, field_value in fields.items():
            if not isinstance(field_name, str) or not isinstance(field_value, str):
                raise ConfigError(f"fixture {item_id}.{field_name} must be a string")
            row[field_name] = field_value
        clean[item_id] = row
    return clean


def _adapter(document: Mapping[str, Any], key: str) -> AdapterSettings:
    raw = document.get(key)
    if not isinstance(raw, dict):
        raise ConfigError(f"adapters.{key} must be a mapping")
    row = cast(dict[str, Any], raw)
    name = row.get("name")
    options = row.get("options") or {}
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"adapters.{key}.name must be a string")
    if not isinstance(options, dict):
        raise ConfigError(f"adapters.{key}.options must be a mapping")
    return AdapterSettings(name.strip(), dict(cast(dict[str, Any], options)))


def materialize(
    document: Mapping[str, Any],
    pack_data: Mapping[str, Any],
) -> Settings:
    """Validate resolved documents."""
    unknown = sorted(set(document) - _ROOTS)
    if unknown:
        raise ConfigError("Unknown configuration keys: " + ", ".join(unknown))
    pack_name = document.get("pack")
    workspace = document.get("workspace")
    language = document.get("language", "en")
    if not isinstance(pack_name, str) or not pack_name.strip():
        raise ConfigError("pack must be a string")
    if not isinstance(workspace, str) or not workspace.strip():
        raise ConfigError("workspace must be a string")
    if language not in {"en", "zh"}:
        raise ConfigError("language must be en or zh")
    limits = document.get("limits") or {}
    review = document.get("review") or {}
    llm_doc = document.get("llm") or {}
    adapters = document.get("adapters") or {}
    gates = document.get("gates") or ["rules"]
    if not isinstance(limits, dict) or not isinstance(review, dict):
        raise ConfigError("limits and review must be mappings")
    if not isinstance(llm_doc, dict) or not isinstance(adapters, dict):
        raise ConfigError("llm and adapters must be mappings")
    if not isinstance(gates, list) or not all(isinstance(item, str) and item for item in gates):
        raise ConfigError("gates must be a list of names")
    limit_map = cast(dict[str, Any], limits)
    review_map = cast(dict[str, Any], review)
    llm_map = cast(dict[str, Any], llm_doc)
    adapter_map = cast(dict[str, Any], adapters)
    max_items = limit_map.get("max_items_per_run", 50)
    if not isinstance(max_items, int) or isinstance(max_items, bool) or max_items < 1:
        raise ConfigError("limits.max_items_per_run must be an integer >= 1")
    required = review_map.get("required", True)
    if not isinstance(required, bool):
        raise ConfigError("review.required must be true or false")
    provider = llm_map.get("provider")
    if not isinstance(provider, str) or not provider.strip():
        raise ConfigError("llm.provider must be a string")
    model = llm_map.get("model", "")
    api_url = llm_map.get("api_url", "")
    api_key_env = llm_map.get("api_key_env", "OPENCURATOR_LLM_API_KEY")
    timeout = llm_map.get("timeout_sec", 30)
    temperature = llm_map.get("temperature", 0)
    if (
        not isinstance(model, str)
        or not isinstance(api_url, str)
        or not isinstance(api_key_env, str)
    ):
        raise ConfigError("llm.model, llm.api_url, and llm.api_key_env must be strings")
    if not isinstance(timeout, int | float) or isinstance(timeout, bool) or float(timeout) <= 0:
        raise ConfigError("llm.timeout_sec must be a positive number")
    if not isinstance(temperature, int | float) or isinstance(temperature, bool):
        raise ConfigError("llm.temperature must be a number")
    target_name = adapter_map.get("target_name", "catalog")
    if not isinstance(target_name, str) or not target_name.strip():
        raise ConfigError("adapters.target_name must be a string")
    workspace_path = Path(workspace)
    if not workspace_path.is_absolute():
        workspace_path = Path.cwd() / workspace_path
    return Settings(
        pack_name=pack_name.strip(),
        workspace=workspace_path,
        max_items=max_items,
        review_required=required,
        language=str(language),
        llm=LLMSettings(
            provider=provider.strip(),
            model=model,
            api_url=api_url,
            api_key_env=api_key_env,
            timeout_sec=float(timeout),
            temperature=float(temperature),
        ),
        source=_adapter(adapter_map, "source"),
        target=_adapter(adapter_map, "target"),
        target_name=target_name.strip(),
        gates=tuple(gates),
        pack=parse_pack(pack_data),
        fixtures=_fixtures(llm_map),
        assets=_assets(document.get("assets")),
    )


def _assets(raw: Any) -> AssetSettings | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError("assets must be a mapping.")
    row = cast(dict[str, Any], raw)
    provider = row.get("provider", "mock")
    query_field = row.get("query_field", "title")
    limit = row.get("limit", 3)
    base_url = row.get("base_url", "")
    api_key_env = row.get("api_key_env", "")
    fixtures = row.get("fixtures") or {}
    if not isinstance(provider, str) or not provider.strip():
        raise ConfigError("assets.provider must be a string.")
    if not isinstance(query_field, str) or not query_field.strip():
        raise ConfigError("assets.query_field must be a string.")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ConfigError("assets.limit must be an integer >= 1.")
    if not isinstance(base_url, str) or not isinstance(api_key_env, str):
        raise ConfigError("assets.base_url and assets.api_key_env must be strings.")
    if provider == "stock" and not base_url.strip():
        raise ConfigError(
            "assets.base_url is required for the stock provider. There is no default host."
        )
    if not isinstance(fixtures, dict):
        raise ConfigError("assets.fixtures must be a mapping.")
    clean: dict[str, list[dict[str, str]]] = {}
    for query, rows in fixtures.items():
        if not isinstance(query, str) or not isinstance(rows, list):
            raise ConfigError("assets.fixtures maps a query to a list of assets.")
        parsed: list[dict[str, str]] = []
        for item in rows:
            if not isinstance(item, dict):
                raise ConfigError("each asset fixture must be a mapping.")
            parsed.append({str(key): str(value) for key, value in item.items()})
        clean[query] = parsed
    return AssetSettings(
        provider=provider.strip(),
        query_field=query_field.strip(),
        limit=limit,
        base_url=base_url.strip(),
        api_key_env=api_key_env.strip(),
        fixtures=clean,
    )


def load_settings(
    config_path: Path | None = None,
    sets: Sequence[str] | None = None,
) -> Settings:
    """Load defaults, an optional file, environment, and ``--set`` overrides."""
    document = default_document()
    if config_path is not None:
        if not config_path.is_file():
            raise ConfigError(f"Config file not found: {config_path}")
        document = deep_merge(document, load_yaml_text(config_path.read_text(encoding="utf-8")))
    _apply_env(document)
    pack_sets: list[tuple[str, Any]] = []
    for raw in sets or []:
        key, value = parse_set(raw)
        if key.startswith("pack."):
            pack_sets.append((key[len("pack.") :], value))
        else:
            root = key.split(".", 1)[0]
            if root not in _ROOTS:
                raise ConfigError(f"--set key must start with a known section, got {key}")
            set_path(document, key, value)
    pack_name = document.get("pack")
    if not isinstance(pack_name, str):
        raise ConfigError("pack must be a string")
    pack_data = pack_document(pack_name)
    if pack_sets:
        pack_data = copy.deepcopy(pack_data)
        for key, value in pack_sets:
            set_path(pack_data, key, value)
        version = str(pack_data.get("version", ""))
        pack_data["version"] = f"{version}+local"
    return materialize(document, pack_data)
