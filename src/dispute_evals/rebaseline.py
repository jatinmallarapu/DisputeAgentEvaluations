"""Require an explicit, identity-checked command before freezing a new regression baseline."""

import hashlib
import json
from pathlib import Path

from .evaluation import cases, summarize
from .models import Result


def freeze(candidate: Path, destination: Path, reason: str, confirm: bool):
    if not confirm or not reason.strip():
        raise ValueError("Re-baselining requires --confirm and a nonempty --reason")
    report = json.loads(candidate.read_text(encoding="utf-8"))
    dataset = Path(report["dataset_path"])
    rows = cases("candidate_eval" if dataset == Path("data/cases.jsonl") else None, dataset)
    results = [
        Result.model_validate_json(line)
        for line in candidate.with_name("predictions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    measured = summarize(rows, results, dataset)
    for field in (
        "variant",
        "provider",
        "cases",
        "dataset_sha256",
        "evaluated_inputs_sha256",
        "transactions_sha256",
        "rules_sha256",
        "fraud_model_sha256",
        "policy_sha256",
        "provider_sha256",
        "metrics",
    ):
        if measured[field] != report[field]:
            raise ValueError(
                "Candidate report does not match complete predictions and current inputs"
            )
    previous = (
        hashlib.sha256(destination.read_bytes()).hexdigest() if destination.exists() else None
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    destination.with_suffix(".provenance.json").write_text(
        json.dumps(
            {
                "command": "dispute-evals rebaseline",
                "candidate": candidate.as_posix(),
                "reason": reason,
                "previous_baseline_sha256": previous,
                "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
                "label_status": report["label_status"],
                "human_verification_implied": False,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
