"""Export blind triage tasks and explanation hashes without filling any human labels."""

import argparse
import json
from pathlib import Path

from dispute_evals.evaluation import cases
from dispute_evals.judge import result_hash
from dispute_evals.models import Result
from dispute_evals.store import initialize, lookup

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("predictions", type=Path)
args = parser.parse_args()
initialize()
results = {
    r.input_id: r
    for r in (
        Result.model_validate_json(line) for line in args.predictions.read_text().splitlines()
    )
}
tasks = []
for case in cases():
    try:
        transaction = lookup(case.input.transaction_id).model_dump()
    except LookupError:
        transaction = None
    result = results[case.input.case_id]
    tasks.append(
        {
            "input": case.input.model_dump(),
            "transaction": transaction,
            "fault": case.fault,
            "decision": result.decision.model_dump(),
            "result_sha256": result_hash(result),
            "human_triage_label": None,
            "human_explanation_score": None,
            "reviewer": None,
        }
    )
out = Path("reviews/private/review-packet.json")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(tasks, indent=2) + "\n", encoding="utf-8")
print(f"Prepared {len(tasks)} blind triage tasks at {out}; expected dataset labels are omitted.")
