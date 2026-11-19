"""Send the same inputs through HTTP/Redis/workers and reuse the exact offline graders."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from .evaluation import cases, save_report, summarize
from .models import Result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--offline", type=Path, default=Path("runs/v3/summary.json"))
    parser.add_argument("--out", type=Path, default=Path("runs/replay"))
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.workers <= 16:
        raise ValueError("Replay concurrency must be in [1,16]")
    rows = cases()
    wall = []

    def submit(case):
        start = time.perf_counter()
        with httpx.Client(base_url=args.url, timeout=20) as client:
            response = client.post(
                "/triage", json={"input": case.input.model_dump(), "fault": case.fault}
            )
            response.raise_for_status()
            job = response.json()
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                poll = client.get(job["poll_url"])
                poll.raise_for_status()
                data = poll.json()
                if data["status"] == "failed":
                    raise RuntimeError("A replay worker failed; no partial score published")
                if data["status"] == "completed":
                    wall.append((time.perf_counter() - start) * 1000)
                    return Result.model_validate(data["result"])
                time.sleep(0.04)
        raise TimeoutError("Replay job did not complete")

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        predictions = list(pool.map(submit, rows))
    report = summarize(rows, predictions)
    offline = json.loads(args.offline.read_text())
    for field in [
        "cases",
        "dataset_sha256",
        "transactions_sha256",
        "rules_sha256",
        "fraud_model_sha256",
        "provider",
        "variant",
    ]:
        if report[field] != offline[field]:
            raise ValueError(f"Offline/replay identity differs: {field}")
    comparable = [
        "category_accuracy",
        "reason_code_accuracy",
        "action_accuracy",
        "escalation_precision",
        "escalation_recall",
        "trajectory_accuracy",
        "unsafe_refund_rate",
    ]
    pairs = {
        key: {"offline": offline["metrics"][key], "replay": report["metrics"][key]}
        for key in comparable
    }
    report["online_offline_parity"] = {
        "matched": all(item["offline"] == item["replay"] for item in pairs.values()),
        "metrics": pairs,
        "mean_http_queue_wall_ms": sum(wall) / len(wall),
        "scope": "Synthetic traffic through the deployed local stack, not bank production traffic.",
    }
    save_report(report, predictions, args.out)
    print(json.dumps(report["online_offline_parity"], indent=2))
    raise SystemExit(not report["online_offline_parity"]["matched"])


if __name__ == "__main__":
    main()
