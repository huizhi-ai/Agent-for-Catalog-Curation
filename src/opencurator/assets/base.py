"""Image asset metadata. The bytes stay with the provider."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Asset:
    """One image candidate plus the license text a publisher must keep."""

    asset_id: str
    url: str
    license_name: str
    attribution: str
    creator: str

    def to_dict(self) -> dict[str, str]:
        """Return JSON-ready metadata."""
        return asdict(self)
