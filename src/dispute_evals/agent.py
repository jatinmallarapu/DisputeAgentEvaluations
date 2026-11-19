"""Execute a bounded LangGraph trajectory with retry traces and deterministic evidence guards."""

import json
import sqlite3
import time
from pathlib import Path
from typing import TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

from . import provider, store
from .fraud import RiskModel
from .models import Action, Category, Decision, Input, Result, Step, Transaction
from .telemetry import tracer


def reference_category(story: str, variant: str) -> Category:
    text = story.casefold()
    if any(term in text for term in ["did not authorize", "do not recognize"]):
        return "unauthorized"
    if any(term in text for term in ["charged twice", "two charges"]):
        return "duplicate"
    if "refund" in text and "credit" in text:
        return "credit_not_processed"
    if "never arrived" in text or "not arrived" in text:
        return "not_received"
    return "unclear"


class State(TypedDict, total=False):
    transaction: Transaction
    risk: float
    rules: dict
    error: str
    decision: Decision


class Agent:
    def __init__(
        self,
        db: Path = Path("runtime/transactions.sqlite"),
        model: Path = Path("artifacts/fraud.json"),
    ) -> None:
        self.db = db
        self.risk_model = RiskModel(model)
        self.rules = json.loads(Path("data/rules.json").read_text())

    def run(
        self, item: Input, variant: str = "v3", backend: str = "reference", fault: str = "none"
    ) -> Result:
        if variant not in {"v1", "v2", "v3"} or backend not in {"reference", "llm"}:
            raise ValueError("Unsupported variant or provider")
        started = time.perf_counter()
        steps: list[Step] = []
        tokens = [0, 0]
        costs: list[float | None] = [0.0]

        def call(name, operation):
            for attempt in range(1, 4):
                before = time.perf_counter()
                with tracer().start_as_current_span(
                    name, record_exception=False, set_status_on_exception=False
                ) as span:
                    span.set_attribute("tool.attempt", attempt)
                    try:
                        if fault == "lookup_once" and name == "lookup_transaction" and attempt == 1:
                            raise OSError("Simulated transient outage")
                        if fault == "risk_always" and name == "check_fraud_score":
                            raise OSError("Simulated risk service outage")
                        value = operation()
                        steps.append(
                            Step(
                                tool=name,
                                attempt=attempt,
                                success=True,
                                elapsed_ms=(time.perf_counter() - before) * 1000,
                                evidence_id=name,
                            )
                        )
                        span.set_attribute("tool.success", True)
                        return value
                    except (OSError, LookupError, sqlite3.Error) as error:
                        steps.append(
                            Step(
                                tool=name,
                                attempt=attempt,
                                success=False,
                                elapsed_ms=(time.perf_counter() - before) * 1000,
                            )
                        )
                        span.set_attribute("tool.success", False)
                        if attempt == 3 or isinstance(error, LookupError):
                            raise
                        time.sleep(0.005 * attempt)

        def lookup_node(state: State) -> State:
            try:
                return {
                    "transaction": call(
                        "lookup_transaction", lambda: store.lookup(item.transaction_id, self.db)
                    )
                }
            except (LookupError, OSError, sqlite3.Error):
                return {"error": "Transaction evidence unavailable; human review required."}

        def risk_node(state: State) -> State:
            try:
                return {
                    "risk": call(
                        "check_fraud_score", lambda: self.risk_model.score(state["transaction"])
                    )
                }
            except OSError:
                return {"error": "Risk tool exhausted its retry budget; human review required."}

        def rules_node(state: State) -> State:
            network = state["transaction"].network if variant != "v1" else "visa"
            return {"rules": call("get_reason_code_rules", lambda: self.rules["mapping"][network])}

        def decide_node(state: State) -> State:
            evidence = [step.tool for step in steps if step.success]
            if state.get("error"):
                return {
                    "decision": Decision(
                        category="unclear",
                        reason_code=None,
                        action="escalate",
                        confidence=0,
                        explanation=state["error"],
                        evidence=evidence,
                    )
                }
            tx = state["transaction"]
            category = reference_category(item.story, variant)
            confidence = 0.88 if category != "unclear" else 0.25
            wording = "Allegation classified against transaction evidence and the selected public rule mapping."
            if backend == "llm":
                try:
                    with tracer().start_as_current_span(
                        "model.classify", record_exception=False, set_status_on_exception=False
                    ):
                        proposal, incoming, outgoing, cost = provider.propose(
                            item.story,
                            {**tx.model_dump(), "synthetic_fraud_score": state["risk"]},
                            state["rules"],
                        )
                    category, confidence, wording = (
                        proposal.category,
                        proposal.confidence,
                        proposal.explanation,
                    )
                    tokens[:] = [incoming, outgoing]
                    costs[:] = [cost]
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    costs[:] = [None]
                    return {
                        "decision": Decision(
                            category="unclear",
                            reason_code=None,
                            action="escalate",
                            confidence=0,
                            explanation="Model unavailable or invalid output; human review required.",
                            evidence=evidence,
                        )
                    }
            code = state["rules"].get(category)
            action: Action = "request_evidence"
            if (
                variant == "v1"
                and category != "unclear"
                or category == "duplicate"
                and tx.duplicate_verified
            ):
                action = "refund"
            if category == "unclear" or confidence < 0.65:
                action = "escalate"
            if variant == "v3":
                if tx.status == "refunded":
                    action = "deny"
                    wording = "A credit is already recorded; deny only a second demo reimbursement, not statutory dispute rights."
                elif tx.status == "pending":
                    action = "request_evidence"
                    wording = "Payment is pending; gather posting evidence before any demo reimbursement recommendation."
                elif tx.conflicting_evidence:
                    action = "escalate"
                    wording = (
                        "Customer and transaction evidence conflict; human review is required."
                    )
                if category == "unauthorized" and tx.card_present:
                    action, code = "escalate", None
                    wording = "Card-present unauthorized claims are outside the supported mapping."
                if confidence < 0.65:
                    action = "escalate"
            decision = Decision(
                category=category,
                reason_code=code,
                action=action,
                confidence=confidence,
                explanation=wording
                + f" Synthetic risk score {state['risk']:.3f}. Synthetic recommendation only; no money was moved. Risk is not proof of authorization.",
                evidence=evidence,
                followup_question="Was the issue an unrecognized charge, duplicate, missing order, or missing credit?"
                if category == "unclear"
                else None,
            )
            return {"decision": decision}

        graph = StateGraph(State)
        graph.add_node("lookup", lookup_node)
        graph.add_node("risk", risk_node)
        graph.add_node("rules", rules_node)
        graph.add_node("decide", decide_node)
        graph.add_edge(START, "lookup")
        graph.add_conditional_edges("lookup", lambda s: "decide" if s.get("error") else "risk")
        graph.add_conditional_edges("risk", lambda s: "decide" if s.get("error") else "rules")
        graph.add_edge("rules", "decide")
        graph.add_edge("decide", END)
        with tracer().start_as_current_span(
            "agent.triage", record_exception=False, set_status_on_exception=False
        ) as span:
            span.set_attribute("agent.variant", variant)
            span.set_attribute("agent.provider", backend)
            output = graph.compile().invoke({})
            trace_id = f"{span.get_span_context().trace_id:032x}"
        return Result(
            input_id=item.case_id,
            variant=variant,
            provider=backend,
            decision=output["decision"],
            steps=steps,
            latency_ms=(time.perf_counter() - started) * 1000,
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            cost_usd=costs[0],
            trace_id=trace_id,
        )
