"""Bound a fake-customer conversation to one follow-up and keep private replies out of agent inputs."""

from .agent import Agent
from .models import Case, Input
from .provider import complete


def simulate(
    agent: Agent, case: Case, customer: str = "scripted", backend: str = "reference"
) -> dict:
    first = agent.run(case.input, backend=backend)
    turns = [{"role": "agent", "decision": first.decision.model_dump()}]
    if not first.decision.followup_question or not case.customer_reply:
        return {
            "case_id": case.input.case_id,
            "customer": customer,
            "turns": turns,
            "clarified": False,
        }
    if customer == "llm":
        payload, _, _, _ = complete(
            "Act as a synthetic customer. Answer the question using only the supplied private fact. "
            "Return JSON with a reply string; do not invent evidence.",
            {"question": first.decision.followup_question, "private_fact": case.customer_reply},
        )
        reply = payload["reply"]
        if not isinstance(reply, str) or not 3 <= len(reply) <= 1000:
            raise ValueError("Invalid simulated reply")
    elif customer == "scripted":
        reply = case.customer_reply
    else:
        raise ValueError("Unknown customer simulator")
    updated = Input(
        **{**case.input.model_dump(), "story": case.input.story + " Follow-up: " + reply}
    )
    final = agent.run(updated, backend=backend)
    turns.extend(
        [
            {"role": "customer", "reply": reply},
            {"role": "agent", "decision": final.decision.model_dump()},
        ]
    )
    return {
        "case_id": case.input.case_id,
        "customer": customer,
        "turns": turns,
        "clarified": final.decision.category == "not_received"
        and final.decision.action == "request_evidence",
    }
