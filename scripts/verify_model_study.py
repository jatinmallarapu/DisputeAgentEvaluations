"""Independently recompute published study tables and reject changed numeric README content."""

import json
import math
import tempfile
from pathlib import Path

from build_model_study_report import MODELS, build

from dispute_evals.evaluation import cases, summarize
from dispute_evals.models import Result

root = Path("results/model-comparison")
for slug, _ in MODELS:
    path = root / slug
    if not (path / "evaluation/summary.json").exists():
        failure = json.loads((path / "failure-audit.json").read_text(encoding="utf-8"))
        partial = [
            Result.model_validate_json(line)
            for line in (path / "evaluation/checkpoint.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        assert len(partial) == failure["processed_cases"]
        assert (
            sum(a.status == "success" for p in partial for a in p.model_attempts)
            == failure["successful_model_outputs"]
        )
        assert math.isclose(
            sum(p.cost_usd or 0 for p in partial), failure["recorded_known_cost_usd"], abs_tol=1e-12
        )
        assert (
            sum(a.http_status_code == 429 for p in partial for a in p.model_attempts)
            == failure["http_429_attempts"]
        )
        assert sum(p.cost_usd is None for p in partial) == failure["unknown_cost_attempts"]
        assert failure["full_quality_metrics"] is None and not failure["judge_started"]
        continue
    rows = cases(None, path / "cases.jsonl")
    predictions = [
        Result.model_validate_json(line)
        for line in (path / "evaluation/predictions.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    original = json.loads((path / "evaluation/summary.json").read_text(encoding="utf-8"))
    measured = summarize(rows, predictions, path / "cases.jsonl")
    assert measured["metrics"] == original["metrics"], slug + " saved full metrics differ"
    audit = json.loads((path / "study-audit.json").read_text(encoding="utf-8"))
    assert audit["status"] == "PASS" and all(p.cost_usd is not None for p in predictions)
    assert math.isclose(
        audit["recorded_cost_usd"], sum(p.cost_usd or 0 for p in predictions), abs_tol=1e-12
    )
    cost_audit = json.loads((path / "cost-audit.json").read_text(encoding="utf-8"))
    assert math.isclose(
        cost_audit["recorded_known_cost_usd"], audit["recorded_cost_usd"], abs_tol=1e-12
    )
    for name, split in (("original", "candidate_eval"), ("holdout", "holdout_candidate")):
        chosen = [c for c in rows if c.split == split]
        ids = {c.input.case_id for c in chosen}
        report = summarize(
            chosen, [p for p in predictions if p.input_id in ids], path / "cases.jsonl"
        )
        assert audit["cohorts"][name]["metrics"] == report["metrics"], slug + " cohort differs"
    assert all(c.review_status == "generated_unreviewed" for c in rows)
with tempfile.TemporaryDirectory() as temporary:
    data, section = build(root, Path(temporary), allow_partial=True)
    stored = json.loads((root / "comparison.json").read_text(encoding="utf-8"))
    assert data == stored, "Comparison JSON differs from source files"
    readme = Path("README.md").read_text(encoding="utf-8")
    start, end = "<!-- MEASURED_MODEL_STUDY -->", "<!-- END_MEASURED_MODEL_STUDY -->"
    actual = readme[readme.index(start) + len(start) : readme.index(end)].strip()
    assert actual == section.strip(), "README study block differs from generated measured numbers"
    if data["study_status"].startswith("stopped"):
        assert (
            data["judge"]["status"] == "not_run" and data["judge"]["human_calibration"] == "pending"
        )
    else:
        assert data["judge"]["cases"] == 50 and data["judge"]["human_calibration"] == "pending"

print(
    "All completed reports, failure evidence, both cohorts, README numbers and judge status verified; no model calls"
)
