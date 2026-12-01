# Manual model comparisons

No paid run has been triggered. The workflow runs only through workflow_dispatch.
Open Actions → Manual model comparison → Run workflow; choose main and start with
DeepSeek V4.1 Flash 1017, prices 0.02 / 0.20 and case_limit 10. Inputs are validated against
the free live catalog before any paid request. No .env is created or read.

The ten cases are a fixed balanced prefix (two per category), mixing template and
narrative cases. A limit of 250 includes all 150 original candidates and 100 holdout
drafts. Smaller runs are pilots, not full-dataset scores. Every artifact includes
selected cases, predictions, summary, projection and cumulative spend. Missing
provider usage is unknown, not zero; uncertain reservations remain charged to budget.

## Approved models and planning estimate (2026-12-01)

| Model ID | Input $/M | Output $/M | Reasoning | Output allowance |
|---|---:|---:|---|---:|
| anthropic/claude-haiku-5.5 | 0.10 | 0.50 | none | 700 |
| google/gemini-3.5-flash-lite | 0.30 | 2.50 | minimal (mandatory) | 2,048 |
| deepseek/deepseek-v4.1-flash-1017 | 0.02 | 0.20 | none | 700 |
| anthropic/claude-sonnet-5.5 | 2.00 | 10.00 | low (mandatory) | 4,096 |

Source: https://openrouter.ai/api/v1/models. Canonical version slugs are frozen in
configs/actions-models.json; no latest alias is selected. Models that do not support
temperature omit it. Reasoning and output allowance are recorded per attempt.
Reasoning exclusion hides traces; it does not disable thinking or its billing.

Assume 1,000 input tokens per classification, 200 output tokens for reasoning-off
models and 1,000 output tokens INCLUDING reasoning for mandatory-reasoning models.
Across 250 cases per model: Haiku $0.050, Gemini $0.700, DeepSeek $0.015, Sonnet $3.000.
Fifty Sonnet judge calls at 1,500 input / 1,000 output add $0.650. Total: **$4.415**;
a separate 10-case DeepSeek pilot adds $0.0006, for **$4.4156 projected total**.
These are unmeasured planning assumptions; the output allowances are caps rather
than assumed output lengths. Unknown bills remain reserved and the shared $10 cap
stops the next request before transmission when its reservation will not fit.

Start with DeepSeek, 0.02 / 0.20, ten cases and v4. Wait for cost-audit.json before
starting another manual run. No full study is triggered automatically.

## Shared spending boundary

The job serializes under dispute-model-study-shared-budget. Before each paid request,
a reservation is committed to model-comparison-budget.json on the dedicated
model-comparison-budget branch using github.token. A SHA compare-and-swap rejects
competing writes. A failed write prevents the paid request. The $10 cap is cumulative
across runs and attempts; it does not reset when artifacts expire or a job fails.
Do not delete or reset this branch. Unknown bills keep their full reservation.
OpenRouter-reported usage.cost takes precedence over token estimates when present.
Reasoning uses the approved setting above; provider routing requires parameter support and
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

## Versioned clarification policy

v4 is the manual comparison default. It inherits v3 transaction evidence guards and
requires caller-confirmed issue selection only for detected multiple allegation types. Customer
text and model-generated fields cannot set this internal confirmation argument.
The public demo queue does not expose confirmation, so eligible duplicate requests
retain their v3 recommendation when only one allegation type is detected. The
initial blanket-confirmation implementation over-escalated eleven original cases
and has been corrected. This is a policy guard, not improved classification.

The v3 baseline is preserved. A separate v4 baseline is created only with:

```sh
python -m dispute_evals.cli rebaseline runs/v4-study/template-v4/summary.json --baseline artifacts/v4-baseline.json --reason "Approved clarification boundary" --confirm
```

The command validates full predictions and data/code identities and records its
reason and previous baseline hash. Evaluation and report collection never silently
re-baseline. Human label verification remains pending.

The mixed-issue detector is a transparent English pattern set in clarification.py.
It does not read expected labels, case IDs, receipts or transaction metadata. It
can miss unseen paraphrases, other languages and multiple incidents of the same
type; it can over-escalate quoted or negated phrases. Zero flagged refunds on this
finite draft set is not a general safety guarantee. Future semantic detection
requires independent multi-issue labels and measured precision/recall.

## Exact dispatch inputs and run order

Every full run uses v4 and exactly the same 250 frozen cases: all 150 original
candidate_eval cases plus all 100 holdout_candidate cases, without duplicates.
The ten-case pilot is only a plumbing/cost check; do not treat it as a full score.

| Order | model_id | input_price_per_million | output_price_per_million | case_limit |
|---|---|---:|---:|---:|
| Pilot | deepseek/deepseek-v4.1-flash-1017 | 0.02 | 0.20 | 10 |
| 1 | deepseek/deepseek-v4.1-flash-1017 | 0.02 | 0.20 | 250 |
| 2 | anthropic/claude-haiku-5.5 | 0.10 | 0.50 | 250 |
| 3 | google/gemini-3.5-flash-lite | 0.30 | 2.50 | 250 |
| 4 | anthropic/claude-sonnet-5.5 | 2.00 | 10.00 | 250 |

Run the pilot first and inspect cost-audit.json. Then manually run full evaluations
one at a time, checking recorded cost and provider Activity before the next run.
No workflow launches another model automatically. The shared cap remains $10.

## Trigger the fifty Sonnet judge calls separately

After one full 250-case model run completes, open Actions → Manual Sonnet judge →
Run workflow. Set source_run_id to that completed run's numeric ID and
source_artifact_name to the exact artifact name shown on its page, for example
model-comparison-RUN_ID-1 (the last number is the attempt). Use a completed DeepSeek
full run as the first calibration source; a ten-case pilot is rejected.

The separate manual workflow downloads that run's cached predictions and selects
the first 50 of its frozen, category-interleaved case order. It runs Sonnet 5.5,
reasoning low, output allowance 4096, prices 2.00/10.00, against those explanations.
It makes fifty judge calls total, not fifty per model, and never re-runs triage.
The planning estimate is $0.65 for those calls. Both workflows share the same
persistent $10 ledger and concurrency group. Failed judge stages retain partial
verdicts and a cumulative spend report. Do not re-run judging just to recalculate
human agreement; that calculation is offline.

Download the sonnet-judge artifact. Its review/explanation-tasks.jsonl and
review/judge-labels.jsonl contain exactly those fifty decisions and blank human
scores, with result hashes. Use this fresh packet for judge calibration: earlier
keyword-baseline review labels cannot be transferred to different LLM explanations.
Keep the 100-case blind holdout triage packet separate. No labels are automatically
marked human_verified.

## Re-grade after human review without model calls

Each model-comparison artifact includes cases.jsonl, evaluation/predictions.jsonl,
evaluation/summary.json, projection.json, cost-audit.json and spend information.
Retention is 90 days; download and retain the artifacts before expiration.

After reviewer attestations are imported with scripts/apply_review.py, run:

```sh
python scripts/regrade_offline.py --run-dir downloaded/evaluation --source-dataset downloaded/cases.jsonl --reviewed-dataset reviews/private/adjudicated-holdout.jsonl --out runs/regraded-model
python -m dispute_evals.cli calibrate downloaded-judge/verdicts.jsonl --labels completed-judge-labels.jsonl
```

The first command merges reviewed holdout labels into the frozen 250-case dataset,
reuses all saved predictions and writes new reports, including reviewed and remaining
subsets. Inputs and simulated faults must match; changing a story requires a fresh
inference run. It does not construct an agent or make HTTP/model calls. New model
cost is zero; latency/token-cost metrics still describe the original inference.
The second command computes agreement/kappa from cached judge verdicts and your
scores, also without model calls. Original reports are retained.

Reviewing 100 holdout cases does not make the other 150 labels human-verified.
Reports show verified/unreviewed counts and score the reviewed subset separately.
All four models can be re-scored against the same reviewed labels at no API cost.

## First pilot failure (run 46750219916)

The first pilot passed free configuration checks, then stopped after three
LocalProtocolError failures with zero model outputs. This is a local HTTP protocol
error, not a model quality result. The prior diagnostic did not retain the specific
header or protocol condition, so the exact cause is unconfirmed. Invalid secret
whitespace is a plausible cause, not a verified finding.

The fix strips outer paste whitespace before constructing Authorization and rejects
internal whitespace, control characters and non-ASCII token material before any
request/reservation. Error messages never include credential values. HTTP status
codes and sanitized local-header error categories are retained for future diagnosis;
raw exception/header values are not chained into public errors.

The ledger retains $0.00078624 in uncertain reservations for the three failed
attempts. Known cost is zero, actual billed cost is unconfirmed, and no projection
ratio or passing pilot is claimed. Do not reset the ledger or proceed to full runs.
The fixed pilot must be manually re-approved and re-run before cost comparison.
[Sanitized failure audit](../artifacts/pilot-46750219916/failure-audit.json).
