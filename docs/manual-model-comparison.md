# Manual model comparisons

No paid run has been triggered. The workflow runs only through workflow_dispatch.
Open Actions → Manual model comparison → Run workflow; choose main and start with
Gemini Flash Lite, prices 0.10 / 0.40 and case_limit 10. Inputs are validated against
the free live catalog before any paid request. No .env is created or read.

The ten cases are a fixed balanced prefix (two per category), mixing template and
narrative cases. A limit of 250 includes all 150 original candidates and 100 holdout
drafts. Smaller runs are pilots, not full-dataset scores. Every artifact includes
selected cases, predictions, summary, projection and cumulative spend. Missing
provider usage is unknown, not zero; uncertain reservations remain charged to budget.

## Versioned models and planning estimate (2026-12-01)

| Model ID | Input $/M | Output $/M | Reasoning | 10-case projection | 250-case projection |
|---|---:|---:|---|---:|---:|
| anthropic/claude-haiku-4.5 | 1.00 | 5.00 | none | $0.0200 | $0.5000 |
| google/gemini-2.5-flash-lite | 0.10 | 0.40 | none | $0.0018 | $0.0450 |
| deepseek/deepseek-chat-v3.1 | 0.25 | 0.95 | none | $0.0044 | $0.1100 |
| anthropic/claude-sonnet-4.5 | 3.00 | 15.00 | none | $0.0600 | $1.5000 |

Source: https://openrouter.ai/api/v1/models. Canonical model versions and reasoning
metadata are frozen in configs/actions-models.json; no latest alias is selected.
The estimate assumes 1,000 input / 200 output tokens per invoked classification.
All four full evaluations: $2.155. Fifty Sonnet judge calls at 1,500 input / 250 output
add $0.4125: **$2.5675 projected total**, or **$2.5693 including a separate Flash Lite
10-case pilot**. These are assumptions, not measured bills or guaranteed run times.
Calls skipped by transaction/tool guards cost nothing. After the first pilot, compare
actual model_attempt costs and token counts with projection.json before continuing.

## Shared spending boundary

The job serializes under dispute-model-study-shared-budget. Before each paid request,
a reservation is committed to model-comparison-budget.json on the dedicated
model-comparison-budget branch using github.token. A SHA compare-and-swap rejects
competing writes. A failed write prevents the paid request. The $10 cap is cumulative
across runs and attempts; it does not reset when artifacts expire or a job fails.
Do not delete or reset this branch. Unknown bills keep their full reservation.
OpenRouter-reported usage.cost takes precedence over token estimates when present.
Reasoning is explicitly disabled; provider routing requires parameter support and
caps token prices. A failed or malformed generation is still counted and billed.

All later judge runs must use DISPUTE_SHARED_BUDGET=github, GH_TOKEN=github.token,
the same concurrency group and --budget-usd 10. No judge calls are launched by this
workflow. An account-side OpenRouter key spending limit is the final safeguard for
charges outside this controlled workflow; repository code cannot govern other users
of the same key or provider-side billing anomalies. Do not raise the repository cap.

## Human review

The requested packet contains 100 holdout triage tasks and 50 explanation/judge-label
rows. All human fields are blank, and draft labels remain generated_unreviewed.
Use scripts/prepare_review.py with the holdout predictions. Do not inspect proposed
labels before independent triage review. Label import requires explicit independent
human attestation; no model-produced answer is promoted automatically.

## Results publication

Do not add invented LLM scores. After downloading completed run artifacts, compare
matching selected cases and code/data identities with scripts/compare_models.py.
The README table includes category/action accuracy, unsafe refund rate, escalation
recall, invalid-output rate, p50/p95 latency and USD per 1,000 cases. Only then write
a two-to-three-sentence cost/quality conclusion with sample-size caveats. Judge
calibration remains pending independent labels and a real Sonnet judge run.
