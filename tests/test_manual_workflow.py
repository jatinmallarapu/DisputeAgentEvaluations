"""Check spending boundaries and manual workflow behavior without any paid requests."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

from dispute_evals.provider import ModelConfig, _usage
from dispute_evals.remote_budget import GitHubBudget
from dispute_evals.spend import BudgetExceeded


def module(path):
    spec = importlib.util.spec_from_file_location("actions_comparison", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_missing_secret_stops_before_catalog(monkeypatch):
    runner = module("scripts/actions_comparison.py")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ValueError, match="secret LLM_API_KEY is missing"):
        runner.prepare()


def test_provider_billed_cost_overrides_price_estimate():
    config = ModelConfig("test", "https://example.com", input_price=1, output_price=5)
    incoming, outgoing, cost = _usage(
        {"usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.00015}}, config
    )
    assert (incoming, outgoing, cost) == (100, 20, 0.00015)


def test_shared_cap_survives_new_budget_instances(monkeypatch):
    state = {"cap_usd": 10, "requests": []}
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GH_TOKEN", "test-not-a-credential")
    monkeypatch.setattr(GitHubBudget, "ensure_branch", lambda self: None)
    monkeypatch.setattr(GitHubBudget, "read", lambda self: (copy.deepcopy(state), "sha"))

    def write(self, data, sha):
        state.clear()
        state.update(copy.deepcopy(data))

    monkeypatch.setattr(GitHubBudget, "write", write)
    config = ModelConfig("test", "https://example.com", input_price=100, output_price=100)
    first = GitHubBudget(10)
    ident = first.reserve(config, {"messages": []})
    # Unknown usage retains its reservation across independent jobs.
    first.settle(ident, None)
    assert GitHubBudget(10).report()["charged_or_reserved_usd"] > 0
    state["requests"][0]["charged"] = 9.99
    before = copy.deepcopy(state)
    with pytest.raises(BudgetExceeded, match="before transmission"):
        GitHubBudget(10).reserve(config, {"messages": []})
    assert state == before
    with pytest.raises(BudgetExceeded):
        GitHubBudget(11)


def test_workflow_only_dispatches_and_never_interpolates_inputs_into_shell():
    import yaml

    raw = Path(".github/workflows/model-comparison.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(raw)
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"workflow_dispatch"}
    assert triggers["workflow_dispatch"]["inputs"]["case_limit"]["default"] == 10
    assert workflow["concurrency"]["cancel-in-progress"] is False
    for step in workflow["jobs"]["compare"]["steps"]:
        assert "${{ inputs." not in step.get("run", "")
    assert "secrets.LLM_API_KEY" in raw and "vars.LLM_BASE_URL" in raw


def test_balanced_pilot_and_catalog_validation(monkeypatch, tmp_path):
    runner = module("scripts/actions_comparison.py")
    monkeypatch.setenv("GITHUB_ENV", str(tmp_path / "github-env"))
    for key, value in {
        "LLM_API_KEY": "test-not-a-credential",
        "LLM_BASE_URL": "https://openrouter.ai/api/v1",
        "INPUT_MODEL_ID": "deepseek/deepseek-v4.1-flash-1017",
        "INPUT_INPUT_PRICE": "0.02",
        "INPUT_OUTPUT_PRICE": "0.20",
        "INPUT_CASE_LIMIT": "10",
    }.items():
        monkeypatch.setenv(key, value)
    frozen = json.loads(Path("configs/actions-models.json").read_text(encoding="utf-8"))
    chosen = next(m for m in frozen["models"] if m["id"] == "deepseek/deepseek-v4.1-flash-1017")
    import httpx

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": chosen["id"],
                        "canonical_slug": chosen["canonical_slug"],
                        "reasoning": {"mandatory": False},
                        "pricing": {"prompt": "0.00000002", "completion": "0.0000002"},
                    }
                ]
            },
        )
    )
    original = httpx.Client
    monkeypatch.setattr(runner.httpx, "Client", lambda **kw: original(transport=transport, **kw))
    runner.prepare()
    rows = [json.loads(line) for line in Path("runs/manual/cases.jsonl").read_text().splitlines()]
    assert len(rows) == 10
    assert len({r["expected"]["category"] for r in rows}) == 5
    assert sum(r["split"] == "holdout_candidate" for r in rows) == 5
    monkeypatch.setenv("INPUT_CASE_LIMIT", "250")
    runner.prepare()
    full = [json.loads(line) for line in Path("runs/manual/cases.jsonl").read_text().splitlines()]
    assert len(full) == 250
    assert sum(r["split"] == "candidate_eval" for r in full) == 150
    assert sum(r["split"] == "holdout_candidate" for r in full) == 100
    assert len({r["input"]["case_id"] for r in full}) == 250
    monkeypatch.setenv("INPUT_INPUT_PRICE", "0")
    with pytest.raises(ValueError, match="prices differ"):
        runner.prepare()


def test_sonnet_low_reasoning_omits_unsupported_temperature(monkeypatch):
    import httpx

    from dispute_evals.provider import propose

    monkeypatch.setenv("LLM_MODEL", "anthropic/claude-sonnet-5.5")
    monkeypatch.setenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    monkeypatch.setenv("LLM_MAX_TOKENS", "4096")
    monkeypatch.setenv("LLM_TEMPERATURE", "omit")
    monkeypatch.setenv("INPUT_PRICE_PER_MILLION", "2")
    monkeypatch.setenv("OUTPUT_PRICE_PER_MILLION", "10")

    def respond(request):
        body = json.loads(request.content)
        assert "temperature" not in body
        assert body["reasoning"] == {"effort": "low", "exclude": True}
        assert body["max_tokens"] == 4096
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "category": "unclear",
                                    "confidence": 0.5,
                                    "explanation": "Needs clarification",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 1000, "cost": 0.0102},
            },
        )

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(respond), **kw)
    )
    reply = propose("Please clarify the issue", {}, {})
    assert reply.attempts[0].reasoning_effort == "low"
    assert reply.attempts[0].max_tokens == 4096
    assert reply.attempts[0].output_tokens == 1000
