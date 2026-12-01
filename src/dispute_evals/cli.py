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
        results = []
        args.out.mkdir(parents=True, exist_ok=True)
        try:
            consecutive_errors = 0
            with (args.out / "checkpoint.jsonl").open("w", encoding="utf-8") as checkpoint:
                for case in rows:
                    result = agent.run(case.input, args.variant, args.provider, case.fault)
                    results.append(result)
                    checkpoint.write(result.model_dump_json() + "\n")
                    checkpoint.flush()
                    consecutive_errors = (
                        consecutive_errors + 1
                        if result.model_attempts
                        and all(a.status == "provider_error" for a in result.model_attempts)
                        else 0
                    )
                    if consecutive_errors >= 3:
                        raise RuntimeError(
                            "Three consecutive provider failures; stopped without a partial headline report"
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
