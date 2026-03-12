from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AgentStatus(str, Enum):
    searching = "searching"
    pending_approval = "pending_approval"
    completed = "completed"
    no_results = "no_results"
    rejected = "rejected"
    failed = "failed"


class VoiceWebhookPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    call_id: str = Field(min_length=1)
    transcript: str = Field(min_length=1)
    user_email: EmailStr
    user_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AnalyzerInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    transcript: str = Field(min_length=1)


class ParsedProcurementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    product_name: str = Field(min_length=2)
    quantity: int = Field(gt=0)
    specs: list[str] = Field(default_factory=list)
    location: str | None = None
    target_currency: str = "USD"


class SearchToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    query: str = Field(min_length=2)
    retries: int = Field(default=0, ge=0, le=3)


class SearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    vendor: str = Field(min_length=1)
    title: str = Field(min_length=1)
    unit_price: float | None = Field(default=None, ge=0)
    min_order_qty: int | None = Field(default=None, ge=1)
    stock_status: str | None = None
    currency: str = "USD"
    source_url: str


class SummarizerInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    product_name: str = Field(min_length=2)
    quantity: int = Field(gt=0)
    results: list[SearchResult]


class SummaryOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    comparison_markdown: str = Field(min_length=1)
    recommended_vendor: str | None = None
    rationale: str | None = None


class ApprovalRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    approval_id: str = Field(min_length=1)
    thread_id: str = Field(min_length=1)
    call_id: str = Field(min_length=1)
    user_email: EmailStr
    approved: bool | None = None
    reviewer_comment: str | None = None


class ApprovalDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    approved: bool
    reviewer_comment: str | None = None


class SendQuoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    to_email: EmailStr
    subject: str = Field(min_length=1)
    markdown_body: str = Field(min_length=1)


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    call_id: str
    status: AgentStatus
    message: str
