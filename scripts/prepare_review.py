"""Prepare separate blind triage and explanation packets without supplying any human answers."""

import argparse
import hashlib
import json
import random
from pathlib import Path

from dispute_evals.evaluation import cases, fingerprint
from dispute_evals.judge import result_hash
from dispute_evals.models import Result
from dispute_evals.store import initialize, lookup


def prepare(predictions: Path, dataset: Path, out: Path, count=50):
    initialize()
    source = cases(None, dataset)
    if dataset == Path("data/cases.jsonl"):
        source = [c for c in source if c.split == "candidate_eval"]
    by_id = {
        r.input_id: r
        for r in map(
            Result.model_validate_json, predictions.read_text(encoding="utf-8").splitlines()
        )
    }
    if set(by_id) != {c.input.case_id for c in source}:
        raise ValueError("Review packet needs exactly matching, complete predictions")
    ordered = sorted(source, key=lambda c: c.input.case_id)
    random.Random(614).shuffle(ordered)
    triage, explanations, labels = [], [], []
    for i, case in enumerate(ordered):
        try:
            transaction = lookup(case.input.transaction_id).model_dump()
        except LookupError:
            transaction = None
        binding = hashlib.sha256(case.input.model_dump_json().encode()).hexdigest()
        triage.append(
            {
                "case_id": case.input.case_id,
                "input": case.input.model_dump(),
                "transaction": transaction,
                "fault": case.fault,
                "input_sha256": binding,
                "human_triage_label": None,
                "reviewer": None,
                "review_type": None,
            }
        )
        if i < count:
            r = by_id[case.input.case_id]
            explanations.append(
                {
                    "case_id": case.input.case_id,
                    "input": case.input.model_dump(),
                    "transaction": transaction,
                    "decision": r.decision.model_dump(),
                    "successful_evidence": [step.evidence_id for step in r.steps if step.success],
                    "result_sha256": result_hash(r),
                    "human_score": None,
                    "reviewer": None,
                }
            )
            labels.append(
                {
                    "case_id": case.input.case_id,
                    "human_score": None,
                    "reviewer": None,
                    "result_sha256": result_hash(r),
                }
            )
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (
        ("triage-tasks", triage),
        ("explanation-tasks", explanations),
        ("judge-labels", labels),
    ):
        (out / (name + ".jsonl")).write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
        )
    (out / "manifest.json").write_text(
        json.dumps(
            {
                "dataset_sha256": fingerprint(dataset),
                "predictions_sha256": fingerprint(predictions),
                "triage_tasks": len(triage),
                "explanation_tasks": len(explanations),
                "gold_labels_included": False,
                "model_identity_included": False,
                "human_labels_completed": 0,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "triage_tasks": len(triage),
        "explanation_tasks": len(explanations),
        "directory": str(out),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("predictions", type=Path)
    p.add_argument("--dataset", type=Path, default=Path("data/cases.jsonl"))
    p.add_argument("--out", type=Path, default=Path("reviews/private/review-packet"))
    args = p.parse_args()
    print(json.dumps(prepare(args.predictions, args.dataset, args.out), indent=2))

