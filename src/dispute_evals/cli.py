"""Expose reproducible experiments without silently overwriting the checked-in regression baseline."""

import argparse
import json
from pathlib import Path

from .agent import Agent
from .evaluation import cases, gate, save_report, summarize
from .fraud import train
from .judge import calibrate, judge
from .models import Result
from .simulation import simulate
from .store import initialize


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup")
    sub.add_parser("train")
    evaluate = sub.add_parser("evaluate")
    evaluate.add_argument("--variant", choices=["v1", "v2", "v3", "v4"], default="v4")
    evaluate.add_argument(
        "--provider", choices=["reference", "keyword", "llm", "cascade"], default="reference"
    )
    evaluate.add_argument("--dataset", type=Path, default=Path("data/cases.jsonl"))
    evaluate.add_argument("--split", default=None)
    evaluate.add_argument("--case-limit", type=int)
    evaluate.add_argument("--budget-usd", type=float)
    evaluate.add_argument("--budget-ledger", type=Path, default=Path("runs/budget.sqlite"))
    evaluate.add_argument("--overwrite", action="store_true")
    evaluate.add_argument(
        "--resume-checkpoint",
        type=Path,
        help="Resume an incomplete LLM run from prior Result JSONL checkpoints",
    )
    evaluate.add_argument("--out", type=Path, default=Path("runs/latest"))
    check = sub.add_parser("gate")
    check.add_argument("candidate", type=Path)
    check.add_argument("--baseline", type=Path, default=Path("artifacts/baseline.json"))
    rebaseline = sub.add_parser("rebaseline")
    rebaseline.add_argument("candidate", type=Path)
    rebaseline.add_argument("--baseline", type=Path, required=True)
    rebaseline.add_argument("--reason", required=True)
    rebaseline.add_argument("--confirm", action="store_true")
    grading = sub.add_parser("judge")
    grading.add_argument("predictions", type=Path)
    grading.add_argument("--backend", choices=["rubric", "llm"], default="rubric")
    grading.add_argument("--out", type=Path, default=Path("runs/verdicts.jsonl"))
    grading.add_argument("--dataset", type=Path, default=Path("data/cases.jsonl"))
    grading.add_argument("--budget-usd", type=float)
    grading.add_argument("--budget-ledger", type=Path, default=Path("runs/budget.sqlite"))
    calibration = sub.add_parser("calibrate")
    calibration.add_argument("verdicts", type=Path)
    calibration.add_argument("--labels", type=Path, default=Path("reviews/judge-labels.jsonl"))
    simulated = sub.add_parser("simulate")
    simulated.add_argument("--customer", choices=["scripted", "llm"], default="scripted")
    args = parser.parse_args()
    if args.command == "train":
        print(json.dumps(train(), indent=2))
    elif args.command == "setup":
        initialize()
        print("Initialized synthetic SQLite transaction store")
    elif args.command == "evaluate":
        from .spend import active_budget, budget_for_run

        if args.provider in {"llm", "cascade"} and args.budget_usd is None:
            parser.error("Live evaluations require --budget-usd and explicit token prices")
        if (
            args.provider in {"llm", "cascade"}
            and (args.out / "checkpoint.jsonl").exists()
            and not args.overwrite
            and args.resume_checkpoint is None
        ):
            parser.error(
                "Existing paid-run checkpoint: choose a new directory or explicitly --overwrite"
            )
        budget = (
            budget_for_run(args.budget_ledger, args.budget_usd)
            if args.budget_usd is not None
            else None
        )
        context = active_budget.set(budget)
        initialize()
        agent = Agent()
        split = (
            args.split
            if args.split
            else ("candidate_eval" if args.dataset == Path("data/cases.jsonl") else None)
        )
        rows = cases(split, args.dataset)
        if args.case_limit is not None:
            if args.case_limit < 1:
                parser.error("--case-limit must be positive")
            rows = rows[: args.case_limit]
        results_by_id = {}
        if args.resume_checkpoint:
            if args.provider not in {"llm", "cascade"}:
                parser.error("--resume-checkpoint is only supported for paid providers")
            valid_ids = {case.input.case_id for case in rows}
            for line in args.resume_checkpoint.read_text(encoding="utf-8").splitlines():
                prior = Result.model_validate_json(line)
                if prior.input_id not in valid_ids or prior.variant != args.variant:
                    parser.error("Resume checkpoint does not match requested dataset and policy")
                # Reuse successful model calls and deterministic tool-guard outcomes. Retry
                # prior provider failures so failed attempts never become scored predictions.
                if not prior.model_attempts or any(
                    attempt.status == "success" for attempt in prior.model_attempts
                ):
                    results_by_id[prior.input_id] = prior
        results = []
        args.out.mkdir(parents=True, exist_ok=True)
        if args.resume_checkpoint:
            (args.out / "resume-source.json").write_text(
                json.dumps(
                    {
                        "checkpoint": str(args.resume_checkpoint),
                        "cached_complete_cases": len(results_by_id),
                        "requested_cases": len(rows),
                        "resumed_case_ids": sorted(results_by_id),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        try:
            with (args.out / "checkpoint.jsonl").open("w", encoding="utf-8") as checkpoint:
                for case in rows:
                    cached = results_by_id.get(case.input.case_id)
                    if cached is not None:
                        checkpoint.write(cached.model_dump_json() + "\n")
                checkpoint.flush()
                for case in rows:
                    if case.input.case_id in results_by_id:
                        continue
                    result = agent.run(case.input, args.variant, args.provider, case.fault)
                    results_by_id[case.input.case_id] = result
                    checkpoint.write(result.model_dump_json() + "\n")
                    checkpoint.flush()
                    if result.model_attempts and all(
                        attempt.status == "provider_error" for attempt in result.model_attempts
                    ):
                        raise RuntimeError(
                            "Provider request failed after bounded retries; checkpoint retained and run stopped"
                        )
            results = [results_by_id[case.input.case_id] for case in rows]
            (args.out / "checkpoint.jsonl").write_text(
                "".join(result.model_dump_json() + "\n" for result in results), encoding="utf-8"
            )
        finally:
            active_budget.reset(context)
            if budget:
                (args.out / "spend.json").write_text(
                    json.dumps(budget.report(), indent=2), encoding="utf-8"
                )
        report = summarize(rows, results, args.dataset)
        save_report(report, results, args.out)
        print(
            json.dumps({key: value for key, value in report.items() if key != "scores"}, indent=2)
        )
    elif args.command == "rebaseline":
        from .rebaseline import freeze

        freeze(args.candidate, args.baseline, args.reason, args.confirm)
        print("Explicit regression baseline written; label review status unchanged")
    elif args.command == "gate":
        failures = gate(
            json.loads(args.baseline.read_text()), json.loads(args.candidate.read_text())
        )
        print(json.dumps({"gate": "BLOCK" if failures else "PASS", "reasons": failures}, indent=2))
        raise SystemExit(bool(failures))
    elif args.command == "judge":
        from .spend import active_budget, budget_for_run

        if args.backend == "llm" and args.budget_usd is None:
            parser.error("Live judging requires --budget-usd")
        budget = (
            budget_for_run(args.budget_ledger, args.budget_usd)
            if args.budget_usd is not None
            else None
        )
        context = active_budget.set(budget)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        try:
            results = [
                Result.model_validate_json(line)
                for line in args.predictions.read_text(encoding="utf-8").splitlines()
            ]
            source = {case.input.case_id: case.input for case in cases(None, args.dataset)}
            with args.out.open("w", encoding="utf-8") as target:
                for result in results[:50]:
                    verdict = judge(source[result.input_id], result, args.backend)
                    target.write(json.dumps(verdict) + "\n")
                    target.flush()
            print(
                f"Wrote {min(50, len(results))} {args.backend} verdicts; no human agreement implied"
            )
        finally:
            active_budget.reset(context)
            if budget:
                args.out.with_suffix(".spend.json").write_text(
                    json.dumps(budget.report(), indent=2), encoding="utf-8"
                )
    elif args.command == "calibrate":
        print(
            json.dumps(
                calibrate(
                    [json.loads(line) for line in args.verdicts.read_text().splitlines()],
                    args.labels,
                ),
                indent=2,
            )
        )
    elif args.command == "simulate":
        initialize()
        conversations = [
            simulate(Agent(), case, args.customer) for case in cases() if case.customer_reply
        ]
        print(json.dumps(conversations, indent=2))


if __name__ == "__main__":
    main()
