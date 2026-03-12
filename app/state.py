from __future__ import annotations

from typing import TypedDict

from app.models import AgentStatus, ParsedProcurementRequest, SearchResult


class ProcurementState(TypedDict, total=False):
    thread_id: str
    call_id: str
    user_id: str | None
    user_email: str
    transcription: str
    query: str
    parsed_request: ParsedProcurementRequest
    raw_search_results: list[SearchResult]
    comparison_table: str
    status: AgentStatus
    approval_id: str
    approved: bool
    error: str
