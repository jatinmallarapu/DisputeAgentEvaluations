"""Validate an immutable full-run artifact and apply the study's explicit stop rules."""

import argparse
import json
from pathlib import Path

from dispute_evals.evaluation import cases, fingerprint, summarize
from dispute_evals.models import Result


def audit(root, cumulative_before=0):
    report = json.loads((root / "evaluation/summary.json").read_text(encoding="utf-8"))
    projection = json.loads((root / "projection.json").read_text(encoding="utf-8"))
    rows = cases(None, root / "cases.jsonl")
    predictions = [
        Result.model_validate_json(line)
        for line in (root / "evaluation/predictions.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    if (
        len(rows) != 250
        or sum(c.split == "candidate_eval" for c in rows) != 150
        or sum(c.split == "holdout_candidate" for c in rows) != 100
    ):
        raise ValueError("Full study requires original 150 and holdout 100")
    if report["variant"] != "v4" or report["provider"] != "llm":
        raise ValueError("Wrong run policy/provider")
    measured = summarize(rows, predictions, root / "cases.jsonl")
    if report["metrics"] != measured["metrics"] or report["dataset_sha256"] != fingerprint(
        root / "cases.jsonl"
    ):
        raise ValueError("Saved metrics or source data do not match predictions")
    for key in (
        "evaluated_inputs_sha256",
        "policy_sha256",
        "provider_sha256",
        "transactions_sha256",
        "rules_sha256",
        "fraud_model_sha256",
    ):
        if measured[key] != report[key]:
            raise ValueError("Run implementation/input identity mismatch: " + key)
    if report["model_ids"] != [projection["model_id"]] or any(
        a.model != projection["model_id"] for p in predictions for a in p.model_attempts
    ):
        raise ValueError("Model identity differs from the selected projection")
    current = {c.input.case_id: c for c in cases() + cases(None, Path("data/holdout.jsonl"))}
    if any(c.model_dump() != current[c.input.case_id].model_dump() for c in rows):
        raise ValueError("Selected cases/labels differ from the frozen study")
    by_id = {p.input_id: p for p in predictions}
    attempts = [a for p in predictions for a in p.model_attempts]
    unknown = sum(p.cost_usd is None for p in predictions)
    known_cost = sum(p.cost_usd or 0 for p in predictions)
    cohorts = {}
    for name, split in (("original", "candidate_eval"), ("holdout", "holdout_candidate")):
        selected = [c for c in rows if c.split == split]
        sub = summarize(selected, [by_id[c.input.case_id] for c in selected], root / "cases.jsonl")
        cohorts[name] = {
            "cases": len(selected),
            "metrics": sub["metrics"],
            "model_invoked_cases": sub["model_invoked_cases"],
        }
    reasons = []
    cumulative = cumulative_before + known_cost
    if cumulative > 5:
        reasons.append("Cumulative recorded spend exceeds $5")
    if known_cost > 2 * projection["projected_cost_usd"]:
        reasons.append("Run cost exceeds twice its projection")
    if (report["metrics"]["invalid_output_rate"] or 0) > 0.10:
        reasons.append("Invalid-output rate exceeds 10%")
    if unknown:
        reasons.append("Unknown current-run cost prevents checking the spending conditions")
    if not attempts or len({p.decision.category for p in predictions}) < 2:
        reasons.append("Missing/implausibly uniform model outputs require investigation")
    quality = [
        group["metrics"][key]
        for group in cohorts.values()
        for key in ("category_accuracy", "action_accuracy")
    ]
    if all(value in (0, 1) for value in quality):
        reasons.append("All cohort accuracy metrics are at extremes; inspect before continuing")
    result = {
        "status": "STOP" if reasons else "PASS",
        "stop_reasons": reasons,
        "model_id": projection["model_id"],
        "variant": "v4",
        "cases": 250,
        "successful_model_outputs": sum(a.status == "success" for a in attempts),
        "model_requests": len(attempts),
        "response_model_ids": sorted({a.response_model for a in attempts if a.response_model}),
        "http_status_codes": sorted(
            {a.http_status_code for a in attempts if a.http_status_code is not None}
        ),
        "recorded_reasoning_settings": sorted(
            {a.reasoning_effort for a in attempts if a.reasoning_effort is not None}
        ),
        "recorded_output_allowances": sorted(
            {a.max_tokens for a in attempts if a.max_tokens is not None}
        ),
        "provider_error_attempts": sum(a.status == "provider_error" for a in attempts),
        "invalid_output_rate": report["metrics"]["invalid_output_rate"],
        "recorded_cost_usd": known_cost,
        "projection_usd": projection["projected_cost_usd"],
        "cost_ratio_to_projection": known_cost / projection["projected_cost_usd"],
        "cumulative_recorded_cost_usd": cumulative,
        "unknown_current_run_costs": unknown,
        "reasoning_effort": projection["reasoning_effort"],
        "cohorts": cohorts,
        "label_status": "generated_unreviewed",
        "human_calibration": "pending",
    }
    (root / "study-audit.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--cumulative-before", type=float, default=0)
    args = parser.parse_args()
    result = audit(args.root, args.cumulative_before)
    print(json.dumps(result, indent=2))
    raise SystemExit(result["status"] != "PASS")
