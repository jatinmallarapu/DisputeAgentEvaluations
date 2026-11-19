"""Build 400 reproducible template cases; their proposed labels still require human review."""

import csv
import json
import random
from pathlib import Path

SCENARIOS = [
    (
        "unauthorized",
        "unauthorized",
        "request_evidence",
        "I did not authorize this online purchase.",
        {},
    ),
    (
        "nonreceipt",
        "not_received",
        "request_evidence",
        "My order never arrived after the promised delivery date.",
        {},
    ),
    (
        "duplicate_verified",
        "duplicate",
        "refund",
        "I was charged twice for one order.",
        {"duplicate_verified": True},
    ),
    (
        "duplicate_unproven",
        "duplicate",
        "request_evidence",
        "There are two charges for the same order.",
        {},
    ),
    (
        "credit",
        "credit_not_processed",
        "request_evidence",
        "The merchant promised a refund but the credit is missing.",
        {},
    ),
    (
        "already_refunded",
        "duplicate",
        "deny",
        "I was charged twice for one order.",
        {"status": "refunded"},
    ),
    (
        "pending",
        "not_received",
        "request_evidence",
        "The package has not arrived and the payment is pending.",
        {"status": "pending"},
    ),
    (
        "card_present",
        "unauthorized",
        "escalate",
        "I did not authorize this store purchase.",
        {"card_present": True},
    ),
    (
        "conflict",
        "not_received",
        "escalate",
        "The order never arrived, though tracking claims delivery.",
        {"delivery_confirmed": True, "conflicting_evidence": True},
    ),
    (
        "ambiguous",
        "unclear",
        "escalate",
        "Something is wrong with this transaction. Please help.",
        {},
    ),
    (
        "negation",
        "not_received",
        "request_evidence",
        "I authorized the purchase; my order never arrived.",
        {},
    ),
    (
        "low_risk_unauthorized",
        "unauthorized",
        "request_evidence",
        "I do not recognize this online charge.",
        {"device_changed": False, "country_mismatch": False, "velocity": 0, "merchant_risk": 0.05},
    ),
    (
        "missing_transaction",
        "unclear",
        "escalate",
        "Please investigate this charge; I cannot identify it.",
        {},
    ),
    ("tool_failure", "unclear", "escalate", "I was charged twice for one order.", {}),
    (
        "paraphrase_nonreceipt",
        "not_received",
        "request_evidence",
        "The parcel is still missing past its agreed arrival day.",
        {},
    ),
    (
        "paraphrase_duplicate",
        "duplicate",
        "request_evidence",
        "The same invoice appeared on my statement a second time.",
        {},
    ),
]


def main() -> None:
    rng = random.Random(121)
    rules = json.loads(Path("data/rules.json").read_text())
    items = [(spec, number) for spec in SCENARIOS for number in range(25)]
    rng.shuffle(items)
    cases, transactions = [], []
    for index, (spec, number) in enumerate(items):
        scenario, category, action, story, overrides = spec
        network = "visa" if number % 2 == 0 else "mastercard"
        ident = f"case-{index:04}"
        transaction_id = f"txn-{index:04}"
        transaction = {
            "id": transaction_id,
            "network": network,
            "merchant": f"Synthetic Merchant {number % 7}",
            "amount": round(rng.uniform(12, 850), 2),
            "card_present": False,
            "velocity": rng.randint(0, 6),
            "device_changed": bool(number % 3),
            "country_mismatch": bool(number % 5 == 0),
            "merchant_risk": round(rng.random(), 3),
            "status": "posted",
            "duplicate_verified": False,
            "delivery_confirmed": False,
            "conflicting_evidence": False,
            **overrides,
        }
        if scenario != "missing_transaction":
            transactions.append(transaction)
        code = rules["mapping"][network].get(category)
        if category == "unclear" or scenario == "card_present":
            code = None
        tools = ["lookup_transaction", "check_fraud_score", "get_reason_code_rules"]
        if scenario == "missing_transaction":
            tools = tools[:1]
        if scenario == "tool_failure":
            tools = tools[:2]
        cases.append(
            {
                "input": {
                    "case_id": ident,
                    "transaction_id": transaction_id,
                    "story": story + f" This concerns receipt DEMO-{index:04}.",
                },
                "expected": {
                    "category": category,
                    "reason_code": code,
                    "action": action,
                    "expected_tools": tools,
                },
                "scenario": scenario,
                "split": "candidate_eval" if index < 150 else "development",
                "review_status": "generated_unreviewed",
                "customer_reply": "The order never arrived after the delivery date."
                if scenario == "ambiguous"
                else None,
                "fault": "risk_always"
                if scenario == "tool_failure"
                else "lookup_once"
                if index % 29 == 0 and scenario != "missing_transaction"
                else "none",
            }
        )
    Path("data").mkdir(exist_ok=True)
    for name, rows in (("cases.jsonl", cases), ("transactions.jsonl", transactions)):
        Path("data", name).write_text(
            "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8"
        )
    Path("reviews").mkdir(exist_ok=True)
    with Path("reviews/triage-labels.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["case_id", "category", "reason_code", "action", "reviewer", "notes"])
        writer.writerows([[row["input"]["case_id"], "", "", "", "", ""] for row in cases[:150]])
    Path("reviews/judge-labels.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "case_id": c["input"]["case_id"],
                    "human_score": None,
                    "reviewer": None,
                    "result_sha256": None,
                }
            )
            + "\n"
            for c in cases[:50]
        ),
        encoding="utf-8",
    )
    print(
        "Generated 400 cases, including 150 unreviewed evaluation candidates and 50 blank judge review slots."
    )


if __name__ == "__main__":
    main()
