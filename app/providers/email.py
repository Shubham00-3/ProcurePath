from __future__ import annotations

from abc import ABC, abstractmethod

import httpx

from app.models import SendQuoteInput


class EmailProvider(ABC):
    @abstractmethod
    async def send_quote(self, payload: SendQuoteInput) -> None:
        raise NotImplementedError


class ResendEmailProvider(EmailProvider):
    def __init__(self, api_key: str, from_email: str) -> None:
        self._api_key = api_key
        self._from_email = from_email

    async def send_quote(self, payload: SendQuoteInput) -> None:
        request_body = {
            "from": self._from_email,
            "to": [payload.to_email],
            "subject": payload.subject,
            "html": _markdown_to_html(payload.markdown_body),
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post("https://api.resend.com/emails", headers=headers, json=request_body)
            response.raise_for_status()


class SendGridEmailProvider(EmailProvider):
    def __init__(self, api_key: str, from_email: str) -> None:
        self._api_key = api_key
        self._from_email = from_email

    async def send_quote(self, payload: SendQuoteInput) -> None:
        request_body = {
            "personalizations": [{"to": [{"email": payload.to_email}]}],
            "from": {"email": self._from_email},
            "subject": payload.subject,
            "content": [{"type": "text/html", "value": _markdown_to_html(payload.markdown_body)}],
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post("https://api.sendgrid.com/v3/mail/send", headers=headers, json=request_body)
            response.raise_for_status()


def _markdown_to_html(markdown_text: str) -> str:
    # Keep conversion dependency-free for service portability.
    return markdown_text.replace("\n", "<br/>")
