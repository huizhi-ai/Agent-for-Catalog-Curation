"""Shared data objects. Rule packs are data; the engine does not hardcode them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass
class FieldSpec:
    """One catalog field declared by a rule pack."""

    name: str
    capability: str
    instructions: str


@dataclass
class PhraseGroup:
    """A named set of equivalent phrases."""

    id: str
    phrases: tuple[str, ...]


@dataclass
class VenueZone:
    """One zone inside a fictional or configured venue group."""

    name: str
    aliases: tuple[str, ...]


@dataclass
class VenueGroup:
    """Zones that must not be mixed inside one listing."""

    name: str
    zones: tuple[VenueZone, ...]


@dataclass
class Toggles:
    """Switches for optional rule families."""

    evidence: bool = True
    cancellation: bool = True
    venue: bool = True
    reseller_strip: bool = True


@dataclass
class RulePack:
    """A versioned, declarative curation pack."""

    name: str
    version: str
    description: str
    fields: tuple[FieldSpec, ...]
    benefits: tuple[PhraseGroup, ...]
    reseller_claims: tuple[str, ...]
    refund_no: tuple[str, ...]
    refund_yes: tuple[str, ...]
    refund_conditions: tuple[str, ...]
    cancel_markers: tuple[PhraseGroup, ...]
    venues: tuple[VenueGroup, ...]
    evidence_min_keep: float
    evidence_min_source_chars: int
    prompts: Mapping[str, str]
    toggles: Toggles
    venue_fields: tuple[str, ...]
    cancellation_field: str

    def field(self, name: str) -> FieldSpec | None:
        """Return the spec for ``name`` or ``None``."""
        for spec in self.fields:
            if spec.name == name:
                return spec
        return None

    def writable(self) -> tuple[str, ...]:
        """Field names the pack allows a target write to change."""
        return tuple(spec.name for spec in self.fields if spec.capability == "write")


@dataclass
class FieldNote:
    """A blocked or informational finding for one field."""

    field: str
    code: str
    reason: str


@dataclass
class Assessment:
    """Result of running a rule pack on one model response."""

    changes: dict[str, str] = field(default_factory=dict)
    blocked: list[FieldNote] = field(default_factory=list)
    info: list[FieldNote] = field(default_factory=list)


@dataclass
class AssetConfig:
    """Settings for an image provider. The API key itself is not stored."""

    base_url: str = ""
    api_key_env: str = ""
    timeout_sec: float = 30.0
    fixtures: dict[str, list[dict[str, str]]] = field(default_factory=dict)


@dataclass
class ProviderConfig:
    """Connection settings for an LLM provider. The key itself is not stored."""

    model: str
    api_url: str
    api_key_env: str
    timeout_sec: float
    temperature: float
    fixtures: dict[str, dict[str, str]]


@dataclass
class Completion:
    """Text returned by an LLM provider plus token accounting."""

    text: str
    usage: dict[str, int]


@dataclass(frozen=True)
class WriteResult:
    """Acknowledgement from a target adapter."""

    ok: bool
    item_id: str
    idem_key: str


@dataclass
class Fault:
    """Test or demo fault injected into an in-memory catalog."""

    op: str
    mode: str
    remaining: int = 1


def note_dicts(notes: list[FieldNote]) -> list[dict[str, str]]:
    """Serialize notes for JSON artifacts."""
    return [{"field": note.field, "code": note.code, "reason": note.reason} for note in notes]


def as_mapping(value: Any) -> dict[str, Any]:
    """Return ``value`` when it is a dict."""
    if isinstance(value, dict):
        return value
    return {}
