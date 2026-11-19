"""Confirm the deployed OTLP pipeline contains real tool spans after service replay."""

import time

import httpx

for _ in range(20):
    response = httpx.get(
        "http://localhost:16686/api/traces",
        params={"service": "dispute-agent-evals", "limit": 20},
        timeout=5,
    )
    response.raise_for_status()
    names = {
        span["operationName"]
        for trace in response.json().get("data", [])
        for span in trace["spans"]
    }
    if {
        "agent.triage",
        "lookup_transaction",
        "check_fraud_score",
        "get_reason_code_rules",
    } <= names:
        print("Verified worker and tool spans in Jaeger")
        break
    time.sleep(1)
else:
    raise AssertionError("Expected tool spans were not exported")
