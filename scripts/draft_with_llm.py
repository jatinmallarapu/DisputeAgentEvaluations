"""Optionally generate narrative variants; never auto-promote model-written data to golden labels."""

import argparse
import json
from pathlib import Path

from dispute_evals.evaluation import cases
from dispute_evals.provider import complete

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--count", type=int, default=20)
args = parser.parse_args()
if not 1 <= args.count <= 400:
    raise ValueError("Generation budget is 1..400 narratives")
source = cases() + cases("development")
output = []
for case in source[: args.count]:
    response, incoming, outgoing, cost = complete(
        "Rewrite this entirely synthetic dispute story using different natural wording. Preserve its facts. "
        "Do not include real names, account numbers or card numbers. Return JSON with a story string.",
        {"story": case.input.story},
    )
    story = response["story"]
    if not isinstance(story, str) or not 3 <= len(story) <= 4000:
        raise ValueError("Generated story failed the input contract")
    output.append(
        {
            "source_case_id": case.input.case_id,
            "story": story,
            "review_status": "generated_unreviewed",
            "input_tokens": incoming,
            "output_tokens": outgoing,
            "cost_usd": cost,
        }
    )
path = Path("reviews/private/llm-drafts.jsonl")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text("".join(json.dumps(row) + "\n" for row in output), encoding="utf-8")
print(f"Saved {len(output)} unreviewed drafts to {path}; manual fact and label review is required.")
