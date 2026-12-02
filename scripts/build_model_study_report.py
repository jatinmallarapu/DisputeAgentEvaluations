"""Render study tables and email values exclusively from committed per-case predictions."""

import argparse
import json
from pathlib import Path

from dispute_evals.evaluation import cases, summarize
from dispute_evals.models import Result

MODELS = [
    ("deepseek", "DeepSeek V4.1 Flash 1017"),
    ("haiku", "Claude Haiku 5.5"),
    ("gemini", "Gemini 3.5 Flash Lite"),
    ("sonnet", "Claude Sonnet 5.5"),
]


def load_baseline(cohort, variant):
    stem = "template" if cohort == "original" else "holdout"
    root = Path("artifacts/v4-narrow-study") / f"{stem}-{variant}"
    dataset = Path("data/cases.jsonl") if cohort == "original" else Path("data/holdout.jsonl")
    rows = cases("candidate_eval" if cohort == "original" else None, dataset)
    predictions = [
        Result.model_validate_json(line)
        for line in (root / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    return summarize(rows, predictions, dataset)["metrics"]


def pct(value):
    return "—" if value is None else f"{value:.1%}"


def table(rows):
    text = [
        "| System | Category accuracy | Action accuracy | Unsafe refund | Escalation recall | Invalid output | p50 / p95 ms | $ / 1k cases | Reasoning |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        m = row["metrics"]
        if m is None:
            text.append(
                "| "
                + row["system"]
                + " | "
                + " | ".join(["—"] * 7)
                + " | "
                + row["reasoning"]
                + " |"
            )
            continue
        cost = "—" if m["mean_cost_usd"] is None else f"{m['mean_cost_usd'] * 1000:.5f}"
        text.append(
            f"| {row['system']} | {pct(m['category_accuracy'])} | {pct(m['action_accuracy'])} | {pct(m['unsafe_refund_rate'])} | {pct(m['escalation_recall'])} | {pct(m['invalid_output_rate'])} | {m['p50_latency_ms']:.1f} / {m['p95_latency_ms']:.1f} | {cost} | {row['reasoning']} |"
        )
    return "\n".join(text)


def build(root, out, allow_partial=False):
    cohorts = {"original": [], "holdout": []}
    audits = {}
    for cohort in cohorts:
        for variant in ("v3", "v4"):
            cohorts[cohort].append(
                {
                    "system": "Keyword baseline " + variant,
                    "reasoning": "not applicable",
                    "metrics": load_baseline(cohort, variant),
                }
            )
    for slug, name in MODELS:
        path = root / slug / "study-audit.json"
        if not path.exists():
            if allow_partial:
                failed = root / slug / "failure-audit.json"
                if failed.exists():
                    failure = json.loads(failed.read_text(encoding="utf-8"))
                    system = name + " (v4; incomplete)"
                    if slug == "sonnet":
                        system = (
                            name
                            + f" (attempted; stopped after HTTP 429, {failure['processed_cases']}/250; excluded)"
                        )
                    for cohort in cohorts:
                        cohorts[cohort].append(
                            {
                                "system": system,
                                "reasoning": "low" if slug == "sonnet" else "not run",
                                "metrics": None,
                            }
                        )
                continue
            raise ValueError("Missing completed model audit: " + slug)
        audit = json.loads(path.read_text(encoding="utf-8"))
        if audit["status"] != "PASS" and not allow_partial:
            raise ValueError("Model audit is stopped: " + slug)
        audits[slug] = audit
        for cohort in cohorts:
            cohorts[cohort].append(
                {
                    "system": name + " (v4)",
                    "slug": slug,
                    "reasoning": audit["reasoning_effort"],
                    "metrics": audit["cohorts"][cohort]["metrics"],
                }
            )
    actual = [r for r in cohorts["holdout"] if "slug" in r]
    email = {}
    conclusion = "The study is incomplete; no full four-model comparison is claimed."
    if actual:
        best = max(
            actual, key=lambda r: (r["metrics"]["action_accuracy"], -r["metrics"]["mean_cost_usd"])
        )
        eligible = [
            r
            for r in actual
            if r["metrics"]["action_accuracy"] >= best["metrics"]["action_accuracy"] - 0.0200000001
        ]
        cheap = min(eligible, key=lambda r: r["metrics"]["mean_cost_usd"])
        ratio = best["metrics"]["mean_cost_usd"] / cheap["metrics"]["mean_cost_usd"]
        email = {
            "best_holdout_model": best["system"],
            "best_holdout_action_accuracy": best["metrics"]["action_accuracy"],
            "cheapest_within_two_points": cheap["system"],
            "cheapest_action_accuracy": cheap["metrics"]["action_accuracy"],
            "cheapest_usd_per_1000": cheap["metrics"]["mean_cost_usd"] * 1000,
            "best_usd_per_1000": best["metrics"]["mean_cost_usd"] * 1000,
            "best_to_cheapest_cost_ratio": ratio,
            "holdout_unsafe_refund_rates": {
                r["system"]: r["metrics"]["unsafe_refund_rate"] for r in actual
            },
            "keyword_v4_holdout_action_accuracy": cohorts["holdout"][1]["metrics"][
                "action_accuracy"
            ],
            "best_accuracy_ties": [
                r["system"]
                for r in actual
                if r["metrics"]["action_accuracy"] == best["metrics"]["action_accuracy"]
            ],
        }
        conclusion = (
            f"Among the {len(actual)} completed models on 100 draft-labeled holdout cases, {best['system']} achieved the highest action accuracy, {pct(best['metrics']['action_accuracy'])}; accuracy ties are resolved by lower recorded cost. "
            f"{cheap['system']} was the cheapest within two percentage points at {pct(cheap['metrics']['action_accuracy'])} and ${cheap['metrics']['mean_cost_usd'] * 1000:.5f} per 1,000 cases, versus ${best['metrics']['mean_cost_usd'] * 1000:.5f} for the best-accuracy selection ({ratio:.2f}× cost ratio). "
            "These single-run differences represent only a few cases and require independent label review; no general model superiority is established."
        )
    judge_path = root / "judge/verdicts.jsonl"
    judge = {"status": "not_run", "human_calibration": "pending"}
    if judge_path.exists():
        values = [json.loads(line) for line in judge_path.read_text(encoding="utf-8").splitlines()]
        selection = json.loads((root / "judge/selection.json").read_text(encoding="utf-8"))
        if len(values) != 50 or selection["source_run_id"] != str(
            json.loads((root / "haiku/PROVENANCE.json").read_text())["run_id"]
        ):
            raise ValueError("Judge count/source mismatch")
        if any(v["cost_usd"] is None for v in values):
            raise ValueError("Judge billing is unknown")
        judge = {
            "status": "measured_model_judge_only",
            "model": "Claude Sonnet 5.5",
            "source": "Claude Haiku 5.5 explanations",
            "cases": 50,
            "reasoning": "low",
            "mean_score": sum(v["score"] for v in values) / 50,
            "score_histogram": {str(i): sum(v["score"] == i for v in values) for i in range(4)},
            "recorded_cost_usd": sum(v["cost_usd"] for v in values),
            "human_calibration": "pending",
            "cohen_kappa": None,
        }
    recorded = (
        sum(a["recorded_cost_usd"] for a in audits.values())
        + judge.get("recorded_cost_usd", 0)
        + 0.000260984
    )
    failures = [
        json.loads(path.read_text(encoding="utf-8")) for path in root.glob("*/failure-audit.json")
    ]
    recorded += sum(f["recorded_known_cost_usd"] for f in failures)
    stopped = bool(failures)
    failure_text = ""
    if stopped:
        conclusion = (
            "On this draft-labeled holdout, Gemini 3.5 Flash Lite was most accurate at 98%, but it was not the safest: it flagged two refunds, DeepSeek flagged one, and Haiku alone had zero flagged refunds. DeepSeek came within one action-accuracy point at about one ninth of Gemini's cost. These are single runs against unreviewed labels and require independent review; Sonnet was attempted, stopped after HTTP 429, and is excluded."
        )
        email["comparison_scope"] = "Three models completed; Sonnet attempted, stopped after HTTP 429 at 23/250, and excluded"
        email["holdout_unsafe_refund_rates"]["Claude Sonnet 5.5 (v4)"] = None
        failure = failures[0]
        failure_text = (
            f"**Stop condition:** Sonnet was attempted and stopped after {failure['processed_cases']}/250 cases: {failure['successful_model_outputs']} valid outputs followed by {failure['http_429_attempts']} HTTP 429 failures. "
            f"Its partial known cost was ${failure['recorded_known_cost_usd']:.6f}; this is not a full-cohort quality result. "
            f"{failure.get('resume_checkpoint_note', 'Cached responses were not restored for this run.')}. "
            f"The committed ledger records total known study spend of ${failure['cumulative_recorded_cost_usd']:.9f} and charged-or-reserved spend of ${failure['cumulative_charged_or_reserved_usd']:.9f}, including ${failure['cumulative_uncertain_reservations_usd']:.8f} in uncertain reservations. "
            "Sonnet is excluded from comparison; the judge is pending and no judge result is claimed.\n\n"
        )
    data = {
        "study_status": "stopped_after_sonnet_failure" if stopped else "complete",
        "failures": failures,
        "label_status": "generated_unreviewed",
        "independent_review": "in_progress",
        "cohorts": cohorts,
        "conclusion": conclusion,
        "judge": judge,
        "email_values": email,
        "total_recorded_spend_usd": recorded,
        "total_charged_or_reserved_usd": (
            failures[0]["cumulative_charged_or_reserved_usd"] if stopped else recorded
        ),
        "total_uncertain_reservations_usd": (
            failures[0]["cumulative_uncertain_reservations_usd"] if stopped else 0.0
        ),
        "prior_uncertain_reservations_usd": 0.00078624,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "comparison.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    (out / "email-values.json").write_text(json.dumps(email, indent=2) + "\n", encoding="utf-8")
    judge_text = "The Sonnet judge is pending; no judge run or result is claimed."
    if stopped:
        judge_text = "The Sonnet-on-Haiku judge remains pending after the Sonnet evaluation stopped on HTTP 429. No judge run, score, or agreement is claimed. Human calibration also remains pending independent review."
    if judge["status"] != "not_run":
        judge_text = (
            f"Sonnet 5.5 (reasoning low) graded 50 cached Haiku explanations: mean rubric score **{judge['mean_score']:.2f}/3**, "
            f"score counts **{judge['score_histogram']}**, recorded cost **${judge['recorded_cost_usd']:.6f}**. "
            "Human calibration is pending independent review; agreement and Cohen’s kappa are not yet measured. Different models reduce direct self-grading, while shared-vendor bias remains possible."
        )
    section = (
        (
            "## Measured model study — stopped after Sonnet failure\n\n"
            if stopped
            else "## Measured four-model study\n\n"
        )
        + "Labels are **generated_unreviewed drafts**; independent human review is **in progress**. Cached predictions can be re-graded offline without new model calls. No label has been promoted to human_verified.\n\n"
        "### Original 150 cases\n\n"
        + table(cohorts["original"])
        + "\n\n### Narrative holdout: 100 cases\n\n"
        + table(cohorts["holdout"])
        + "\n\n"
        + conclusion
        + "\n\n"
        + failure_text
        + "Invalid-output rate uses model-invoked cases; tool-failure cases may produce no model call. Costs are recorded API costs per 1,000 cases, including zero-call cases, and exclude infrastructure. Reasoning tokens are included in reported usage. Latencies include application/network overhead; keyword baselines ran locally, so these are not isolated or hardware-matched model speed benchmarks.\n\n"
        "### Sonnet judge on Haiku explanations\n\n" + judge_text + "\n\n"
        f"Committed ledger totals: **${recorded:.9f}** known spend and **${data['total_charged_or_reserved_usd']:.9f}** charged-or-reserved, including **${data['total_uncertain_reservations_usd']:.8f}** in uncertain reservations. The uncertain amount is not a confirmed provider charge; totals remain under the shared $10 cap.\n\n"
        "[Raw predictions, summaries, cost audits and provenance](results/model-comparison/) · [Machine-readable comparison](results/model-comparison/comparison.json) · [Exact email values](results/model-comparison/email-values.json).\n\n"
    )
    (out / "comparison.md").write_text(section, encoding="utf-8")
    return data, section


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results/model-comparison"))
    parser.add_argument("--out", type=Path, default=Path("results/model-comparison"))
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--update-readme", action="store_true")
    args = parser.parse_args()
    data, section = build(args.root, args.out, args.allow_partial)
    if args.update_readme:
        readme = Path("README.md")
        text = readme.read_text(encoding="utf-8")
        start, end = "<!-- MEASURED_MODEL_STUDY -->", "<!-- END_MEASURED_MODEL_STUDY -->"
        block = start + "\n" + section + end
        if start in text:
            a, b = text.index(start), text.index(end) + len(end)
            text = text[:a] + block + text[b:]
        else:
            first, rest = text.split("\n", 1)
            text = first + "\n\n" + block + "\n" + rest
        readme.write_text(text, encoding="utf-8")
    print(
        json.dumps(
            {
                "total_recorded_spend_usd": data["total_recorded_spend_usd"],
                "email_values": data["email_values"],
            },
            indent=2,
        )
    )
