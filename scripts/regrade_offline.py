"""Re-score cached predictions after label review, without constructing an agent or provider."""

import argparse
import json
from pathlib import Path

from dispute_evals.evaluation import cases, fingerprint, save_report, summarize
from dispute_evals.models import Result


def regrade(run_dir, source_dataset, reviewed_dataset, out):
    source = cases(None, source_dataset)
    reviewed = cases(None, reviewed_dataset)
    by_id = {c.input.case_id: c for c in source}
    if not reviewed:
        raise ValueError("Reviewed dataset is empty")
    for case in reviewed:
        old = by_id.get(case.input.case_id)
        if (
            old is None
            or old.input.model_dump() != case.input.model_dump()
            or old.fault != case.fault
        ):
            raise ValueError("Inputs/faults changed: cached predictions cannot be reused")
        by_id[case.input.case_id] = case
    predictions = [
        Result.model_validate_json(line)
        for line in (run_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    old_report = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    if old_report["dataset_sha256"] != fingerprint(source_dataset):
        raise ValueError("Original run dataset fingerprint differs")
    if out.resolve() == run_dir.resolve():
        raise ValueError("Write a new report; retain original run artifacts")
    out.mkdir(parents=True, exist_ok=True)
    merged = [by_id[c.input.case_id] for c in source]
    dataset = out / "regraded-cases.jsonl"
    dataset.write_text("".join(c.model_dump_json() + "\n" for c in merged), encoding="utf-8")
    report = summarize(merged, predictions, dataset)
    for key in (
        "policy_sha256",
        "provider_sha256",
        "transactions_sha256",
        "rules_sha256",
        "fraud_model_sha256",
    ):
        report[key] = old_report[key]
    report.update(
        {
            "operation": "offline_regrade_no_model_calls",
            "new_model_cost_usd": 0,
            "source_summary_sha256": fingerprint(run_dir / "summary.json"),
            "reviewed_dataset_sha256": fingerprint(reviewed_dataset),
            "source_dataset_sha256": fingerprint(source_dataset),
            "grader_sha256": fingerprint(Path("src/dispute_evals/evaluation.py")),
            "human_verified_cases": sum(c.review_status == "human_verified" for c in merged),
            "generated_unreviewed_cases": sum(c.review_status != "human_verified" for c in merged),
        }
    )
    save_report(report, predictions, out)
    for name, selected in (
        ("reviewed_subset", {c.input.case_id for c in reviewed}),
        ("remaining_subset", set(by_id) - {c.input.case_id for c in reviewed}),
    ):
        rows = [c for c in merged if c.input.case_id in selected]
        if rows:
            sub = summarize(rows, [p for p in predictions if p.input_id in selected], dataset)
            for key in (
                "policy_sha256",
                "provider_sha256",
                "transactions_sha256",
                "rules_sha256",
                "fraud_model_sha256",
            ):
                sub[key] = old_report[key]
            sub["operation"] = "offline_regrade_no_model_calls"
            sub["grader_sha256"] = report["grader_sha256"]
            (out / (name + ".json")).write_text(json.dumps(sub, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--source-dataset", type=Path, required=True)
    parser.add_argument("--reviewed-dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = regrade(args.run_dir, args.source_dataset, args.reviewed_dataset, args.out)
    print(
        json.dumps(
            {
                k: report[k]
                for k in (
                    "operation",
                    "cases",
                    "human_verified_cases",
                    "generated_unreviewed_cases",
                    "new_model_cost_usd",
                )
            }
        )
    )
