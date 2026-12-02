"""Select fifty cached v4 decisions and validate Sonnet pricing before any judge call."""

import json
import os
from pathlib import Path

from actions_comparison import prepare
from prepare_review import prepare as review_packet

from dispute_evals.credentials import CredentialFormatError
from dispute_evals.evaluation import cases, fingerprint
from dispute_evals.models import Result


def select(source=Path("runs/source"), out=Path("runs/judge")):
    report = json.loads((source / "evaluation/summary.json").read_text(encoding="utf-8"))
    rows = cases(None, source / "cases.jsonl")
    predictions = [
        Result.model_validate_json(line)
        for line in (source / "evaluation/predictions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    if report["variant"] != "v4" or report["provider"] != "llm" or report["cases"] != 250:
        raise ValueError("Choose a completed 250-case v4 LLM evaluation, not a pilot")
    if report["dataset_sha256"] != fingerprint(source / "cases.jsonl"):
        raise ValueError("Source dataset was changed")
    if report["policy_sha256"] != fingerprint(Path("src/dispute_evals/agent.py")):
        raise ValueError("Source used a different v4 policy revision")
    by_id = {p.input_id: p for p in predictions}
    if len(by_id) != 250 or set(by_id) != {c.input.case_id for c in rows}:
        raise ValueError("Source predictions are incomplete")
    if any(p.variant != "v4" or p.provider != "llm" for p in predictions):
        raise ValueError("Predictions do not match the declared run")
    source_models = {
        attempt.model for prediction in predictions for attempt in prediction.model_attempts
    }
    if source_models != {"anthropic/claude-haiku-5.5"}:
        raise ValueError("The judge source must be the completed Haiku comparison")
    if (
        sum(c.split == "candidate_eval" for c in rows) != 150
        or sum(c.split == "holdout_candidate" for c in rows) != 100
    ):
        raise ValueError("Source must contain original 150 plus holdout 100")
    out.mkdir(parents=True, exist_ok=True)
    selected = rows[:50]
    (out / "cases.jsonl").write_text(
        "".join(c.model_dump_json() + "\n" for c in selected), encoding="utf-8"
    )
    (out / "predictions.jsonl").write_text(
        "".join(by_id[c.input.case_id].model_dump_json() + "\n" for c in selected), encoding="utf-8"
    )
    review_packet(out / "predictions.jsonl", out / "cases.jsonl", out / "review", count=50)
    (out / "selection.json").write_text(
        json.dumps(
            {
                "source_run_id": os.getenv("SOURCE_RUN_ID"),
                "source_cases": 250,
                "judge_cases": 50,
                "selection": "first 50 of the frozen category-interleaved full run",
                "case_ids": [c.input.case_id for c in selected],
                "model": "anthropic/claude-sonnet-5.5",
                "reasoning_effort": "low",
                "max_tokens": 4096,
                "projected_cost_usd": 0.65,
                "projection_assumption": "1500 input and 1000 output tokens including reasoning per call",
                "human_labels_completed": 0,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    try:
        select()
        # Reuse secret/base-URL/catalog checks; creates only a free planning manifest.
        prepare()
        if os.getenv("GITHUB_ENV"):
            with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as target:
                target.write("DISPUTE_ALLOCATION_USD=1.30\n")
    except CredentialFormatError as error:
        raise SystemExit(str(error)) from None
    except Exception:
        raise SystemExit(
            "Judge preflight failed; choose a complete matching v4 run and verify configuration"
        ) from None
