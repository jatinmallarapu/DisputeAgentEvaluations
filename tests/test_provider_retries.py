"""Check that throttling receives bounded retries without exposing provider bodies."""

import json

import httpx
import pytest

from dispute_evals import provider


def _success():
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "category": "unclear",
                                "confidence": 0.2,
                                "explanation": "Need clarification from the customer.",
                            }
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
    )


def test_429_retry_honors_retry_after_then_returns_valid_result(monkeypatch):
    responses = [
        httpx.Response(429, headers={"Retry-After": "0.25"}),
        _success(),
    ]
    sleeps = []
    actual = httpx.Client

    def respond(request):
        return responses.pop(0)

    monkeypatch.setattr(
        provider.httpx,
        "Client",
        lambda **kwargs: actual(transport=httpx.MockTransport(respond), **kwargs),
    )
    monkeypatch.setattr(provider.time, "sleep", sleeps.append)
    value, attempts = provider.request_structured(
        "system",
        {"message": "synthetic"},
        provider.ModelConfig("test-model", "https://example.test/v1", input_price=1, output_price=2),
        provider.Proposal,
    )
    assert value["category"] == "unclear"
    assert [attempt.http_status_code for attempt in attempts] == [429, 200]
    assert sleeps == [0.25]


def test_429_retry_stops_after_five_retries(monkeypatch):
    calls = []
    actual = httpx.Client

    def respond(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "0"})

    monkeypatch.setattr(
        provider.httpx,
        "Client",
        lambda **kwargs: actual(transport=httpx.MockTransport(respond), **kwargs),
    )
    monkeypatch.setattr(provider.time, "sleep", lambda _: None)
    with pytest.raises(provider.ProviderFailure) as caught:
        provider.request_structured(
            "system",
            {"message": "synthetic"},
            provider.ModelConfig(
                "test-model", "https://example.test/v1", input_price=1, output_price=2
            ),
            provider.Proposal,
        )
    assert len(calls) == 6  # One initial attempt and no more than five retries.
    assert [attempt.http_status_code for attempt in caught.value.attempts] == [429] * 6
