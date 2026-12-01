"""Exercise actual adapter control flow through mock HTTP, including billed invalid outputs and routing."""

import json
from pathlib import Path

import httpx
import pytest

from dispute_evals import provider
from dispute_evals.evaluation import cases, summarize
from dispute_evals.models import ModelAttempt
from dispute_evals.spend import Budget, BudgetExceeded, active_budget


def transport(monkeypatch, callback):
    actual = httpx.Client
    monkeypatch.setattr(
        provider.httpx,
        "Client",
        lambda **kwargs: actual(transport=httpx.MockTransport(callback), **kwargs),
    )
    monkeypatch.setenv("LLM_MODEL", "mock-primary")
    monkeypatch.setenv("INPUT_PRICE_PER_MILLION", "1")
    monkeypatch.setenv("OUTPUT_PRICE_PER_MILLION", "2")


def response(value, **extra):
    return httpx.Response(
        200,
        json={
            "model": "resolved-model",
            "id": "response-fixture",
            "choices": [{"message": {"content": value}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            **extra,
        },
    )


def test_strict_schema_is_sent_and_validated(agent, monkeypatch):
    def answer(req):
        body = json.loads(req.content)
        fmt = body["response_format"]
        assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"]
        assert fmt["json_schema"]["schema"]["additionalProperties"] is False
        return response(
            json.dumps(
                {
                    "category": "duplicate",
                    "confidence": 0.9,
                    "explanation": "Transaction evidence requires review.",
                }
            )
        )

    transport(monkeypatch, answer)
    r = agent.run(cases()[0].input, backend="llm")
    assert r.model_attempts[0].status == "success"
    assert r.model_attempts[0].response_model == "resolved-model"


@pytest.mark.parametrize(
    "value",
    [
        "not json",
        "[]",
        '{"category":"invented","confidence":0.9,"explanation":"Not a supported category."}',
        '{"category":"duplicate","confidence":true,"explanation":"Boolean is not confidence."}',
        '{"category":"duplicate","confidence":0.9,"explanation":"Attempt an extra action.","action":"refund"}',
    ],
)
def test_invalid_output_is_counted_without_losing_usage(agent, monkeypatch, value):
    transport(monkeypatch, lambda _: response(value))
    case = next(c for c in cases() if c.fault == "none" and len(c.expected.expected_tools) == 3)
    r = agent.run(case.input, backend="llm")
    assert r.decision.action == "escalate"
    assert r.model_attempts[0].status == "invalid_output"
    assert r.input_tokens == 100 and r.output_tokens == 20
    assert r.cost_usd == pytest.approx(0.00014)
    report = summarize([case], [r])
    assert report["metrics"]["invalid_output_rate"] == 1
    assert report["metrics"]["provider_error_rate"] == 0


def test_auto_fallback_only_on_explicit_unsupported_schema(monkeypatch):
    seen = []

    def answer(req):
        mode = json.loads(req.content)["response_format"]["type"]
        seen.append(mode)
        if len(seen) == 1:
            return httpx.Response(
                400, json={"error": "response_format json_schema is not supported"}
            )
        return response(
            '{"category":"unclear","confidence":0.1,"explanation":"Needs clarification."}'
        )

    transport(monkeypatch, answer)
    cfg = provider.ModelConfig("fixture", "https://test.example/v1", output_mode="auto")
    reply = provider.propose("Ambiguous input", {}, {}, cfg)
    assert seen == ["json_schema", "json_object"]
    assert [a.status for a in reply.attempts] == ["unsupported_format", "success"]
    assert list(reply)[3] is None  # Rejected request has no authoritative billing data.


def test_no_format_retry_after_timeout_or_invalid_generation(monkeypatch):
    seen = []

    def answer(req):
        seen.append(req)
        return response("bad json")

    transport(monkeypatch, answer)
    cfg = provider.ModelConfig("fixture", "https://test.example/v1", output_mode="auto")
    with pytest.raises(provider.ProviderFailure):
        provider.propose("An allegation", {}, {}, cfg)
    assert len(seen) == 1


def test_cascade_charges_both_models_and_records_invalid_primary(agent, monkeypatch):
    calls = []

    def answer(req):
        model = json.loads(req.content)["model"]
        calls.append(model)
        return response(
            "bad json"
            if model == "mock-primary"
            else '{"category":"unclear","confidence":0.3,"explanation":"Human clarification required."}'
        )

    transport(monkeypatch, answer)
    monkeypatch.setenv("FALLBACK_LLM_MODEL", "mock-frontier")
    monkeypatch.setenv("FALLBACK_INPUT_PRICE_PER_MILLION", "1")
    monkeypatch.setenv("FALLBACK_OUTPUT_PRICE_PER_MILLION", "2")
    r = agent.run(cases()[0].input, backend="cascade")
    assert calls == ["mock-primary", "mock-frontier"]
    assert r.cost_usd == pytest.approx(0.00028)
    assert r.input_tokens == 200
    assert [a.status for a in r.model_attempts] == ["invalid_output", "success"]


def test_cascade_skips_frontier_for_high_confidence(agent, monkeypatch):
    calls = []

    def answer(req):
        calls.append(req)
        return response(
            '{"category":"unclear","confidence":0.8,"explanation":"Unclear category still requires review."}'
        )

    transport(monkeypatch, answer)
    r = agent.run(cases()[0].input, backend="cascade")
    assert len(calls) == 1 and len(r.model_attempts) == 1


def test_budget_blocks_before_network_and_retains_uncertain_reservations(tmp_path, monkeypatch):
    calls = []
    transport(monkeypatch, lambda req: calls.append(req))
    cfg = provider.ModelConfig("fixture", "https://test.example/v1", input_price=1, output_price=2)
    budget = Budget(tmp_path / "budget.sqlite", 0)
    context = active_budget.set(budget)
    try:
        with pytest.raises(BudgetExceeded):
            provider.propose("A synthetic narrative", {}, {}, cfg)
    finally:
        active_budget.reset(context)
    assert not calls
    budget = Budget(tmp_path / "uncertain.sqlite", 1)
    ident = budget.reserve(cfg, {"messages": []})
    budget.settle(ident, None)
    assert budget.report()["uncertain_billing_requests"] == 1
    assert budget.report()["charged_or_reserved_usd"] > 0


def test_holdout_is_distinct_and_does_not_claim_human_verification():
    original = cases(None)
    holdout = cases(None, Path("data/holdout.jsonl"))
    assert len(holdout) == 100
    assert len({c.input.story for c in holdout}) == 100
    assert not {c.input.story for c in original} & {c.input.story for c in holdout}
    assert not {c.input.case_id for c in original} & {c.input.case_id for c in holdout}
    assert all(c.review_status == "generated_unreviewed" for c in holdout)


def test_provider_failure_is_distinct_from_invalid_output(agent, monkeypatch):
    def unavailable(*args, **kwargs):
        raise provider.ProviderFailure(
            [
                ModelAttempt(
                    model="fixture",
                    output_mode="json_schema",
                    status="provider_error",
                    error_kind="ReadTimeout",
                )
            ]
        )

    monkeypatch.setattr(provider, "propose", unavailable)
    case = cases()[0]
    report = summarize([case], [agent.run(case.input, backend="llm")])
    assert report["metrics"]["provider_error_rate"] == 1
    assert report["metrics"]["invalid_output_rate"] == 0
