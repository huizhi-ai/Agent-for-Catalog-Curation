"""Load rule packs from YAML. Lists and prompts stay in the pack, not in code."""

from __future__ import annotations

from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

import yaml

from opencurator.errors import ConfigError
from opencurator.models import FieldSpec, PhraseGroup, RulePack, Toggles, VenueGroup, VenueZone

_CAPABILITIES = {"write", "register_only", "unsupported"}


def travel_ticket_path() -> str:
    """Return the bundled travel-ticket pack path for entry-point registration."""
    return str(files("opencurator.bundled").joinpath("travel_ticket.yaml"))


def load_yaml_text(text: str) -> dict[str, Any]:
    """Parse a YAML mapping."""
    loaded = yaml.safe_load(text)
    if not isinstance(loaded, dict):
        raise ConfigError("YAML root must be a mapping")
    return cast(dict[str, Any], loaded)


def load_yaml_file(path: Path) -> dict[str, Any]:
    """Read a UTF-8 YAML file."""
    if not path.is_file():
        raise ConfigError(f"File not found: {path}")
    return load_yaml_text(path.read_text(encoding="utf-8"))


def bundled_text(name: str) -> str:
    """Read a file shipped inside the package."""
    resource = files("opencurator.bundled").joinpath(name)
    if not resource.is_file():
        raise ConfigError(f"Bundled file not found: {name}")
    return resource.read_text(encoding="utf-8")


def _mapping(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise ConfigError(f"{key} must be a mapping")
    return cast(dict[str, Any], value)


def _string_list(value: Any, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{label} must be a list of strings")
    return tuple(item.strip() for item in value if item.strip())


def _phrase_groups(value: Any, label: str) -> tuple[PhraseGroup, ...]:
    if not isinstance(value, list):
        raise ConfigError(f"{label} must be a list")
    groups: list[PhraseGroup] = []
    for index, raw in enumerate(value):
        if not isinstance(raw, dict):
            raise ConfigError(f"{label}[{index}] must be a mapping")
        row = cast(dict[str, Any], raw)
        ident = row.get("id")
        if not isinstance(ident, str) or not ident.strip():
            raise ConfigError(f"{label}[{index}].id must be a string")
        groups.append(
            PhraseGroup(
                ident.strip(), _string_list(row.get("phrases"), f"{label}[{index}].phrases")
            )
        )
    return tuple(groups)


def _bool(value: Any, label: str, default: bool) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ConfigError(f"{label} must be true or false")
    return value


def parse_pack(data: Mapping[str, Any]) -> RulePack:
    """Validate a pack document and return a :class:`RulePack`."""
    name = data.get("name")
    version = data.get("version")
    description = data.get("description")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("pack.name must be a string")
    if not isinstance(version, str) or not version.strip():
        raise ConfigError("pack.version must be a string")
    if not isinstance(description, str):
        raise ConfigError("pack.description must be a string")
    raw_fields = data.get("fields")
    if not isinstance(raw_fields, list) or not raw_fields:
        raise ConfigError("pack.fields must be a non-empty list")
    fields: list[FieldSpec] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_fields):
        if not isinstance(raw, dict):
            raise ConfigError(f"fields[{index}] must be a mapping")
        row = cast(dict[str, Any], raw)
        field_name = row.get("name")
        capability = row.get("capability")
        instructions = row.get("instructions", "")
        if not isinstance(field_name, str) or not field_name.strip():
            raise ConfigError(f"fields[{index}].name must be a string")
        if field_name in seen:
            raise ConfigError(f"duplicate field {field_name}")
        seen.add(field_name)
        if capability not in _CAPABILITIES:
            raise ConfigError(f"fields[{index}].capability must be one of {sorted(_CAPABILITIES)}")
        if not isinstance(instructions, str):
            raise ConfigError(f"fields[{index}].instructions must be a string")
        fields.append(FieldSpec(field_name.strip(), str(capability), instructions.strip()))
    lexicon = _mapping(data, "lexicon")
    limits = _mapping(data, "limits")
    prompts = _mapping(data, "prompts")
    system = prompts.get("system")
    user = prompts.get("user")
    if not isinstance(system, str) or not system.strip():
        raise ConfigError("prompts.system must be a string")
    if not isinstance(user, str) or "{payload}" not in user:
        raise ConfigError("prompts.user must be a string containing {payload}")
    keep = limits.get("evidence_min_keep")
    min_chars = limits.get("evidence_min_source_chars")
    if not isinstance(keep, int | float) or isinstance(keep, bool) or not 0 < float(keep) <= 1:
        raise ConfigError("limits.evidence_min_keep must be a number between 0 and 1")
    if not isinstance(min_chars, int) or isinstance(min_chars, bool) or min_chars < 0:
        raise ConfigError("limits.evidence_min_source_chars must be an integer >= 0")
    toggles_raw = data.get("toggles") or {}
    if not isinstance(toggles_raw, dict):
        raise ConfigError("toggles must be a mapping")
    toggle_map = cast(dict[str, Any], toggles_raw)
    venues_raw = data.get("venues", [])
    if not isinstance(venues_raw, list):
        raise ConfigError("venues must be a list")
    venues: list[VenueGroup] = []
    for index, raw in enumerate(venues_raw):
        if not isinstance(raw, dict):
            raise ConfigError(f"venues[{index}] must be a mapping")
        row = cast(dict[str, Any], raw)
        group_name = row.get("name")
        if not isinstance(group_name, str) or not group_name.strip():
            raise ConfigError(f"venues[{index}].name must be a string")
        zones_raw = row.get("zones")
        if not isinstance(zones_raw, list) or not zones_raw:
            raise ConfigError(f"venues[{index}].zones must be a non-empty list")
        zones: list[VenueZone] = []
        for zone_index, zone_raw in enumerate(zones_raw):
            if not isinstance(zone_raw, dict):
                raise ConfigError(f"venues[{index}].zones[{zone_index}] must be a mapping")
            zone_row = cast(dict[str, Any], zone_raw)
            zone_name = zone_row.get("name")
            if not isinstance(zone_name, str) or not zone_name.strip():
                raise ConfigError(f"venues[{index}].zones[{zone_index}].name must be a string")
            aliases = _string_list(
                zone_row.get("aliases", []),
                f"venues[{index}].zones[{zone_index}].aliases",
            )
            zones.append(VenueZone(zone_name.strip(), aliases))
        venues.append(VenueGroup(group_name.strip(), tuple(zones)))
    venue_fields = _string_list(data.get("venue_fields", []), "venue_fields")
    cancellation_field = data.get("cancellation_field")
    if not isinstance(cancellation_field, str) or cancellation_field not in seen:
        raise ConfigError("cancellation_field must name a field in this pack")
    for venue_field in venue_fields:
        if venue_field not in seen:
            raise ConfigError(f"venue_fields entry {venue_field} is not a pack field")
    return RulePack(
        name=name.strip(),
        version=version.strip(),
        description=description.strip(),
        fields=tuple(fields),
        benefits=_phrase_groups(lexicon.get("benefits", []), "lexicon.benefits"),
        reseller_claims=_string_list(lexicon.get("reseller_claims", []), "lexicon.reseller_claims"),
        refund_no=_string_list(lexicon.get("refund_no", []), "lexicon.refund_no"),
        refund_yes=_string_list(lexicon.get("refund_yes", []), "lexicon.refund_yes"),
        refund_conditions=_string_list(
            lexicon.get("refund_conditions", []), "lexicon.refund_conditions"
        ),
        cancel_markers=_phrase_groups(lexicon.get("cancel_markers", []), "lexicon.cancel_markers"),
        venues=tuple(venues),
        evidence_min_keep=float(keep),
        evidence_min_source_chars=int(min_chars),
        prompts={"system": system.strip(), "user": user},
        toggles=Toggles(
            evidence=_bool(toggle_map.get("evidence"), "toggles.evidence", True),
            cancellation=_bool(toggle_map.get("cancellation"), "toggles.cancellation", True),
            venue=_bool(toggle_map.get("venue"), "toggles.venue", True),
            reseller_strip=_bool(toggle_map.get("reseller_strip"), "toggles.reseller_strip", True),
        ),
        venue_fields=venue_fields,
        cancellation_field=cancellation_field,
    )


def pack_document(name_or_path: str) -> dict[str, Any]:
    """Load the raw pack mapping from a path, an entry point, or the bundle."""
    candidate = Path(name_or_path)
    if candidate.suffix in {".yaml", ".yml"} or "/" in name_or_path or candidate.is_file():
        return load_yaml_file(candidate if candidate.is_absolute() else Path.cwd() / candidate)
    from opencurator.registry import load_symbol

    try:
        located = load_symbol("opencurator.packs", name_or_path)
    except ConfigError:
        located = None
    if callable(located):
        return load_yaml_file(Path(str(located())))
    resource = files("opencurator.bundled").joinpath(f"{name_or_path}.yaml")
    if resource.is_file():
        return load_yaml_text(resource.read_text(encoding="utf-8"))
    raise ConfigError(f"Unknown rule pack {name_or_path!r}")


def load_pack(name_or_path: str) -> RulePack:
    """Load and validate a rule pack."""
    return parse_pack(pack_document(name_or_path))
