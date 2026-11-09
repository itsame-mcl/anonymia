"""Tests unitaires du LLMProviderClient (SDK openai mocké, aucun réseau)."""

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from anonymia.infrastructure.llm.llm_provider_client import LLMProviderClient
from anonymia.service.exceptions import LLMUnavailableError


def _response(content: str, prompt_tokens: int = 10, completion_tokens: int = 5) -> object:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


@pytest.fixture
def client() -> LLMProviderClient:
    c = LLMProviderClient(
        base_url="http://llm.test/v1",
        api_key="k",
        model="m",
        timeout_seconds=7.0,
        max_retries=0,
        max_output_tokens=1000,
    )
    c._client.chat.completions.create = AsyncMock(return_value=_response('{"spans": []}'))
    return c


async def test_timeout_and_retries_are_applied() -> None:
    c = LLMProviderClient(
        base_url="http://llm.test/v1",
        api_key="k",
        model="m",
        timeout_seconds=7.0,
        max_retries=0,
    )
    assert c._client.max_retries == 0
    assert c._client.timeout == 7.0


async def test_max_tokens_is_capped(client: LLMProviderClient) -> None:
    await client.complete("sys", "usr", max_tokens=50_000, purpose="detect")
    kwargs = client._client.chat.completions.create.call_args.kwargs
    assert kwargs["max_tokens"] == 1000


async def test_max_tokens_caller_value_used_when_below_cap(client: LLMProviderClient) -> None:
    await client.complete("sys", "usr", max_tokens=300)
    assert client._client.chat.completions.create.call_args.kwargs["max_tokens"] == 300


async def test_usage_is_logged_with_purpose(
    client: LLMProviderClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="anonymia.llm_usage"):
        await client.complete("sys", "usr", purpose="judge")
    record = next(r for r in caplog.records if r.getMessage() == "llm_usage")
    assert record.purpose == "judge"  # type: ignore[attr-defined]
    assert record.prompt_tokens == 10  # type: ignore[attr-defined]
    assert record.completion_tokens == 5  # type: ignore[attr-defined]
    assert client.total_calls == 1
    assert client.total_prompt_tokens == 10


async def test_non_json_output_is_not_logged_verbatim(
    client: LLMProviderClient, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "NIR 1 85 03 75 042 123 56 en clair"
    client._client.chat.completions.create = AsyncMock(return_value=_response(secret))
    with caplog.at_level(logging.WARNING), pytest.raises(LLMUnavailableError):
        await client.complete("sys", "usr")
    assert all(secret not in r.getMessage() for r in caplog.records)
    assert all(secret not in str(getattr(r, "preview", "")) for r in caplog.records)
