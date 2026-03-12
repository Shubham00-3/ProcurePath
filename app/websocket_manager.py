from __future__ import annotations

import asyncio
from collections import defaultdict

from fastapi import WebSocket

from app.models import AgentStatus, StatusUpdate


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, call_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[call_id].add(websocket)

    async def disconnect(self, call_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections[call_id].discard(websocket)
            if not self._connections[call_id]:
                self._connections.pop(call_id, None)

    async def publish(self, call_id: str, status: AgentStatus, message: str) -> None:
        payload = StatusUpdate(call_id=call_id, status=status, message=message).model_dump(mode="json")
        async with self._lock:
            sockets = list(self._connections.get(call_id, set()))

        for socket in sockets:
            try:
                await socket.send_json(payload)
            except Exception:
                await self.disconnect(call_id, socket)
