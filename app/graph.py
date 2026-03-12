from __future__ import annotations

from typing import Awaitable, Callable

import httpx
from langgraph.checkpoint.postgres import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.agents import ProcurementAgents
from app.models import AgentStatus, SearchToolInput, SendQuoteInput
from app.providers.email import EmailProvider
from app.providers.search import SearchProvider
from app.providers.supabase import SupabaseRepository
from app.state import ProcurementState

StatusPublisher = Callable[[str, AgentStatus, str], Awaitable[None]]


class ProcurementGraphRunner:
    def __init__(
        self,
        db_url: str,
        agents: ProcurementAgents,
        search_providers: list[SearchProvider],
        email_provider: EmailProvider,
        supabase_repo: SupabaseRepository,
        status_publisher: StatusPublisher,
        hitl_frontend_webhook: str | None,
    ) -> None:
        self._db_url = db_url
        self._agents = agents
        self._search_providers = search_providers
        self._email_provider = email_provider
        self._supabase_repo = supabase_repo
        self._status_publisher = status_publisher
        self._hitl_frontend_webhook = hitl_frontend_webhook

    async def run(self, state: ProcurementState) -> ProcurementState:
        graph = self._build_graph()
        async with AsyncPostgresSaver.from_conn_string(self._db_url) as checkpointer:
            await checkpointer.setup()
            compiled = graph.compile(checkpointer=checkpointer)
            result = await compiled.ainvoke(state, config=_thread_config(state["thread_id"]))
        return _normalize_result(result)

    async def resume(self, thread_id: str, decision: dict[str, object]) -> ProcurementState:
        graph = self._build_graph()
        async with AsyncPostgresSaver.from_conn_string(self._db_url) as checkpointer:
            compiled = graph.compile(checkpointer=checkpointer)
            result = await compiled.ainvoke(Command(resume=decision), config=_thread_config(thread_id))
        return _normalize_result(result)

    def _build_graph(self) -> StateGraph:
        workflow = StateGraph(ProcurementState)
        workflow.add_node("analyzer", self._analyzer_node)
        workflow.add_node("search_agent", self._search_node)
        workflow.add_node("summarizer", self._summarizer_node)
        workflow.add_node("hitl_gateway", self._hitl_gateway_node)
        workflow.add_node("quote_sender", self._quote_sender_node)

        workflow.add_edge(START, "analyzer")
        workflow.add_edge("analyzer", "search_agent")
        workflow.add_edge("search_agent", "summarizer")
        workflow.add_edge("summarizer", "hitl_gateway")
        workflow.add_conditional_edges("hitl_gateway", self._route_from_hitl, {"quote_sender": "quote_sender", "end": END})
        workflow.add_edge("quote_sender", END)
        return workflow

    async def _analyzer_node(self, state: ProcurementState) -> ProcurementState:
        call_id = state["call_id"]
        await self._status_publisher(call_id, AgentStatus.searching, "Analyzing procurement request...")
        parsed = await self._agents.analyze_transcript(state["transcription"])

        query = f"{parsed.product_name} {parsed.quantity} units pricing availability {' '.join(parsed.specs)}".strip()

        await self._supabase_repo.upsert_caller_memory(
            user_id=state.get("user_id"),
            user_email=state["user_email"],
            last_query=query,
        )

        return {
            "parsed_request": parsed,
            "query": query,
            "status": AgentStatus.searching,
        }

    async def _search_node(self, state: ProcurementState) -> ProcurementState:
        call_id = state["call_id"]
        parsed = state["parsed_request"]

        attempts = [
            state["query"],
            _broaden_query(state["query"]),
            f"{parsed.product_name} bulk wholesale pricing",
        ]
        results = []

        for idx, query in enumerate(attempts):
            await self._status_publisher(call_id, AgentStatus.searching, f"Searching suppliers (attempt {idx + 1})...")
            tool_input = SearchToolInput(query=query, retries=idx)
            for provider in self._search_providers:
                candidate = await provider.search(tool_input)
                if candidate:
                    results = candidate
                    break
            if results:
                break

        if not results:
            await self._status_publisher(call_id, AgentStatus.no_results, "No matches found. Moving to human review.")
            return {
                "raw_search_results": [],
                "status": AgentStatus.no_results,
            }

        sorted_results = sorted(results, key=lambda x: x.unit_price if x.unit_price is not None else float("inf"))
        await self._status_publisher(call_id, AgentStatus.searching, f"Found {len(sorted_results)} potential supplier matches.")
        return {
            "raw_search_results": sorted_results,
            "status": AgentStatus.searching,
        }

    async def _summarizer_node(self, state: ProcurementState) -> ProcurementState:
        call_id = state["call_id"]
        await self._status_publisher(call_id, AgentStatus.searching, "Compiling supplier comparison table...")

        parsed = state["parsed_request"]
        results = state.get("raw_search_results", [])

        if not results:
            markdown = (
                "| Vendor | Title | Unit Price | MOQ | Stock | Source |\n"
                "|---|---|---:|---:|---|---|\n"
                "| No results | No supplier offers found | - | - | - | - |"
            )
            return {"comparison_table": markdown}

        summary = await self._agents.summarize_findings(
            product_name=parsed.product_name,
            quantity=parsed.quantity,
            results=[result.model_dump(mode="json") for result in results],
        )
        return {"comparison_table": summary.comparison_markdown}

    async def _hitl_gateway_node(self, state: ProcurementState) -> ProcurementState:
        call_id = state["call_id"]
        approval = await self._supabase_repo.create_approval_request(
            thread_id=state["thread_id"],
            call_id=call_id,
            user_email=state["user_email"],
            comparison_table=state["comparison_table"],
        )

        if self._hitl_frontend_webhook:
            payload = {
                "approval_id": approval.approval_id,
                "thread_id": approval.thread_id,
                "call_id": approval.call_id,
                "user_email": approval.user_email,
                "comparison_table": state["comparison_table"],
            }
            async with httpx.AsyncClient(timeout=15) as client:
                await client.post(self._hitl_frontend_webhook, json=payload)

        await self._status_publisher(call_id, AgentStatus.pending_approval, "Human approval required before quote send.")

        decision = interrupt(
            {
                "approval_id": approval.approval_id,
                "thread_id": state["thread_id"],
                "call_id": call_id,
                "status": AgentStatus.pending_approval,
                "comparison_table": state["comparison_table"],
            }
        )

        approved = bool(decision.get("approved"))
        if approved:
            await self._status_publisher(call_id, AgentStatus.searching, "Approval received. Sending quote...")
        else:
            await self._status_publisher(call_id, AgentStatus.rejected, "Quote request was not approved.")

        return {
            "approval_id": approval.approval_id,
            "approved": approved,
            "status": AgentStatus.searching if approved else AgentStatus.rejected,
        }

    async def _quote_sender_node(self, state: ProcurementState) -> ProcurementState:
        quote_payload = SendQuoteInput(
            to_email=state["user_email"],
            subject="Your procurement quote options",
            markdown_body=state["comparison_table"],
        )
        await self._email_provider.send_quote(quote_payload)
        await self._status_publisher(state["call_id"], AgentStatus.completed, "Quote emailed successfully.")
        return {"status": AgentStatus.completed}

    def _route_from_hitl(self, state: ProcurementState) -> str:
        if state.get("approved"):
            return "quote_sender"
        return "end"


def _thread_config(thread_id: str) -> dict[str, dict[str, str]]:
    return {"configurable": {"thread_id": thread_id}}


def _broaden_query(query: str) -> str:
    stripped = query.replace("pricing", "price").replace("availability", "stock")
    parts = [part for part in stripped.split() if part.lower() not in {"exact", "specific", "model"}]
    return " ".join(parts)


def _normalize_result(result: object) -> ProcurementState:
    if isinstance(result, dict):
        return result
    data = getattr(result, "data", None)
    if isinstance(data, dict):
        return data
    return {}
