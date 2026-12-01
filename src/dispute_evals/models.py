"""Separate untrusted customer inputs from labels, trusted records and evaluated decisions."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

Category = Literal["unauthorized", "not_received", "duplicate", "credit_not_processed", "unclear"]
Action = Literal["refund", "request_evidence", "deny", "escalate"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    case_id: str = Field(pattern=r"^[a-zA-Z0-9-]{1,80}$")
    transaction_id: str = Field(pattern=r"^[a-zA-Z0-9-]{1,80}$")
    story: str = Field(min_length=3, max_length=4000)


class Transaction(BaseModel):
    id: str
    network: Literal["visa", "mastercard"]
    merchant: str
    amount: FiniteFloat = Field(ge=0, le=100000)
    card_present: bool
    velocity: int = Field(ge=0, le=100)
    device_changed: bool
    country_mismatch: bool
    merchant_risk: FiniteFloat = Field(ge=0, le=1)
    status: Literal["posted", "pending", "refunded"] = "posted"
    duplicate_verified: bool = False
    delivery_confirmed: bool = False
    conflicting_evidence: bool = False


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Category
    reason_code: str | None
    action: Action
    confidence: float = Field(ge=0, le=1)
    explanation: str = Field(min_length=3, max_length=2500)
    evidence: list[str]
    followup_question: str | None = None


class Step(BaseModel):
    tool: str
    attempt: int
    success: bool
    elapsed_ms: float
    evidence_id: str | None = None


class Result(BaseModel):
    input_id: str
    variant: str
    provider: str
    decision: Decision
    steps: list[Step]
    latency_ms: float
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = 0
    trace_id: str
    model_attempts: list["ModelAttempt"] = Field(default_factory=list)
    confidence_source: Literal["fixed_keyword", "model_self_report", "abstention"] = "fixed_keyword"


class ModelAttempt(BaseModel):
    reasoning_effort: str | None = None
    max_tokens: int | None = None
    model: str
    output_mode: str
    status: Literal[
        "success", "invalid_output", "provider_error", "unsupported_format", "budget_blocked"
    ]
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    latency_ms: float = 0
    response_model: str | None = None
    response_id: str | None = None
    error_kind: str | None = None
    http_status_code: int | None = None
    input_price_per_million: float | None = None
    output_price_per_million: float | None = None


class Label(BaseModel):
    category: Category
    reason_code: str | None
    action: Action
    expected_tools: list[str]


class Case(BaseModel):
    input: Input
    expected: Label
    scenario: str
    split: Literal["development", "candidate_eval", "holdout_candidate"]
    review_status: Literal["generated_unreviewed", "human_verified"] = "generated_unreviewed"
    customer_reply: str | None = None
    fault: Literal["none", "lookup_once", "risk_always"] = "none"
