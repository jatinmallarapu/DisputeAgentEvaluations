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
    evaluate.add_argument("--variant", choices=["v1", "v2", "v3"], default="v3")
    evaluate.add_argument("--provider", choices=["reference", "llm"], default="reference")
    evaluate.add_argument("--out", type=Path, default=Path("runs/latest"))
    check = sub.add_parser("gate")
    check.add_argument("candidate", type=Path)
    check.add_argument("--baseline", type=Path, default=Path("artifacts/baseline.json"))
    grading = sub.add_parser("judge")
    grading.add_argument("predictions", type=Path)
    grading.add_argument("--backend", choices=["rubric", "llm"], default="rubric")
    grading.add_argument("--out", type=Path, default=Path("runs/verdicts.jsonl"))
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
        initialize()
        agent = Agent()
        rows = cases()
        results = [agent.run(case.input, args.variant, args.provider, case.fault) for case in rows]
        report = summarize(rows, results)
        save_report(report, results, args.out)
        print(
            json.dumps({key: value for key, value in report.items() if key != "scores"}, indent=2)
        )
    elif args.command == "gate":
        failures = gate(
            json.loads(args.baseline.read_text()), json.loads(args.candidate.read_text())
        )
        print(json.dumps({"gate": "BLOCK" if failures else "PASS", "reasons": failures}, indent=2))
        raise SystemExit(bool(failures))
    elif args.command == "judge":
        results = [
            Result.model_validate_json(line) for line in args.predictions.read_text().splitlines()
        ]
        source = {case.input.case_id: case.input for case in cases()}
        verdicts = [judge(source[result.input_id], result, args.backend) for result in results[:50]]
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("".join(json.dumps(row) + "\n" for row in verdicts), encoding="utf-8")
        print(f"Wrote {len(verdicts)} {args.backend} verdicts; no human agreement implied")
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
