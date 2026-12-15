"""OpenAI-compatible chat provider. The endpoint and key name come from configuration."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlparse

from opencurator.errors import ConfigError, ProviderError
from opencurator.models import Completion, ProviderConfig


class OpenAICompatibleProvider:
    """POST a chat-completions request. No host is built in."""

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        params: Mapping[str, Any],
    ) -> Completion:
        """Call the configured endpoint once."""
        del params
        url = self.config.api_url.strip()
        if not self.config.model.strip():
            raise ConfigError("llm.model is required for the openai provider")
        _validate_url(url)
        key = os.environ.get(self.config.api_key_env, "").strip()
        if not key:
            raise ConfigError(f"Set {self.config.api_key_env} to use the openai provider")
        body = {
            "messages": [dict(message) for message in messages],
            "model": self.config.model,
            "temperature": self.config.temperature,
        }
        encoded = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(  # noqa: S310
            url,
            data=encoded,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "User-Agent": "opencurator",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_sec) as response:  # noqa: S310
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"LLM request failed with HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError):
            raise ProviderError("LLM request failed") from None
        return _parse(raw)


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ConfigError("llm.api_url must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        raise ConfigError("llm.api_url must not include credentials")


def _parse(raw: bytes) -> Completion:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProviderError("LLM response was not JSON") from None
    if not isinstance(payload, dict):
        raise ProviderError("LLM response was not a JSON object")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ProviderError("LLM response did not include choices")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise ProviderError("LLM response did not include a message")
    content = message.get("content")
    if not isinstance(content, str):
        raise ProviderError("LLM response content was not text")
    usage_obj = payload.get("usage")
    usage_raw: dict[str, Any] = usage_obj if isinstance(usage_obj, dict) else {}
    usage = {
        "completion_tokens": int(usage_raw.get("completion_tokens") or 0),
        "prompt_tokens": int(usage_raw.get("prompt_tokens") or 0),
    }
    return Completion(text=content, usage=usage)
