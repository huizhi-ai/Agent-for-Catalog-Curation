"""Offline provider. It echoes source fields unless a fixture overrides one."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from opencurator.errors import ProviderError
from opencurator.models import Completion, ProviderConfig
from opencurator.textutil import as_text


class MockProvider:
    """Deterministic provider for demos and tests. It does not open a socket."""

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        params: Mapping[str, Any],
    ) -> Completion:
        """Return JSON fields, applying configured fixtures for the item."""
        item_id, fields = _source_fields(messages, params)
        overrides = self.config.fixtures.get(item_id, {})
        output = dict(fields)
        for key, value in overrides.items():
            output[key] = value
        text = json.dumps(output, ensure_ascii=False, sort_keys=True)
        return Completion(text=text, usage={"completion_tokens": 0, "prompt_tokens": 0})


def _source_fields(
    messages: Sequence[Mapping[str, str]],
    params: Mapping[str, Any],
) -> tuple[str, dict[str, str]]:
    item_id = str(params.get("item_id") or "")
    raw = params.get("source_fields")
    if isinstance(raw, dict):
        fields = {str(key): as_text(value) for key, value in raw.items()}
        if not item_id:
            item_id = str(params.get("item") or "")
        return item_id, fields
    for message in reversed(list(messages)):
        content = str(message.get("content") or "")
        marker = "INPUT_JSON:\n"
        index = content.rfind(marker)
        if index < 0:
            continue
        try:
            payload, _end = json.JSONDecoder().raw_decode(content[index + len(marker) :])
        except json.JSONDecodeError as exc:
            raise ProviderError("Mock provider could not read INPUT_JSON") from exc
        if not isinstance(payload, dict):
            continue
        found_id = str(payload.get("item_id") or item_id)
        source = payload.get("fields")
        if isinstance(source, dict):
            return found_id, {str(key): as_text(value) for key, value in source.items()}
    raise ProviderError("Mock provider could not find source fields")
