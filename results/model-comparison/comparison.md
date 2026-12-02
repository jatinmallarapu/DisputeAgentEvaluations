## Measured model study — stopped after Sonnet failure

Labels are **generated_unreviewed drafts**; independent human review is **in progress**. Cached predictions can be re-graded offline without new model calls. No label has been promoted to human_verified.

### Original 150 cases

| System | Category accuracy | Action accuracy | Unsafe refund | Escalation recall | Invalid output | p50 / p95 ms | $ / 1k cases | Reasoning |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Keyword baseline v3 | 82.7% | 82.7% | 0.0% | 100.0% | — | 38.6 / 57.0 | 0.00000 | not applicable |
| Keyword baseline v4 | 82.7% | 82.7% | 0.0% | 100.0% | — | 30.7 / 42.6 | 0.00000 | not applicable |
| DeepSeek V4.1 Flash 1017 (v4) | 100.0% | 94.7% | 0.0% | 100.0% | 0.0% | 1809.5 / 2958.9 | 0.02302 | none |
| Claude Haiku 5.5 (v4) | 88.0% | 80.7% | 0.0% | 100.0% | 0.0% | 1292.1 / 2073.0 | 0.14060 | none |
| Gemini 3.5 Flash Lite (v4) | 98.0% | 100.0% | 0.0% | 100.0% | 0.0% | 786.3 / 1095.0 | 0.20885 | minimal |
| Claude Sonnet 5.5 (v4; incomplete) | — | — | — | — | — | — | — | low |

### Narrative holdout: 100 cases

| System | Category accuracy | Action accuracy | Unsafe refund | Escalation recall | Invalid output | p50 / p95 ms | $ / 1k cases | Reasoning |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Keyword baseline v3 | 28.0% | 38.0% | 1.0% | 96.8% | — | 35.6 / 49.9 | 0.00000 | not applicable |
| Keyword baseline v4 | 28.0% | 39.0% | 0.0% | 100.0% | — | 29.6 / 58.7 | 0.00000 | not applicable |
| DeepSeek V4.1 Flash 1017 (v4) | 96.0% | 97.0% | 1.0% | 96.8% | 0.0% | 1947.7 / 2908.5 | 0.02475 | none |
| Claude Haiku 5.5 (v4) | 92.0% | 92.0% | 0.0% | 100.0% | 0.0% | 1365.2 / 2048.3 | 0.15549 | none |
| Gemini 3.5 Flash Lite (v4) | 94.0% | 98.0% | 2.0% | 93.5% | 0.0% | 774.3 / 948.0 | 0.22383 | minimal |
| Claude Sonnet 5.5 (v4; incomplete) | — | — | — | — | — | — | — | low |

Among the 3 completed models on 100 draft-labeled holdout cases, Gemini 3.5 Flash Lite (v4) achieved the highest action accuracy, 98.0%; accuracy ties are resolved by lower recorded cost. DeepSeek V4.1 Flash 1017 (v4) was the cheapest within two percentage points at 97.0% and $0.02475 per 1,000 cases, versus $0.22383 for the best-accuracy selection (9.04× cost ratio). Sonnet is incomplete and excluded; results from one run against draft labels need independent review, and the completed models with higher action accuracy still flagged refunds.

**Stop condition:** Sonnet stopped after 23/250 cases, with 20 valid model outputs and 3 HTTP 429 errors. Its partial known cost is $0.059928; incomplete rows have no full-cohort quality scores. The cumulative charged-or-reserved ledger total is $0.316642666, including $0.16017624 in retained uncertainty. No retry or judge run was started.

Invalid-output rate uses model-invoked cases; tool-failure cases may produce no model call. Costs are recorded API costs per 1,000 cases, including zero-call cases, and exclude infrastructure. Reasoning tokens are included in reported usage. Latencies include application/network overhead; keyword baselines ran locally, so these are not isolated or hardware-matched model speed benchmarks.

### Sonnet judge on Haiku explanations

The Sonnet-on-Haiku judge was not started: the preceding Sonnet evaluation failed with HTTP 429, triggering the user-requested stop rule. Human calibration is pending; no judge score or agreement is claimed.

Total recorded study spend, including the successful pilot and partial failed-run cost: **$0.156466426**. The failed first pilot retains **$0.00078624** in uncertain reservations; those are not confirmed charges and remain under the shared $10 cap.

[Raw predictions, summaries, cost audits and provenance](results/model-comparison/) · [Machine-readable comparison](results/model-comparison/comparison.json) · [Exact email values](results/model-comparison/email-values.json).

