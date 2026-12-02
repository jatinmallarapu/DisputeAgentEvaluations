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
spend_path = root / "evaluation/spend.json"
spend = json.loads(spend_path.read_text(encoding="utf-8")) if spend_path.exists() else {}
summary_path = root / "evaluation/summary.json"
summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
run_bound = spend.get("run_spend_or_reservations_usd", known)
projection_usd = projection["projected_cost_usd"]
reasons = []
if projection_usd > 0 and run_bound > 2 * projection_usd:
    reasons.append("run cost or retained reservation exceeded twice the projection")
if spend.get("charged_or_reserved_usd", 0) > 5:
    reasons.append("cumulative charged-or-reserved spend exceeded the $5 study stop")
if summary and summary.get("metrics", {}).get("invalid_output_rate", 0) > 0.10:
    reasons.append("invalid-output rate exceeded 10 percent")
report = {
    "projected_usd": projection_usd,
    "recorded_known_cost_usd": known,
    "run_charged_or_reserved_usd": run_bound,
    "cumulative_charged_or_reserved_usd": spend.get("charged_or_reserved_usd"),
    "unknown_cost_attempts": unknown,
    "processed_cases": len(rows),
    "successful_model_outputs": sum(a.get("status") == "success" for a in attempts),
    "failure_kinds": sorted({a.get("error_kind") for a in attempts if a.get("error_kind")}),
    "http_status_codes": sorted(
        {a.get("http_status_code") for a in attempts if a.get("http_status_code") is not None}
    ),
    "model_requests": len(attempts),
    "complete": (root / "evaluation/summary.json").exists(),
    "ratio_to_projection": run_bound / projection_usd
    if rows and summary_path.exists()
    else None,
    "stop_reasons": reasons,
    "next_step": "Stop and review before any later workflow when stop_reasons is nonempty",
}
(root / "cost-audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2))
if reasons:
    raise SystemExit(1)
