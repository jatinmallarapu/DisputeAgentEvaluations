"""Freeze measured experiment reports only after all three runs have finished."""

import json
from pathlib import Path

from dispute_evals.evaluation import cases, fingerprint

reports = {v: json.loads(Path("runs", v, "summary.json").read_text()) for v in ["v1", "v2", "v3"]}
for report in reports.values():
    assert report["dataset_sha256"] == fingerprint(Path("data/cases.jsonl"))
    assert report["cases"] == len(cases())
Path("artifacts/baseline.json").write_text(
    json.dumps(reports["v3"], indent=2) + "\n", encoding="utf-8"
)
Path("artifacts/comparison.json").write_text(
    json.dumps(
        {
            "scope": "Generated unreviewed candidates; reference policies, not LLM performance.",
            "variants": reports,
        },
        indent=2,
    )
    + "\n",
    encoding="utf-8",
)
Path("docs").mkdir(exist_ok=True)
Path("docs/results.json").write_text(
    json.dumps(
        {
            "scope": "Synthetic reference regression; no human-verified golden labels or judge calibration.",
            "variants": {v: r["metrics"] for v, r in reports.items()},
        },
        indent=2,
    )
    + "\n",
    encoding="utf-8",
)
print("Saved matched reports and baseline. Re-baselining is a deliberate review action.")
