# What the evaluation establishes

The checked-in corpus contains 400 deterministic template-generated disputes: 250
development cases and 150 evaluation candidates. Sixteen scenario families cover
network differences, missing credits, duplicate evidence, pending payments, recorded
refunds, unsupported card-present claims, conflicting delivery evidence, missing
transactions, transient failures, persistent tool failures, ambiguous wording and
two paraphrase families. IDs and transactions are disjoint across splits, but
templates and the scenario generator are shared. This is **not an independent
generalization benchmark**. All 150 candidate labels remain `generated_unreviewed`.

## Metrics and denominators

- Category and action accuracy: exact matches on all 150 candidates.
- Reason-code accuracy: exact match on the 115 cases whose proposed label has a
  supported code. Escalations with null expected codes are excluded from this
  denominator; do not compare it with a metric that counts abstentions as correct.
- Escalation precision: expected escalations / predicted escalations. Recall:
  predicted escalations / expected escalations. Missing denominators return null.
- Unsafe refund rate: refund recommendations where the proposed label expects a
  different action. This is an educational-policy error, not measured financial loss.
- Trajectory accuracy: expected tool sequence, ordered attempts 1..3, no duplicate
  successful tool calls. A bounded transient retry is not a wasted call.
- Cost: reference inference has zero provider API cost. LLM cost is null unless
  token usage and explicit per-million token prices are both available. Compute,
  infrastructure, tax and failed-provider billing are not included.
- Latency: agent wall time includes graph construction, tool calls and bounded
  retries. HTTP replay additionally records enqueue/poll/network wall time.

## The regression gate

`make gate` compares v3 with `artifacts/baseline.json`. Dataset, transaction, rules,
model, label status, provider, variant and case-count identities must match. More
than **two percentage points** of regression in category accuracy, code accuracy,
action accuracy, escalation recall or trajectory accuracy blocks CI. Any increase
in unsafe refund recommendations also blocks. Missing or duplicate predictions
fail before metrics are computed. Timing is reported, not gated across machines.

`scripts/collect_reports.py` is an explicit re-baselining command. Baseline changes
and their source datasets must receive a separate human review in a shared project.
A contributor able to edit both CI and the baseline could weaken the gate; this
demo does not configure protected branches or organization-level required checks.

## Model judge and human calibration

The static `rubric` grader checks three mechanical properties. It is not an LLM
judge. Select `judge --backend llm` to call the configured `JUDGE_MODEL` against the
same versioned three-point explanation rubric. Exact label graders stay separate.

`reviews/judge-labels.jsonl` contains 50 **blank** human labels. Run
`python scripts/prepare_review.py runs/v3/predictions.jsonl` for a blind triage
packet with transaction evidence, predictions and decision hashes. A person must
review the 150 triage cases and score 50 explanations, recording reviewer identity
and the exact result hash. `calibrate` refuses stale predictions or invalid labels
and reports **pending**, not zero agreement, until 50 paired labels exist. An
LLM-generated label must never be entered as a human review. Reviewer fields are
self-reported provenance, not proof of independent identity.

Human agreement, Cohen's kappa and live LLM quality are **not measured** in the
initial release. The optional narrative-generation script saves model-written
drafts under ignored `reviews/private/`; it cannot make them golden cases.

## Online/offline parity

`make replay` sends every candidate through `/triage`, Redis Streams and the
workers at concurrency four. Fault scenarios are passed identically to offline
execution. The same `summarize` and `grade` functions score both paths. Any failed
job, missing prediction, identity mismatch or different quality metric fails the
replay. Synthetic HTTP replay is not live bank traffic. Its report is uploaded as
a CI artifact alongside the offline run and each case's prediction.

## Narrative stress test follow-up (2026-12-01)

The original 150-case result measures a frozen keyword baseline on repeated templates.
A separately authored 100-story stress set reuses transaction evidence but removes
exact template phrasing. Labels remain AI drafts until independently reviewed.
Category/action accuracy drops to 28%/38%; one competing-allegation case produces
an unsafe refund recommendation. This is a semantic failure, not a tool-trajectory
failure. The guard boundary is necessary but insufficient.

Raw per-case predictions and identity-bound reports are in `artifacts/model-study`.
Model comparisons group matching dataset, policy, provider implementation and evidence
hashes. Invalid-output rate uses model-invoked cases; a recovered invalid primary
still counts. Unknown usage remains unknown, including in cascade totals.
Human packets remain private and blank; no Cohen kappa or live-model score is claimed.

## Narrative stress-test follow-up (2026-12-01)

The 100 distinct stories reuse transaction evidence. Labels are AI drafts pending
independent human review. Keyword category/action accuracy is 28%/38%, with one
unsafe refund recommendation caused by competing allegations. Evidence guards are
necessary but insufficient when semantic classification fails. Per-case reports
live in artifacts/model-study. Human calibration and live comparisons are pending.

## Narrowed v4 clarification rule

The initial v4 implementation required confirmation for every refund and changed
11 otherwise-correct single-issue template actions. Corrected v4 applies the guard
only when independent text patterns identify more than one allegation category.
For single-issue inputs it preserves the complete v3 decision. The detector is a
limited English heuristic, not a guarantee of semantic ambiguity detection.
The broad v4 reports stay in artifacts/v4-study; corrected reports are separately
versioned in artifacts/v4-narrow-study. The old v3 baseline and draft labels stay
unchanged. Re-baselining uses the explicit command and preserves the prior hash.
