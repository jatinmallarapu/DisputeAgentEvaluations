"""Import explicit reviewer attestations tied to each input; never fill human labels automatically."""

import argparse
import hashlib
import json
from pathlib import Path

from dispute_evals.models import Case, Label


def apply(dataset, labels, out):
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines()]
    review = [json.loads(line) for line in labels.read_text(encoding="utf-8").splitlines()]
    by_id = {r["case_id"]: r for r in review}
    if len(by_id) != len(review) or set(by_id) != {r["input"]["case_id"] for r in rows}:
        raise ValueError("Require one completed review per source case; no partial promotion")
    for row in rows:
        case = Case.model_validate(row)
        r = by_id[case.input.case_id]
        if (
            r.get("review_type") != "independent_human"
            or not isinstance(r.get("reviewer"), str)
            or not r["reviewer"].strip()
        ):
            raise ValueError("Reviewer must explicitly attest independent human review")
        if (
            r.get("input_sha256")
            != hashlib.sha256(case.input.model_dump_json().encode()).hexdigest()
        ):
            raise ValueError("Review refers to a different input")
        row["expected"] = Label.model_validate(r.get("human_triage_label")).model_dump()
        row["review_status"] = "human_verified"
        row["reviewer_id"] = r["reviewer"]
        row["review_provenance"] = "Imported reviewer attestation; not model-generated verification"
    if out.resolve() == dataset.resolve():
        raise ValueError("Keep the draft unchanged; write a separately reviewed dataset")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", required=True, type=Path)
    p.add_argument("--labels", required=True, type=Path)
    p.add_argument("--out", type=Path, default=Path("reviews/private/adjudicated.jsonl"))
    args = p.parse_args()
    apply(args.dataset, args.labels, args.out)
