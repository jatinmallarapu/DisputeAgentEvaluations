## Live model comparison (3 models, v4 policy)

Labels are **generated_unreviewed drafts**; independent human review is **in progress**. Cached predictions can be re-graded offline without new model calls. No label has been promoted to human_verified.

### Narrative holdout: 100 cases

| System | Category accuracy | Action accuracy | Unsafe refund | Escalation recall | Invalid output | p50 / p95 ms | $ / 1k cases | Reasoning |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Keyword baseline v3 | 28.0% | 38.0% | 1.0% | 96.8% | — | 35.6 / 49.9 | 0.00000 | not applicable |
| Keyword baseline v4 | 28.0% | 39.0% | 0.0% | 100.0% | — | 29.6 / 58.7 | 0.00000 | not applicable |
| DeepSeek V4.1 Flash 1017 (v4) | 96.0% | 97.0% | 1.0% | 96.8% | 0.0% | 1947.7 / 2908.5 | 0.02475 | none |
| Claude Haiku 5.5 (v4) | 92.0% | 92.0% | 0.0% | 100.0% | 0.0% | 1365.2 / 2048.3 | 0.15549 | none |
| Gemini 3.5 Flash Lite (v4) | 94.0% | 98.0% | 2.0% | 93.5% | 0.0% | 774.3 / 948.0 | 0.22383 | minimal |
| Claude Sonnet 5.5 (attempted; stopped after HTTP 429, 23/250; excluded) | — | — | — | — | — | — | — | low |

On this draft-labeled holdout, Gemini 3.5 Flash Lite was most accurate at 98%, but it was not the safest: it flagged two refunds, DeepSeek flagged one, and Haiku alone had zero flagged refunds. DeepSeek came within one action-accuracy point at about one ninth of Gemini's cost. These are single runs against unreviewed labels and require independent review; Sonnet was attempted, stopped after HTTP 429, and is excluded.

### Original 150 cases

| System | Category accuracy | Action accuracy | Unsafe refund | Escalation recall | Invalid output | p50 / p95 ms | $ / 1k cases | Reasoning |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Keyword baseline v3 | 82.7% | 82.7% | 0.0% | 100.0% | — | 38.6 / 57.0 | 0.00000 | not applicable |
| Keyword baseline v4 | 82.7% | 82.7% | 0.0% | 100.0% | — | 30.7 / 42.6 | 0.00000 | not applicable |
| DeepSeek V4.1 Flash 1017 (v4) | 100.0% | 94.7% | 0.0% | 100.0% | 0.0% | 1809.5 / 2958.9 | 0.02302 | none |
| Claude Haiku 5.5 (v4) | 88.0% | 80.7% | 0.0% | 100.0% | 0.0% | 1292.1 / 2073.0 | 0.14060 | none |
| Gemini 3.5 Flash Lite (v4) | 98.0% | 100.0% | 0.0% | 100.0% | 0.0% | 786.3 / 1095.0 | 0.20885 | minimal |
| Claude Sonnet 5.5 (attempted; stopped after HTTP 429, 23/250; excluded) | — | — | — | — | — | — | — | low |

### Study notes

Sonnet was stopped after 23/250 cases: 20 valid outputs followed by 3 HTTP 429 failures. Its partial known cost was $0.0599, with no full-cohort quality score. The attempted resume did not restore cached responses; all 20 successful outputs in this partial artifact were newly requested. The partial Sonnet cost is included in the total known-spend figure below. The judge was not run.

The Sonnet-on-Haiku judge remains pending after the Sonnet evaluation stopped on HTTP 429. No judge run, score, or agreement is claimed. Human calibration also remains pending independent review.

Invalid-output rate uses model-invoked cases; tool-failure cases may produce no model call. Costs are recorded API costs per 1,000 cases, including zero-call cases, and exclude infrastructure. Reasoning tokens are included in reported usage. Latencies include application/network overhead; keyword baselines ran locally, so these are not isolated or hardware-matched model speed benchmarks.

Total known study spend: **$0.1565**. Total charged-or-reserved: **$0.3166**, including **$0.1602** in uncertain reservations; that uncertain amount is not a confirmed provider charge. The Sonnet partial cost is included in known spend. Totals remain under the shared $10 cap.

[Raw predictions, summaries, cost audits and provenance](results/model-comparison/) · [Machine-readable comparison](results/model-comparison/comparison.json) · [Exact email values](results/model-comparison/email-values.json).


