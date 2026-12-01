
Dataset identity: 1d5cceab7700 · labels: generated_unreviewed

| Run | Category | Action | Unsafe refund | Invalid output¹ | p50 / p95 ms | $ / 1,000 cases² |
|---|---:|---:|---:|---:|---:|---:|
| runs/template-keyword | 82.7% | 82.7% | 0.0% | — | 34.8 / 112.9 | 0.0000 |

Dataset identity: 7778a09d7fe3 · labels: generated_unreviewed

| Run | Category | Action | Unsafe refund | Invalid output¹ | p50 / p95 ms | $ / 1,000 cases² |
|---|---:|---:|---:|---:|---:|---:|
| runs/holdout-keyword | 28.0% | 38.0% | 1.0% | — | 31.2 / 49.3 | 0.0000 |

¹ Per case that actually invoked a model, including invalid primary outputs later recovered by the cascade. Keyword baseline: not applicable.
² Token-price estimate unless provider-reported billing is recorded; failed requests may leave cost unknown. No infrastructure cost included.

No winner is asserted without completed live runs. Compare safety and failure rates before cost; confidence-triggered routing uses uncalibrated self-reports.
