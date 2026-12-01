"""Compare complete runs only, using the same cases and verified per-case predictions."""

import argparse
import json
from pathlib import Path

from dispute_evals.evaluation import cases, summarize
from dispute_evals.models import Result


def compare(directories):
    groups = {}
    for directory in directories:
        report = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
        dataset = Path(report.get("dataset_path", "data/cases.jsonl"))
        split = "candidate_eval" if dataset == Path("data/cases.jsonl") else None
        rows = cases(split, dataset)
        predictions = [
            Result.model_validate_json(line)
            for line in (directory / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        measured = summarize(rows, predictions, dataset)
        for name, value in measured["metrics"].items():
            if report["metrics"].get(name) != value:
                raise ValueError(f"Summary/prediction mismatch: {directory} {name}")
        for key in (
            "dataset_sha256",
            "transactions_sha256",
            "rules_sha256",
            "fraud_model_sha256",
            "evaluated_inputs_sha256",
            "policy_sha256",
            "provider_sha256",
        ):
            if report.get(key) != measured[key]:
                raise ValueError(f"Run identity differs from current inputs: {key}")
        identity = tuple(
            measured[k]
            for k in (
                "dataset_sha256",
                "transactions_sha256",
                "rules_sha256",
                "fraud_model_sha256",
                "evaluated_inputs_sha256",
                "variant",
                "policy_sha256",
                "provider_sha256",
                "label_status",
            )
        )
        groups.setdefault(identity, []).append(
            {
                "run": directory.as_posix(),
                "provider": report["provider"],
                "model_ids": report["model_ids"],
                "output_modes": report["output_modes"],
                "reasoning_efforts": report.get("reasoning_efforts", []),
                "model_invoked_cases": report["model_invoked_cases"],
                "cases": report["cases"],
                "metrics": report["metrics"],
            }
        )
    return [{"identity": list(key), "runs": runs} for key, runs in groups.items()]


def markdown(groups):
    def value(x, percent=False):
        return "—" if x is None else f"{x * 100:.1f}%" if percent else f"{x:.4f}"

    lines = []
    for group in groups:
        lines.extend(
            [
                "",
                f"Dataset identity: {group['identity'][0][:12]} · labels: {group['identity'][-1]}",
                "",
                "| Run | Reasoning | Category | Action | Unsafe refund | Escalation recall | Invalid output¹ | p50 / p95 ms | $ / 1,000 cases² |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for row in group["runs"]:
            m = row["metrics"]
            lines.append(
                f"| {row['run']} | {', '.join(row['reasoning_efforts']) or 'not applicable'} | {value(m['category_accuracy'], True)} | {value(m['action_accuracy'], True)} | {value(m['unsafe_refund_rate'], True)} | {value(m['escalation_recall'], True)} | {value(m['invalid_output_rate'], True)} | {m['p50_latency_ms']:.1f} / {m['p95_latency_ms']:.1f} | {value(m['mean_cost_usd'] * 1000 if m['mean_cost_usd'] is not None else None)} |"
            )
    lines.extend(
        [
            "",
            "¹ Per case that actually invoked a model, including invalid primary outputs later recovered by the cascade. Keyword baseline: not applicable.",
            "² Token-price estimate unless provider-reported billing is recorded; failed requests may leave cost unknown. No infrastructure cost included.",
            "",
            "No winner is asserted without completed live runs. Compare safety and failure rates before cost; confidence-triggered routing uses uncalibrated self-reports.",
        ]
    )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directories", nargs="+", type=Path)
    p.add_argument("--out", type=Path, default=Path("artifacts/model-study"))
    p.add_argument("--update-readme", action="store_true")
    args = p.parse_args()
    result = compare(args.directories)
    text = markdown(result)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "comparison.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (args.out / "comparison.md").write_text(text, encoding="utf-8")
    if args.update_readme:
        readme = Path("README.md")
        content = readme.read_text(encoding="utf-8")
        start, end = "<!-- MODEL_STUDY -->", "<!-- END_MODEL_STUDY -->"
        if start not in content or end not in content:
            raise ValueError("README comparison markers are missing")
        a = content.index(start) + len(start)
        b = content.index(end)
        readme.write_text(content[:a] + "\n" + text + content[b:], encoding="utf-8")
    print(text)
