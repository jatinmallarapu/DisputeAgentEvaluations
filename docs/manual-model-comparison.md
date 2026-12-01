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
