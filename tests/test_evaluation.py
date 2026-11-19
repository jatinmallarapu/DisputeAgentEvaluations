"""Prove that degraded, incomplete or incomparable predictions cannot silently pass the gate."""

from copy import deepcopy

import pytest

from dispute_evals.evaluation import cases, gate, grade, summarize
from dispute_evals.models import Step


@pytest.fixture
def report(agent):
    rows = cases()[:5]
    results = [agent.run(case.input, fault=case.fault) for case in rows]
    return summarize(rows, results)


def test_missing_or_duplicate_predictions_fail(agent):
    rows = cases()[:2]
    result = agent.run(rows[0].input)
    with pytest.raises(ValueError, match="exactly once"):
        summarize(rows, [result])
    with pytest.raises(ValueError, match="exactly once"):
        summarize(rows, [result, result])


def test_gate_two_points_boundary_and_three_points_failure(report):
    report["metrics"]["action_accuracy"] = 0.8
    candidate = deepcopy(report)
    candidate["metrics"]["action_accuracy"] = 0.78
    assert not gate(report, candidate)
    candidate["metrics"]["action_accuracy"] = 0.77
    assert any("action_accuracy" in reason for reason in gate(report, candidate))


def test_dataset_changes_and_unknown_metrics_block(report):
    changed = deepcopy(report)
    changed["dataset_sha256"] = "changed"
    assert gate(report, changed)
    changed = deepcopy(report)
    changed["metrics"]["action_accuracy"] = None
    assert gate(report, changed)


def test_unsafe_refund_regression_has_zero_tolerance(report):
    candidate = deepcopy(report)
    candidate["metrics"]["unsafe_refund_rate"] += 0.001
    assert any("Unsafe refund" in reason for reason in gate(report, candidate))


def test_wrong_order_and_wasted_successes_are_penalized(agent):
    case = next(c for c in cases() if c.fault == "none" and len(c.expected.expected_tools) == 3)
    result = agent.run(case.input)
    assert grade(case, result)["trajectory_correct"]
    wrong = result.model_copy(deep=True)
    wrong.steps[0], wrong.steps[1] = wrong.steps[1], wrong.steps[0]
    assert not grade(case, wrong)["trajectory_correct"]
    wrong = result.model_copy(deep=True)
    wrong.steps.append(Step(tool="lookup_transaction", attempt=2, success=True, elapsed_ms=1))
    assert grade(case, wrong)["wasted_calls"] == 1
    assert not grade(case, wrong)["trajectory_correct"]
