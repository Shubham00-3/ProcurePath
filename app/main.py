from __future__ import annotations

from fastapi import BackgroundTasks, FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from app.config import get_settings
from app.models import ApprovalDecisionInput, VoiceWebhookPayload
from app.service import ProcurementService
from app.websocket_manager import ConnectionManager

settings = get_settings()
app = FastAPI(title=settings.app_name)


@app.on_event("startup")
async def on_startup() -> None:
    ws_manager = ConnectionManager()
    app.state.ws_manager = ws_manager
    app.state.procurement_service = ProcurementService(settings=settings, ws_manager=ws_manager)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/voice/webhook")
async def voice_webhook(payload: VoiceWebhookPayload, background_tasks: BackgroundTasks) -> dict[str, str]:
    service: ProcurementService = app.state.procurement_service
    background_tasks.add_task(service.process_voice_webhook, payload)
    return {"status": "accepted", "call_id": payload.call_id}


@app.post("/approvals/{approval_id}/decision")
async def approval_decision(approval_id: str, decision: ApprovalDecisionInput) -> dict[str, str]:
    service: ProcurementService = app.state.procurement_service
    try:
        await service.handle_approval(approval_id=approval_id, decision=decision)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {"status": "resumed", "approval_id": approval_id}


@app.websocket("/ws/voice/{call_id}")
async def voice_status_stream(call_id: str, websocket: WebSocket) -> None:
    ws_manager: ConnectionManager = app.state.ws_manager
    await ws_manager.connect(call_id, websocket)

    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_manager.disconnect(call_id, websocket)
