"""Mock model HTTP contracts; synthetic labels cannot be passed off as completed human calibration."""

import json

import httpx
import pytest

from dispute_evals import provider
from dispute_evals.evaluation import cases
from dispute_evals.judge import calibrate, judge


def test_llm_output_and_usage_contract(agent, monkeypatch):
    actual = httpx.Client

    def respond(request):
        payload = json.loads(request.content)
        assert "synthetic_fraud_score" in payload["messages"][1]["content"]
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
                                    "explanation": "Need clarification, not proof.",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            },
        )

    monkeypatch.setattr(
        provider.httpx,
        "Client",
        lambda **kwargs: actual(transport=httpx.MockTransport(respond), **kwargs),
    )
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("INPUT_PRICE_PER_MILLION", "1")
    monkeypatch.setenv("OUTPUT_PRICE_PER_MILLION", "2")
    result = agent.run(cases()[0].input, backend="llm")
    assert result.decision.action == "escalate"
    assert result.input_tokens == 100 and result.output_tokens == 20
    assert result.cost_usd == pytest.approx(0.00014)


def test_provider_failure_escalates_without_claiming_free_call(agent, monkeypatch):
    def unavailable(*args, **kwargs):
        raise httpx.ReadTimeout("simulated")

    monkeypatch.setattr(provider, "propose", unavailable)
    result = agent.run(cases()[0].input, backend="llm")
    assert result.decision.action == "escalate" and result.cost_usd is None


def test_unlabeled_calibration_stays_pending(agent, tmp_path):
    case = cases()[0]
    verdict = judge(case.input, agent.run(case.input))
    path = tmp_path / "labels.jsonl"
    path.write_text(json.dumps({"case_id": case.input.case_id, "human_score": None}))
    report = calibrate([verdict], path)
    assert report["status"] == "pending_human_review" and report["agreement"] is None


def test_calibration_rejects_prediction_mismatch(agent, tmp_path):
    case = cases()[0]
    verdict = judge(case.input, agent.run(case.input))
    path = tmp_path / "labels.jsonl"
    path.write_text(
        json.dumps(
            {
                "case_id": case.input.case_id,
                "human_score": 2,
                "reviewer": "test-reviewer",
                "result_sha256": "stale",
            }
        )
    )
    with pytest.raises(ValueError, match="different prediction"):
        calibrate([verdict], path)
