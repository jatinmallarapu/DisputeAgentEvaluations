# Design decisions and operational boundaries

## Keep the agent small; make the evidence inspectable

LangGraph executes lookup → risk score → selected rules → decision. Every tool
attempt has a success flag, elapsed time and evidence identifier. Lookup failures
and exhausted risk retries terminate at human escalation. Missing records are
permanent errors; transient I/O errors receive at most three attempts with a short
backoff. There is no payment, account mutation, chargeback-filing or merchant API.
`deny` means decline a **second synthetic reimbursement** after a recorded credit;
it does not determine a customer's legal rights.

The default classifier is a deterministic reference, supporting cheap regression
checks. `--provider llm` replaces category extraction and explanation drafting with
a bounded OpenAI-compatible JSON call. Trusted transaction fields determine the
network, supported code mapping and v3 evidence guards. A fraud score is passed as
context, but is never allowed to establish authorization by itself. Low-confidence
and malformed model outputs escalate. Confidence is not statistically calibrated.

## Synthetic risk model

XGBoost was actually trained on 4,000 generated transactions and scored on 1,000
held-out rows. This data is independent of the dispute-case generator, with a
latent probabilistic target and six transaction features. It is not real fraud
data, a bank model, or an authorization classifier. The model card is
`artifacts/fraud-metrics.json`; the tiny JSON model is committed for offline replay.
Retraining can change its hash and requires explicit baseline review.

## Queue semantics

Two Redis Streams consumers process jobs in parallel. Results expire after 24h;
processing locks expire after 90s and idle pending deliveries are reclaimed after
120s. Workers check an existing result before computation and store with SET NX,
then acknowledge. Delivery is **at least once**, so a crash can repeat inference
and incur model cost; there is no exactly-once execution claim. The queue rejects
capacity overflow instead of trimming active work. Successful acknowledgements
delete the processed stream entry. Redis AOF retains queue state between restarts.

## Tracing and privacy

OpenTelemetry links API enqueue and worker execution via a trace carrier. Each
tool attempt and model classification has a span; Jaeger runs at localhost:16686.
Spans contain tool, provider, variant and attempt metadata, not customer stories,
transaction records, credentials or private model reasoning. Results are complete
synthetic artifacts in Redis and optional local evaluation files. The stack has
no authentication, TLS, tenant isolation, regulatory eligibility engine or real
bank integrations. Keep it bound to loopback; never feed it real cardholder data.

## Trade-offs

A reference policy makes CI fast and deterministic, but cannot measure model
reasoning or natural-language generalization. Optional LLM calls add ambiguity
handling at the cost of provider latency, money, privacy review and nondeterminism.
Three bounded retries reduce transient failures while increasing tail latency.
Conservative v3 guards recover escalation recall but do not resolve unfamiliar
paraphrases; unnecessary escalations remain a measurable workload cost. A lexical
reference score of 82.7% is not a claim that a particular LLM reaches 82.7%.
