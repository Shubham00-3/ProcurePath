# Autonomous Procurement Voice Agent

Production-grade async backend for voice-first procurement automation built with FastAPI, LangGraph, and Pydantic AI.

## What It Does

1. Receives voice transcription payloads from Vapi/Retell at `/voice/webhook`.
2. Starts a non-blocking LangGraph run in a background task.
3. Extracts product + quantity from transcript (Analyzer node).
4. Searches live web pricing (Search Agent node) with retry/broaden fallback.
5. Builds a markdown supplier table (Summarizer node).
6. Enters Human-in-the-loop approval (HITL Gateway node) using LangGraph `interrupt`.
7. On approval resume, sends quote email via Resend or SendGrid.

## Architecture

- `FastAPI` for webhook + approval + websocket endpoints.
- `LangGraph` for deterministic workflow orchestration.
- `Pydantic AI` for strict, typed LLM extraction and summarization.
- `Supabase`
  - REST tables for caller memory + approval requests.
  - Postgres connection for LangGraph checkpoint persistence.

## State Model (LangGraph)

`ProcurementState` (`app/state.py`) tracks:

- `query`
- `raw_search_results`
- `comparison_table`
- `status` (`searching`, `pending_approval`, `completed`, etc.)
- `user_email`
- plus runtime fields (`thread_id`, `approval_id`, `approved`, ...)

## Graph Topology

- `analyzer`
- `search_agent`
- `summarizer`
- `hitl_gateway`
- `quote_sender`

Flow:

`START -> analyzer -> search_agent -> summarizer -> hitl_gateway -> (approved ? quote_sender : END)`

## Endpoints

- `POST /voice/webhook`
  - Receives transcription payload and immediately returns `accepted`.
  - Processing continues asynchronously via FastAPI background task.

- `POST /approvals/{approval_id}/decision`
  - Human decision API to resume paused LangGraph thread.

- `WS /ws/voice/{call_id}`
  - Real-time status stream: `Thinking...`, `Searching...`, `Pending approval...`, etc.

## Detailed HITL Interrupt Handling

`app/graph.py` uses `interrupt(...)` in `hitl_gateway`:

1. Node writes approval item to Supabase (`approval_requests`) and optionally calls your frontend webhook.
2. Node calls `interrupt({...})`, which pauses execution and checkpoints state in Postgres.
3. Execution exits with pending state; the call thread is safely parked.
4. Human approves/rejects via `POST /approvals/{approval_id}/decision`.
5. API updates Supabase record, then resumes graph with:
   - `Command(resume={"approved": true/false, "reviewer_comment": ...})`
6. LangGraph re-enters the interrupted node, receives resume payload, and routes:
   - `approved=true` -> `quote_sender`
   - `approved=false` -> `END`

This keeps control points explicit and auditable, and supports long-running waits without blocking workers.

## Quick Start

1. Copy env file:

```bash
cp .env.example .env
```

2. Fill required credentials in `.env`:
- `OPENAI_API_KEY`
- One of `TAVILY_API_KEY` / `BROWSERBASE_API_KEY`
- One of `RESEND_API_KEY` / `SENDGRID_API_KEY`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `SUPABASE_DB_URL`

3. Start stack:

```bash
docker compose up --build
```

## Example Requests

Voice webhook:

```bash
curl -X POST http://localhost:8000/voice/webhook \
  -H "Content-Type: application/json" \
  -d '{
    "call_id": "call_123",
    "transcript": "Find 500 units of nitrile gloves size medium",
    "user_email": "buyer@company.com",
    "user_id": "acct_42"
  }'
```

Approval decision:

```bash
curl -X POST http://localhost:8000/approvals/<approval_id>/decision \
  -H "Content-Type: application/json" \
  -d '{"approved": true, "reviewer_comment": "Proceed"}'
```

WebSocket status stream:

```bash
wscat -c ws://localhost:8000/ws/voice/call_123
```

## Supabase Tables

`db/init.sql` creates:

- `caller_memory` for persistent caller context.
- `approval_requests` for HITL approvals and audit trail.

## Production Notes

- Replace Browserbase placeholder endpoint with your configured workflow endpoint.
- Add row-level security policies if exposing tables beyond service role usage.
- Add structured logging + metrics + tracing before production rollout.
- Add queue-backed background workers (e.g., Dramatiq/Celery) for high throughput.
# ProcurePath
