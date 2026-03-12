from __future__ import annotations

import re
from abc import ABC, abstractmethod

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.models import SearchResult, SearchToolInput

_PRICE_PATTERN = re.compile(r"\$\s*([0-9]+(?:\.[0-9]{1,2})?)")


class SearchProvider(ABC):
    @abstractmethod
    async def search(self, tool_input: SearchToolInput) -> list[SearchResult]:
        raise NotImplementedError


class TavilySearchProvider(SearchProvider):
    def __init__(self, api_key: str, timeout_seconds: int = 20) -> None:
        self._api_key = api_key
        self._timeout = timeout_seconds

    @retry(
        retry=retry_if_exception_type(httpx.HTTPError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    async def search(self, tool_input: SearchToolInput) -> list[SearchResult]:
        payload = {
            "api_key": self._api_key,
            "query": tool_input.query,
            "max_results": 8,
            "include_raw_content": True,
            "search_depth": "advanced",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post("https://api.tavily.com/search", json=payload)
            response.raise_for_status()
            body = response.json()

        results: list[SearchResult] = []
        for item in body.get("results", []):
            content = item.get("content", "")
            price_match = _PRICE_PATTERN.search(content)
            unit_price = float(price_match.group(1)) if price_match else None

            results.append(
                SearchResult(
                    vendor=_extract_vendor(item.get("url", "")),
                    title=item.get("title", "Untitled listing"),
                    unit_price=unit_price,
                    min_order_qty=None,
                    stock_status="unknown",
                    currency="USD",
                    source_url=item.get("url", "https://example.com"),
                )
            )

        return results


class BrowserbaseSearchProvider(SearchProvider):
    def __init__(self, api_key: str, project_id: str | None = None, timeout_seconds: int = 30) -> None:
        self._api_key = api_key
        self._project_id = project_id
        self._timeout = timeout_seconds

    async def search(self, tool_input: SearchToolInput) -> list[SearchResult]:
        headers = {
            "x-bb-api-key": self._api_key,
            "content-type": "application/json",
        }
        if self._project_id:
            headers["x-bb-project-id"] = self._project_id

        payload = {
            "query": tool_input.query,
            "extract": {
                "fields": ["vendor", "title", "unit_price", "source_url", "stock_status", "currency"]
            },
        }

        # Browserbase workflows vary by account setup. This route is a placeholder
        # and should be replaced with your Browserbase workflow endpoint.
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post("https://www.browserbase.com/v1/search", json=payload, headers=headers)
            if response.status_code >= 400:
                return []
            body = response.json()

        results: list[SearchResult] = []
        for item in body.get("results", []):
            results.append(
                SearchResult(
                    vendor=item.get("vendor", "unknown"),
                    title=item.get("title", "Untitled listing"),
                    unit_price=item.get("unit_price"),
                    min_order_qty=None,
                    stock_status=item.get("stock_status"),
                    currency=item.get("currency", "USD"),
                    source_url=item.get("source_url", "https://example.com"),
                )
            )

        return results


def _extract_vendor(url: str) -> str:
    if not url:
        return "unknown"
    clean = url.replace("https://", "").replace("http://", "")
    return clean.split("/")[0].replace("www.", "")
