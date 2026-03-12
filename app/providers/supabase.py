from __future__ import annotations

import uuid
from typing import Any

import httpx

from app.models import ApprovalRecord


class SupabaseRepository:
    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        self._base_url = supabase_url.rstrip("/") + "/rest/v1"
        self._key = service_role_key

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self._key,
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
        }

    async def upsert_caller_memory(self, user_id: str | None, user_email: str, last_query: str) -> None:
        body: dict[str, Any] = {
            "user_email": user_email,
            "last_query": last_query,
        }
        if user_id:
            body["user_id"] = user_id

        headers = self._headers()
        headers["Prefer"] = "resolution=merge-duplicates"
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                f"{self._base_url}/caller_memory",
                headers=headers,
                json=body,
            )
            response.raise_for_status()

    async def fetch_caller_memory(self, user_email: str) -> dict[str, Any] | None:
        headers = self._headers()
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                f"{self._base_url}/caller_memory",
                headers=headers,
                params={"user_email": f"eq.{user_email}", "select": "*", "limit": "1"},
            )
            response.raise_for_status()
            rows = response.json()
        return rows[0] if rows else None

    async def create_approval_request(
        self,
        thread_id: str,
        call_id: str,
        user_email: str,
        comparison_table: str,
    ) -> ApprovalRecord:
        approval_id = str(uuid.uuid4())
        body = {
            "approval_id": approval_id,
            "thread_id": thread_id,
            "call_id": call_id,
            "user_email": user_email,
            "comparison_table": comparison_table,
            "approved": None,
        }
        headers = self._headers()
        headers["Prefer"] = "return=representation"
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(f"{self._base_url}/approval_requests", headers=headers, json=body)
            response.raise_for_status()
            row = response.json()[0]

        return ApprovalRecord(
            approval_id=row["approval_id"],
            thread_id=row["thread_id"],
            call_id=row["call_id"],
            user_email=row["user_email"],
            approved=row.get("approved"),
            reviewer_comment=row.get("reviewer_comment"),
        )

    async def set_approval_decision(self, approval_id: str, approved: bool, reviewer_comment: str | None) -> None:
        headers = self._headers()
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.patch(
                f"{self._base_url}/approval_requests",
                headers=headers,
                params={"approval_id": f"eq.{approval_id}"},
                json={"approved": approved, "reviewer_comment": reviewer_comment},
            )
            response.raise_for_status()

    async def get_approval(self, approval_id: str) -> ApprovalRecord | None:
        headers = self._headers()
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                f"{self._base_url}/approval_requests",
                headers=headers,
                params={"approval_id": f"eq.{approval_id}", "select": "*", "limit": "1"},
            )
            response.raise_for_status()
            rows = response.json()
        if not rows:
            return None

        row = rows[0]
        return ApprovalRecord(
            approval_id=row["approval_id"],
            thread_id=row["thread_id"],
            call_id=row["call_id"],
            user_email=row["user_email"],
            approved=row.get("approved"),
            reviewer_comment=row.get("reviewer_comment"),
        )
