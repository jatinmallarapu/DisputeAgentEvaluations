"""Compare the pilot projection with recorded attempt costs; unknown charges stay unknown."""

import json
from pathlib import Path

root = Path("runs/manual")
projection = json.loads((root / "projection.json").read_text(encoding="utf-8"))
path = root / "evaluation/predictions.jsonl"
if not path.exists():
    path = root / "evaluation/checkpoint.jsonl"
rows = (
    [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    if path.exists()
    else []
)
attempts = [attempt for row in rows for attempt in row.get("model_attempts", [])]
unknown = sum(a.get("cost_usd") is None for a in attempts)
known = sum(a.get("cost_usd") or 0 for a in attempts)
report = {
    "projected_usd": projection["projected_cost_usd"],
    "recorded_known_cost_usd": known,
    "unknown_cost_attempts": unknown,
    "processed_cases": len(rows),
    "successful_model_outputs": sum(a.get("status") == "success" for a in attempts),
    "failure_kinds": sorted({a.get("error_kind") for a in attempts if a.get("error_kind")}),
    "http_status_codes": sorted(
        {a.get("http_status_code") for a in attempts if a.get("http_status_code") is not None}
    ),
    "model_requests": len(attempts),
    "complete": (root / "evaluation/summary.json").exists(),
    "ratio_to_projection": known / projection["projected_cost_usd"]
    if not unknown and rows and (root / "evaluation/summary.json").exists()
    else None,
    "next_step": "Inspect this pilot and cumulative spend before manually launching another run",
}
(root / "cost-audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2))
