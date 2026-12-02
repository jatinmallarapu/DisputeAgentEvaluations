"""The next paid stage is gated by exact artifact verification and explicit stop thresholds."""

import importlib.util
import json
from pathlib import Path

import pytest

from dispute_evals.evaluation import cases, save_report, summarize
from dispute_evals.models import ModelAttempt, Result


def script():
    spec = importlib.util.spec_from_file_location("audit_model_run", "scripts/audit_model_run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_run(root, invalid=False, projection=0.015):
    root.mkdir()
    rows = cases() + cases(None, Path("data/holdout.jsonl"))
    dataset = root / "cases.jsonl"
    dataset.write_text("".join(c.model_dump_json() + "\n" for c in rows), encoding="utf-8")
    predictions = []
    for cohort in ("template", "holdout"):
        for line in (
            Path("artifacts/v4-narrow-study", cohort + "-v4", "predictions.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ):
            # Mock provider metadata only; these are test fixtures, never study results.
            value = Result.model_validate_json(line)
            value.provider = "llm"
            value.cost_usd = 0.00001
            value.model_attempts = [
                ModelAttempt(
                    model="fixture",
                    output_mode="json_schema",
                    status="invalid_output" if invalid else "success",
                    cost_usd=0.00001,
                    input_tokens=1,
                    output_tokens=1,
                )
            ]
            predictions.append(value)
    save_report(summarize(rows, predictions, dataset), predictions, root / "evaluation")
    (root / "projection.json").write_text(
        json.dumps(
            {"model_id": "fixture", "projected_cost_usd": projection, "reasoning_effort": "none"}
        ),
        encoding="utf-8",
    )
    return root


def test_audit_passes_complete_matched_artifact(tmp_path):
    result = script().audit(fixture_run(tmp_path / "run"), 0.000260984)
    assert result["status"] == "PASS"
    assert result["cases"] == 250
    assert result["recorded_cost_usd"] == pytest.approx(0.0025)
    assert result["cohorts"]["holdout"]["cases"] == 100
    assert result["label_status"] == "generated_unreviewed"


@pytest.mark.parametrize(
    "invalid,projection,before,reason",
    [(True, 0.015, 0, "Invalid-output"), (False, 0.0001, 0, "twice"), (False, 0.015, 4.999, "$5")],
)
def test_audit_stops_at_user_threshold(tmp_path, invalid, projection, before, reason):
    result = script().audit(fixture_run(tmp_path / "run", invalid, projection), before)
    assert result["status"] == "STOP"
    assert any(reason in entry for entry in result["stop_reasons"])


def test_audit_rejects_summary_tampering(tmp_path):
    root = fixture_run(tmp_path / "run")
    path = root / "evaluation/summary.json"
    value = json.loads(path.read_text())
    value["metrics"]["action_accuracy"] = 1.0
    path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError, match="do not match"):
        script().audit(root)
