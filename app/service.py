from __future__ import annotations

from app.agents import ProcurementAgents
from app.config import Settings
from app.graph import ProcurementGraphRunner
from app.models import AgentStatus, ApprovalDecisionInput, VoiceWebhookPayload
from app.providers.email import EmailProvider, ResendEmailProvider, SendGridEmailProvider
from app.providers.search import BrowserbaseSearchProvider, SearchProvider, TavilySearchProvider
from app.providers.supabase import SupabaseRepository
from app.state import ProcurementState
from app.websocket_manager import ConnectionManager


class ProcurementService:
    def __init__(self, settings: Settings, ws_manager: ConnectionManager) -> None:
        self._settings = settings
        self._ws_manager = ws_manager

        self._supabase_repo = SupabaseRepository(
            supabase_url=str(settings.supabase_url),
            service_role_key=settings.supabase_service_role_key.get_secret_value(),
        )

        self._agents = ProcurementAgents(model_name=settings.openai_model)
        self._search_providers = self._build_search_providers(settings)
        self._email_provider = self._build_email_provider(settings)

        self._runner = ProcurementGraphRunner(
            db_url=settings.supabase_db_url,
            agents=self._agents,
            search_providers=self._search_providers,
            email_provider=self._email_provider,
            supabase_repo=self._supabase_repo,
            status_publisher=self._ws_manager.publish,
            hitl_frontend_webhook=str(settings.hitl_frontend_webhook) if settings.hitl_frontend_webhook else None,
        )

    async def process_voice_webhook(self, payload: VoiceWebhookPayload) -> None:
        thread_id = payload.user_id or payload.user_email
        call_id = payload.call_id

        initial_state: ProcurementState = {
            "thread_id": thread_id,
            "call_id": call_id,
            "user_id": payload.user_id,
            "user_email": payload.user_email,
            "transcription": payload.transcript,
            "status": AgentStatus.searching,
        }

        await self._ws_manager.publish(call_id, AgentStatus.searching, "Thinking...")

        try:
            result = await self._runner.run(initial_state)
            if "__interrupt__" in result:
                await self._ws_manager.publish(call_id, AgentStatus.pending_approval, "Waiting for human approval.")
        except Exception as exc:
            await self._ws_manager.publish(call_id, AgentStatus.failed, f"Workflow failed: {exc}")
            raise

    async def handle_approval(self, approval_id: str, decision: ApprovalDecisionInput) -> ProcurementState:
        record = await self._supabase_repo.get_approval(approval_id)
        if not record:
            raise ValueError(f"Approval request not found for id={approval_id}")

        await self._supabase_repo.set_approval_decision(
            approval_id=approval_id,
            approved=decision.approved,
            reviewer_comment=decision.reviewer_comment,
        )

        result = await self._runner.resume(
            thread_id=record.thread_id,
            decision={"approved": decision.approved, "reviewer_comment": decision.reviewer_comment},
        )

        if decision.approved:
            await self._ws_manager.publish(record.call_id, AgentStatus.searching, "Human approved. Finalizing quote...")
        else:
            await self._ws_manager.publish(record.call_id, AgentStatus.rejected, "Human rejected quote send.")

        return result


    def _build_search_providers(self, settings: Settings) -> list[SearchProvider]:
        providers: list[SearchProvider] = []

        if settings.tavily_api_key:
            providers.append(TavilySearchProvider(api_key=settings.tavily_api_key.get_secret_value()))

        if settings.browserbase_api_key:
            providers.append(BrowserbaseSearchProvider(api_key=settings.browserbase_api_key.get_secret_value()))

        if not providers:
            raise ValueError("At least one search provider must be configured (Tavily or Browserbase).")

        return providers

    def _build_email_provider(self, settings: Settings) -> EmailProvider:
        if settings.resend_api_key:
            return ResendEmailProvider(
                api_key=settings.resend_api_key.get_secret_value(),
                from_email=settings.resend_from_email,
            )

        if settings.sendgrid_api_key:
            return SendGridEmailProvider(
                api_key=settings.sendgrid_api_key.get_secret_value(),
                from_email=settings.sendgrid_from_email,
            )

        raise ValueError("Either RESEND_API_KEY or SENDGRID_API_KEY must be configured.")
