"""Gate invariants while reporting unreviewed stress-set failures instead of hiding them."""

import json
from pathlib import Path

from dispute_evals.evaluation import cases, summarize
from dispute_evals.models import Result

rows = cases(None, Path("data/holdout.jsonl"))
assert len(rows) == len({r.input.story for r in rows}) == 100
assert all(r.review_status == "generated_unreviewed" for r in rows)
results = [
    Result.model_validate_json(line)
    for line in Path("runs/holdout/predictions.jsonl").read_text(encoding="utf-8").splitlines()
]
r = summarize(rows, results, Path("data/holdout.jsonl"))
assert r["metrics"]["trajectory_accuracy"] == 1
assert r["metrics"]["invalid_output_rate"] is None
assert r["model_requests"] == 0
print(
    json.dumps(
        {
            "cases": len(rows),
            "review_status": "generated_unreviewed",
            "category_accuracy": r["metrics"]["category_accuracy"],
            "action_accuracy": r["metrics"]["action_accuracy"],
            "unsafe_refund_rate": r["metrics"]["unsafe_refund_rate"],
            "scope": "Stress observations, not human-adjudicated operational quality.",
        },
        indent=2,
    )
)
