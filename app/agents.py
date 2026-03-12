from __future__ import annotations

from pydantic_ai import Agent

from app.models import ParsedProcurementRequest, SummaryOutput


class ProcurementAgents:
    def __init__(self, model_name: str) -> None:
        self._analyzer = Agent(
            model_name,
            result_type=ParsedProcurementRequest,
            system_prompt=(
                "Extract procurement intent from call transcripts. "
                "Return: product_name, quantity, specs[], optional location, target_currency. "
                "If unclear quantity, infer conservative integer from context."
            ),
            retries=2,
        )

        self._summarizer = Agent(
            model_name,
            result_type=SummaryOutput,
            system_prompt=(
                "Generate a procurement comparison markdown table with columns: "
                "Vendor, Title, Unit Price, MOQ, Stock, Source. "
                "Recommend one vendor only when confidence is reasonable."
            ),
            retries=2,
        )

    async def analyze_transcript(self, transcript: str) -> ParsedProcurementRequest:
        prompt = f"Transcript:\n{transcript}"
        result = await self._analyzer.run(prompt)
        return _normalize_agent_output(result, ParsedProcurementRequest)

    async def summarize_findings(self, product_name: str, quantity: int, results: list[dict]) -> SummaryOutput:
        prompt = (
            f"Product: {product_name}\n"
            f"Quantity: {quantity}\n"
            f"Search Results JSON: {results}\n"
            "Return clean markdown in comparison_markdown."
        )
        result = await self._summarizer.run(prompt)
        return _normalize_agent_output(result, SummaryOutput)


def _normalize_agent_output(result: object, model_type: type):
    if isinstance(result, model_type):
        return result

    payload = getattr(result, "output", None)
    if payload is None:
        payload = getattr(result, "data", None)
    if payload is None:
        payload = result

    return model_type.model_validate(payload)
