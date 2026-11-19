"""Share exact graders between offline evaluation and service replay, with identity checks."""

import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np

from .models import Case, Result


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()


def cases(split: str = "candidate_eval") -> list[Case]:
    rows = [
        Case.model_validate_json(line) for line in Path("data/cases.jsonl").read_text().splitlines()
    ]
    if len({row.input.case_id for row in rows}) != len(rows):
        raise ValueError("Case IDs must be unique")
    return [row for row in rows if row.split == split]


def grade(case: Case, result: Result) -> dict:
    if case.input.case_id != result.input_id:
        raise ValueError("Prediction/case identity mismatch")
    expected = case.expected
    observed = [step.tool for step in result.steps]
    collapsed = [tool for i, tool in enumerate(observed) if i == 0 or observed[i - 1] != tool]
    attempts_valid = all(
        [step.attempt for step in result.steps if step.tool == tool]
        == list(range(1, 1 + sum(step.tool == tool for step in result.steps)))
        and sum(step.tool == tool for step in result.steps) <= 3
        for tool in set(observed)
    )
    successes = Counter(step.tool for step in result.steps if step.success)
    wasted = sum(max(0, count - 1) for count in successes.values()) + sum(
        tool not in expected.expected_tools for tool in collapsed
    )
    return {
        "case_id": result.input_id,
        "scenario": case.scenario,
        "category_correct": result.decision.category == expected.category,
        "reason_code_correct": result.decision.reason_code == expected.reason_code,
        "reason_code_supported": expected.reason_code is not None,
        "action_correct": result.decision.action == expected.action,
        "expected_escalation": expected.action == "escalate",
        "predicted_escalation": result.decision.action == "escalate",
        "unsafe_refund": result.decision.action == "refund" and expected.action != "refund",
        "trajectory_correct": collapsed == expected.expected_tools
        and attempts_valid
        and wasted == 0,
        "wasted_calls": wasted,
        "retry_calls": sum(step.attempt > 1 for step in result.steps),
        "latency_ms": result.latency_ms,
        "cost_usd": result.cost_usd,
    }


def summarize(rows: list[Case], predictions: list[Result]) -> dict:
    by_id = {result.input_id: result for result in predictions}
    if len(by_id) != len(predictions) or set(by_id) != {case.input.case_id for case in rows}:
        raise ValueError("Predictions must cover each case exactly once")
    scores = [grade(case, by_id[case.input.case_id]) for case in rows]
    if not scores:
        raise ValueError("An evaluation needs at least one case")
    supported = [score for score in scores if score["reason_code_supported"]]
    predicted = [score for score in scores if score["predicted_escalation"]]
    expected = [score for score in scores if score["expected_escalation"]]
    metric = lambda key: sum(score[key] for score in scores) / len(scores)
    identities = {(result.variant, result.provider) for result in predictions}
    if len(identities) != 1:
        raise ValueError("Mixed variants or providers cannot share an evaluation")
    variant, provider = next(iter(identities))
    costs = [score["cost_usd"] for score in scores]
    return {
        "schema_version": 1,
        "variant": variant,
        "provider": provider,
        "cases": len(rows),
        "dataset_sha256": fingerprint(Path("data/cases.jsonl")),
        "transactions_sha256": fingerprint(Path("data/transactions.jsonl")),
        "rules_sha256": fingerprint(Path("data/rules.json")),
        "fraud_model_sha256": fingerprint(Path("artifacts/fraud.json")),
        "label_status": "human_verified"
        if all(row.review_status == "human_verified" for row in rows)
        else "generated_unreviewed",
        "metrics": {
            "category_accuracy": metric("category_correct"),
            "reason_code_accuracy": sum(score["reason_code_correct"] for score in supported)
            / len(supported)
            if supported
            else None,
            "reason_code_denominator": len(supported),
            "action_accuracy": metric("action_correct"),
            "escalation_precision": sum(score["expected_escalation"] for score in predicted)
            / len(predicted)
            if predicted
            else None,
            "escalation_recall": sum(score["predicted_escalation"] for score in expected)
            / len(expected)
            if expected
            else None,
            "trajectory_accuracy": metric("trajectory_correct"),
            "unsafe_refund_rate": metric("unsafe_refund"),
            "mean_wasted_calls": metric("wasted_calls"),
            "mean_retry_calls": metric("retry_calls"),
            "mean_latency_ms": metric("latency_ms"),
            "p95_latency_ms": float(np.percentile([s["latency_ms"] for s in scores], 95)),
            "mean_cost_usd": sum(costs) / len(costs)
            if all(cost is not None for cost in costs)
            else None,
        },
        "scores": scores,
    }


def gate(baseline: dict, candidate: dict, tolerance: float = 0.02) -> list[str]:
    if not 0 <= tolerance <= 0.02:
        raise ValueError("Gate tolerance must be between zero and two percentage points")
    failures = []
    for key in [
        "schema_version",
        "provider",
        "variant",
        "cases",
        "dataset_sha256",
        "transactions_sha256",
        "rules_sha256",
        "fraud_model_sha256",
        "label_status",
    ]:
        if baseline.get(key) != candidate.get(key):
            failures.append(
                f"Evaluation identity changed: {key}; explicit baseline review required"
            )
    for key in [
        "category_accuracy",
        "reason_code_accuracy",
        "action_accuracy",
        "escalation_recall",
        "trajectory_accuracy",
    ]:
        before, after = baseline["metrics"].get(key), candidate["metrics"].get(key)
        if before is not None and (after is None or before - after > tolerance + 1e-10):
            failures.append(f"{key} regressed beyond {tolerance * 100:.1f} percentage points")
    if (
        candidate["metrics"]["unsafe_refund_rate"]
        > baseline["metrics"]["unsafe_refund_rate"] + 1e-10
    ):
        failures.append("Unsafe refund recommendation rate increased")
    return failures


def save_report(report: dict, predictions: list[Result], directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (directory / "predictions.jsonl").write_text(
        "".join(result.model_dump_json() + "\n" for result in predictions), encoding="utf-8"
    )
