"""Provider behavior, including the offline mock and a faked HTTP client."""

from __future__ import annotations

import json
from typing import Any

import pytest

from opencurator.errors import ConfigError, ProviderError
from opencurator.llm.mock import MockProvider
from opencurator.llm.openai_compat import OpenAICompatibleProvider
from opencurator.models import Completion, ProviderConfig
from opencurator.pipeline import parse_model_object


def _config(**overrides: Any) -> ProviderConfig:
    base = ProviderConfig(
        model="demo-model",
        api_url="https://example.com/v1/chat/completions",
        api_key_env="OPENCURATOR_LLM_API_KEY",
        timeout_sec=5,
        temperature=0,
        fixtures={"at-1": {"summary": "Private transfer is included."}},
    )
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


def test_mock_uses_params_and_fixtures() -> None:
    provider = MockProvider(_config())
    completion = provider.complete([], {"item_id": "at-1", "source_fields": {"summary": "Walk."}})
    payload = json.loads(completion.text)
    assert payload["summary"] == "Private transfer is included."
    echoed = provider.complete([], {"item_id": "at-2", "source_fields": {"summary": "Walk."}})
    assert json.loads(echoed.text)["summary"] == "Walk."


def test_mock_reads_input_json() -> None:
    provider = MockProvider(_config(fixtures={}))
    message = 'INPUT_JSON:\n{"item_id": "at-3", "fields": {"title": "Gate"}}'
    completion = provider.complete([{"role": "user", "content": message}], {})
    assert json.loads(completion.text)["title"] == "Gate"
    with pytest.raises(ProviderError):
        provider.complete([{"role": "user", "content": "no payload"}], {})


def test_parse_fenced_json() -> None:
    assert parse_model_object('```json\n{"title": "Gate"}\n```') == {"title": "Gate"}
    with pytest.raises(ProviderError):
        parse_model_object("not json")
    with pytest.raises(ProviderError):
        parse_model_object("[1]")
    with pytest.raises(ProviderError):
        parse_model_object('{"title": 1}')


def test_openai_refuses_bad_config(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OpenAICompatibleProvider(_config(model="", api_url=""))
    with pytest.raises(ConfigError):
        provider.complete([], {})
    provider = OpenAICompatibleProvider(_config(api_url="file:///tmp/x"))
    with pytest.raises(ConfigError):
        provider.complete([], {})
    provider = OpenAICompatibleProvider(_config(api_url="https://user:placeholder@example.com/v1"))
    with pytest.raises(ConfigError):
        provider.complete([], {})
    provider = OpenAICompatibleProvider(_config())
    with pytest.raises(ConfigError):
        provider.complete([], {})
    monkeypatch.setenv("OPENCURATOR_LLM_API_KEY", "sentinel-example-value")

    def succeed(*_args: object, **_kwargs: object) -> Any:
        body = json.dumps(
            {
                "choices": [{"message": {"content": '{"title": "Gate"}'}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 4},
            }
        ).encode()

        class Response:
            def read(self) -> bytes:
                return body

            def __enter__(self) -> Response:
                return self

            def __exit__(self, *_exc: object) -> bool:
                return False

        return Response()

    monkeypatch.setattr("urllib.request.urlopen", succeed)
    completion = provider.complete([{"role": "user", "content": "hi"}], {})
    assert isinstance(completion, Completion)
    assert "Gate" in completion.text
    assert completion.usage["prompt_tokens"] == 3


def test_openai_http_and_parse_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error

    monkeypatch.setenv("OPENCURATOR_LLM_API_KEY", "sentinel-example-value")
    provider = OpenAICompatibleProvider(_config())

    def http_error(*_args: object, **_kwargs: object) -> None:
        raise urllib.error.HTTPError(
            url="https://example.com/v1/chat/completions",
            code=503,
            msg="unavailable",
            hdrs=None,
            fp=None,
        )

    monkeypatch.setattr("urllib.request.urlopen", http_error)
    with pytest.raises(ProviderError, match="503"):
        provider.complete([], {})

    def bad_body(*_args: object, **_kwargs: object) -> Any:
        class Response:
            def read(self) -> bytes:
                return b"{"

            def __enter__(self) -> Response:
                return self

            def __exit__(self, *_exc: object) -> bool:
                return False

        return Response()

    monkeypatch.setattr("urllib.request.urlopen", bad_body)
    with pytest.raises(ProviderError):
        provider.complete([], {})

    def no_choices(*_args: object, **_kwargs: object) -> Any:
        class Response:
            def read(self) -> bytes:
                return b'{"choices": []}'

            def __enter__(self) -> Response:
                return self

            def __exit__(self, *_exc: object) -> bool:
                return False

        return Response()

    monkeypatch.setattr("urllib.request.urlopen", no_choices)
    with pytest.raises(ProviderError):
        provider.complete([], {})
