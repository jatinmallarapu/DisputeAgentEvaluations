"""Verify the exact prior Sonnet artifact before any resumed model request."""

import json
import os
from pathlib import Path

from dispute_evals.models import Result


def main():
    run_id = os.environ.get("INPUT_RESUME_RUN_ID", "")
    artifact = os.environ.get("INPUT_RESUME_ARTIFACT_NAME", "")
    prefix = f"model-comparison-{run_id}-"
    if (
        not run_id.isdigit()
        or not artifact.startswith(prefix)
        or not artifact[len(prefix) :].isdigit()
    ):
        raise SystemExit("Resume artifact identity does not match the approved source run")
    source = Path("runs/prior-sonnet")
    prior_cases = [json.loads(line) for line in (source / "cases.jsonl").read_text().splitlines()]
    current_cases = [json.loads(line) for line in Path("runs/manual/cases.jsonl").read_text().splitlines()]
    if prior_cases != current_cases or len(prior_cases) != 250:
        raise SystemExit("Resume cases differ from the original frozen 250-case dataset")
    projection = json.loads((source / "projection.json").read_text())
    if projection.get("model_id") != "anthropic/claude-sonnet-5.5":
        raise SystemExit("Resume checkpoint belongs to a different model")
    checkpoint = source / "evaluation/checkpoint.jsonl"
    results = [Result.model_validate_json(line) for line in checkpoint.read_text().splitlines()]
    if len(results) != 23 or len({result.input_id for result in results}) != 23:
        raise SystemExit("Expected 23 unique prior checkpoint cases")
    successes = sum(
        any(attempt.status == "success" for attempt in result.model_attempts)
        for result in results
    )
    failures = [attempt for result in results for attempt in result.model_attempts if attempt.status == "provider_error"]
    if successes != 20 or len(failures) != 3 or any(attempt.http_status_code != 429 for attempt in failures):
        raise SystemExit("Checkpoint does not match the approved 20-success/3-rate-limit resume")
    if any(
        attempt.model != "anthropic/claude-sonnet-5.5"
        for result in results
        for attempt in result.model_attempts
    ):
        raise SystemExit("Checkpoint contains outputs from an unexpected model")
    print(json.dumps({"status": "validated", "cached_successes": successes, "to_retry_or_run": 230}))


if __name__ == "__main__":
    main()
