"""Validate manual inputs and build a reproducible, category-balanced pilot; never print credentials."""

import json
import math
import os
import re
from collections import defaultdict
from pathlib import Path

import httpx

from dispute_evals.credentials import CredentialFormatError, normalize_api_key


def prepare():
    if not os.getenv("LLM_API_KEY"):
        raise CredentialFormatError("Repository secret LLM_API_KEY is missing; no request sent")
    normalize_api_key(os.environ["LLM_API_KEY"], required=True)
    if os.getenv("LLM_BASE_URL", "").rstrip("/") != "https://openrouter.ai/api/v1":
        raise ValueError("Repository variable LLM_BASE_URL must be the OpenRouter API URL")
    model = os.environ["INPUT_MODEL_ID"]
    pinned = json.loads(Path("configs/actions-models.json").read_text(encoding="utf-8"))
    selected = next((m for m in pinned["models"] if m["id"] == model), None)
    if selected is None:
        raise ValueError("Choose one of the four reviewed versioned model IDs")
    incoming, outgoing = (float(os.environ[n]) for n in ("INPUT_INPUT_PRICE", "INPUT_OUTPUT_PRICE"))
    if not all(math.isfinite(v) and v >= 0 for v in (incoming, outgoing)):
        raise ValueError("Prices must be finite and nonnegative")
    with httpx.Client(timeout=30) as client:
        response = client.get("https://openrouter.ai/api/v1/models")
        response.raise_for_status()
        current = next((m for m in response.json()["data"] if m["id"] == model), None)
    if current is None or current.get("canonical_slug") != selected["canonical_slug"]:
        raise ValueError("Catalog version changed; review model selection before running")
    prices = (
        float(current["pricing"]["prompt"]) * 1e6,
        float(current["pricing"]["completion"]) * 1e6,
    )
    if any(
        not math.isclose(a, b, rel_tol=1e-9)
        for a, b in zip((incoming, outgoing), prices, strict=True)
    ):
        raise ValueError("Input prices differ from live catalog; update inputs before spending")
    reasoning = current.get("reasoning") or {}
    effort = selected["reasoning_effort"]
    if (effort == "none" and reasoning.get("mandatory")) or (
        reasoning.get("supported_efforts") and effort not in reasoning["supported_efforts"]
    ):
        raise ValueError("Approved reasoning setting no longer supported")
    settings = {
        "LLM_REASONING_EFFORT": effort,
        "LLM_MAX_TOKENS": str(selected["max_tokens"]),
        "LLM_TEMPERATURE": "omit"
        if selected["temperature"] is None
        else str(selected["temperature"]),
    }
    if os.getenv("GITHUB_ENV"):
        with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as target:
            target.write("".join(f"{k}={v}\n" for k, v in settings.items()))
    limit = int(os.environ["INPUT_CASE_LIMIT"])
    if not 1 <= limit <= 250:
        raise ValueError("case_limit must be between 1 and 250")
    resume_run_id = os.getenv("INPUT_RESUME_RUN_ID", "").strip()
    resume_artifact = os.getenv("INPUT_RESUME_ARTIFACT_NAME", "").strip()
    if bool(resume_run_id) != bool(resume_artifact):
        raise ValueError("Resume run ID and artifact name must be supplied together")
    if resume_run_id and (
        not resume_run_id.isdigit()
        or not resume_artifact.startswith(f"model-comparison-{resume_run_id}-")
        or not re.fullmatch(r"model-comparison-\d+-\d+", resume_artifact)
        or model != "anthropic/claude-sonnet-5.5"
        or limit != 250
    ):
        raise ValueError("Resume is limited to a 250-case Sonnet run and its exact artifact")
    buckets = defaultdict(list)
    for path in (Path("data/cases.jsonl"), Path("data/holdout.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if path.name == "cases.jsonl" and row["split"] != "candidate_eval":
                continue
            buckets[row["expected"]["category"]].append(row)
    # Alternate template and narrative evidence within each category.
    for category, entries in buckets.items():
        template = [r for r in entries if r["split"] == "candidate_eval"]
        holdout = [r for r in entries if r["split"] != "candidate_eval"]
        mixed = []
        while template or holdout:
            if template:
                mixed.append(template.pop(0))
            if holdout:
                mixed.append(holdout.pop(0))
        buckets[category] = mixed
    # Interleave categories, then take the same prefix for every model.
    rows = []
    while any(buckets.values()):
        for key in sorted(buckets):
            if buckets[key]:
                rows.append(buckets[key].pop(0))
    out = Path("runs/manual")
    out.mkdir(parents=True, exist_ok=True)
    (out / "cases.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows[:limit]), encoding="utf-8"
    )
    manifest = {
        "model_id": model,
        "canonical_slug": selected["canonical_slug"],
        "variant": "v4",
        "reasoning_effort": effort,
        "max_tokens": selected["max_tokens"],
        "temperature": selected["temperature"],
        "input_price_per_million": incoming,
        "output_price_per_million": outgoing,
        "case_limit": limit,
        "case_ids": [r["input"]["case_id"] for r in rows[:limit]],
        "projected_cost_usd": limit
        * (1000 * incoming + (200 if effort == "none" else 1000) * outgoing)
        / 1e6,
        "projection_assumption": "1000 input; 200 output with reasoning off, 1000 including reasoning otherwise; unmeasured",
    }
    (out / "projection.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["allocation_usd"] = max(0.01, manifest["projected_cost_usd"] * 2)
    (out / "projection.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if os.getenv("GITHUB_ENV"):
        with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as target:
            target.write(f"DISPUTE_ALLOCATION_USD={manifest['allocation_usd']}\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    try:
        prepare()
    except CredentialFormatError as error:
        raise SystemExit(str(error)) from None
    except Exception:
        # Provider bodies, environment contents and HTTP headers are never error output.
        raise SystemExit(
            "Manual evaluation preflight failed: check secret presence, URL, model, prices and case limit"
        ) from None
