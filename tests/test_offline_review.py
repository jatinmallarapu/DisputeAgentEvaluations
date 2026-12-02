"""Label edits must reuse immutable model outputs; judge runs remain manual and share the cap."""

import importlib.util
import json
from pathlib import Path

import pytest


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, "scripts/" + name + ".py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_offline_label_changes_make_no_requests(tmp_path, monkeypatch):
    import httpx

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline grading must not create an HTTP client")

    monkeypatch.setattr(httpx, "Client", forbidden)
    runner = load_script("regrade_offline")
    first = json.loads(Path("data/holdout.jsonl").read_text(encoding="utf-8").splitlines()[0])
    first["expected"]["action"] = "deny"
    reviewed = tmp_path / "reviewed.jsonl"
    reviewed.write_text(json.dumps(first) + "\n", encoding="utf-8")
    report = runner.regrade(
        Path("artifacts/v4-narrow-study/holdout-v4"),
        Path("data/holdout.jsonl"),
        reviewed,
        tmp_path / "regraded",
    )
    assert report["new_model_cost_usd"] == 0
    assert report["generated_unreviewed_cases"] == 100
    assert (tmp_path / "regraded/predictions.jsonl").exists()
    assert report["operation"] == "offline_regrade_no_model_calls"
    first["input"]["story"] += " Changed input!"
    reviewed.write_text(json.dumps(first) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Inputs/faults changed"):
        runner.regrade(
            Path("artifacts/v4-narrow-study/holdout-v4"),
            Path("data/holdout.jsonl"),
            reviewed,
            tmp_path / "invalid",
        )


def test_judge_workflow_is_manual_and_uses_shared_budget():
    import yaml

    workflow = yaml.safe_load(
        Path(".github/workflows/judge-calibration.yml").read_text(encoding="utf-8")
    )
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"workflow_dispatch"}
    assert workflow["concurrency"]["group"] == "dispute-model-study-shared-budget"
    steps = workflow["jobs"]["judge"]["steps"]
    paid = next(s for s in steps if s.get("name", "").startswith("Judge fifty"))
    assert paid["env"]["DISPUTE_SHARED_BUDGET"] == "github"
    assert "--budget-usd 10" in paid["run"]
    assert paid["env"]["JUDGE_LLM_REASONING_EFFORT"] == "low"
    assert all("${{ inputs." not in s.get("run", "") for s in steps)


def test_judge_selection_has_fifty_bound_reviews_and_rejects_pilot(tmp_path, monkeypatch):
    import httpx

    from dispute_evals.evaluation import cases, fingerprint
    from dispute_evals.models import ModelAttempt, Result

    monkeypatch.syspath_prepend(str(Path("scripts").resolve()))
    runner = load_script("prepare_judge_run")
    source = tmp_path / "source"
    (source / "evaluation").mkdir(parents=True)
    rows = cases() + cases(None, Path("data/holdout.jsonl"))
    dataset = source / "cases.jsonl"
    dataset.write_text("".join(c.model_dump_json() + "\n" for c in rows), encoding="utf-8")
    predictions = []
    for name in ("template-v4", "holdout-v4"):
        for line in (
            Path("artifacts/v4-narrow-study", name, "predictions.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ):
            # Test fixture only: exercise artifact validation without a live provider.
            predictions.append(
                Result.model_validate_json(line).model_copy(
                    update={
                        "provider": "llm",
                        "model_attempts": [
                            ModelAttempt(
                                model="anthropic/claude-haiku-5.5",
                                output_mode="json_schema",
                                status="success",
                            )
                        ],
                    }
                )
            )
    (source / "evaluation/predictions.jsonl").write_text(
        "".join(r.model_dump_json() + "\n" for r in predictions), encoding="utf-8"
    )
    report = {
        "variant": "v4",
        "provider": "llm",
        "cases": 250,
        "dataset_sha256": fingerprint(dataset),
        "policy_sha256": fingerprint(Path("src/dispute_evals/agent.py")),
    }
    summary = source / "evaluation/summary.json"
    summary.write_text(json.dumps(report), encoding="utf-8")

    def forbidden(*args, **kwargs):
        raise AssertionError("Selecting cached explanations makes no model calls")

    monkeypatch.setattr(httpx, "Client", forbidden)
    out = tmp_path / "judge"
    runner.select(source, out)
    labels = [
        json.loads(line) for line in (out / "review/judge-labels.jsonl").read_text().splitlines()
    ]
    assert len(labels) == 50
    assert all(
        r["human_score"] is None and r["reviewer"] is None and r["result_sha256"] for r in labels
    )
    assert {r["case_id"] for r in labels} == {c.input.case_id for c in rows[:50]}
    report["cases"] = 10
    summary.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError, match="not a pilot"):
        runner.select(source, tmp_path / "invalid-judge")
