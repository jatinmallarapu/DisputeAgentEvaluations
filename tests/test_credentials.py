"""Malformed headers must fail before sending requests and must never leak in diagnostics."""

import json

import httpx
import pytest

from dispute_evals.credentials import normalize_api_key
from dispute_evals.provider import ModelConfig, Proposal, ProviderFailure, request_structured


def test_outer_paste_whitespace_is_removed_without_logging():
    config = ModelConfig("fixture", "https://example.com", "  \r\nfixture-token\r\n ")
    assert config.api_key == "fixture-token"
    assert "fixture-token" not in repr(config)


@pytest.mark.parametrize(
    "token", ["fixture\ntoken", "Bearer fixture-token", "fixture\x00token", "fixture\u200btoken"]
)
def test_internal_whitespace_controls_and_unicode_are_rejected_without_value(token):
    with pytest.raises(ValueError) as error:
        ModelConfig("fixture", "https://example.com", token)
    assert token not in str(error.value)
    with pytest.raises(ValueError):
        normalize_api_key(" \n ", required=True)


def test_protocol_error_message_is_not_preserved(monkeypatch):
    original = httpx.Client

    def fail(request):
        raise httpx.LocalProtocolError("Illegal header value: private-fixture-never-log")

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(fail), **kw)
    )
    with pytest.raises(ProviderFailure) as error:
        request_structured("fixture", {}, ModelConfig("fixture", "https://example.com"), Proposal)
    assert error.value.attempts[0].error_kind == "LocalHeaderValidationError"
    assert error.value.__cause__ is None
    assert "private-fixture-never-log" not in str(error.value)


def test_http_error_preserves_status_not_response_or_auth(monkeypatch):
    original = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kw: original(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    401, json={"error": {"message": "private-server-message"}}
                )
            ),
            **kw,
        ),
    )
    with pytest.raises(ProviderFailure) as error:
        request_structured("fixture", {}, ModelConfig("fixture", "https://example.com"), Proposal)
    assert error.value.attempts[0].http_status_code == 401
    assert "private-server-message" not in json.dumps(error.value.attempts[0].model_dump())
