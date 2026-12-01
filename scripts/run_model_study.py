"""Plan by default; execute only with explicit credentials, prices and a shared experiment spending cap."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def configure(env, model, prefix=""):
    values = {
        "LLM_MODEL": model["model"],
        "LLM_BASE_URL": model["base_url"],
        "LLM_OUTPUT_MODE": model["output_mode"],
        "LLM_REASONING_EFFORT": model.get("reasoning_effort", "none"),
        "LLM_MAX_TOKENS": str(model.get("max_tokens", 700)),
        "LLM_TEMPERATURE": "omit"
        if model.get("temperature") is None
        else str(model["temperature"]),
        "INPUT_PRICE_PER_MILLION": str(model["input_price"]),
        "OUTPUT_PRICE_PER_MILLION": str(model["output_price"]),
    }
    key_name = model.get("api_key_env")
    if key_name and not env.get(key_name):
        raise ValueError(
            f"Missing credential variable {key_name}; values must stay out of chat/logs"
        )
    values["LLM_API_KEY"] = env.get(key_name, "") if key_name else ""
    env.update({prefix + k: v for k, v in values.items()})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--matrix", type=Path, default=Path("configs/model-study.json"))
    p.add_argument("--env-file", type=Path)
    p.add_argument("--budget-usd", type=float)
    p.add_argument("--out", type=Path, default=Path("runs/model-study"))
    p.add_argument("--execute", action="store_true")
    args = p.parse_args()
    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    plan = [
        {
            "name": m["name"],
            "provider": "llm",
            "model": m["model"],
            "datasets": matrix["datasets"],
            "output_mode": m["output_mode"],
        }
        for m in matrix["models"]
    ]
    plan.append(
        {"name": matrix["cascade"]["name"], "provider": "cascade", "datasets": matrix["datasets"]}
    )
    if not args.execute:
        print(
            json.dumps(
                {"status": "plan_only_no_requests", "runs": plan, "budget_required": True}, indent=2
            )
        )
        return
    if args.budget_usd is None:
        p.error("--execute requires --budget-usd")
    env = dict(os.environ)
    if args.env_file:
        # Literal KEY=value parsing: never execute a shell file or expand substitutions.
        for line in args.env_file.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key.strip()):
                raise ValueError("Expected literal uppercase KEY=value entries")
            env[key.strip()] = value.strip().strip("'\"")
    by_name = {m["name"]: m for m in matrix["models"]}
    ledger = args.out / "budget.sqlite"
    args.out.mkdir(parents=True, exist_ok=True)
    statuses = []
    for job in plan:
        child = dict(env)
        if job["provider"] == "cascade":
            configure(child, by_name[matrix["cascade"]["primary"]])
            configure(child, by_name[matrix["cascade"]["fallback"]], "FALLBACK_")
        else:
            configure(child, by_name[job["name"]])
        for dataset in matrix["datasets"]:
            dest = args.out / job["name"] / Path(dataset).stem
            command = [
                sys.executable,
                "-m",
                "dispute_evals.cli",
                "evaluate",
                "--variant",
                "v4",
                "--provider",
                job["provider"],
                "--dataset",
                dataset,
                "--out",
                str(dest),
                "--budget-usd",
                str(args.budget_usd),
                "--budget-ledger",
                str(ledger),
            ]
            result = subprocess.run(command, env=child, check=False)
            statuses.append(
                {
                    "model": job["name"],
                    "dataset": dataset,
                    "complete": result.returncode == 0,
                    "directory": str(dest),
                }
            )
            (args.out / "status.json").write_text(json.dumps(statuses, indent=2), encoding="utf-8")
            if result.returncode:
                raise SystemExit(
                    "Study stopped; retain checkpoints and inspect budget/provider status. No partial headline score."
                )


if __name__ == "__main__":
    main()
