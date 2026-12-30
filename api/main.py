"""FastAPI backend for the Text-to-SQL Analytics Agent.

Includes:
- GET /health
- POST /ask (with simple in-memory per-IP sliding-window rate limiting)
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from agent.config import get_settings
from agent.workflow import run_agent

app = FastAPI(
    title="Text-to-SQL Analytics Agent API",
    version="0.1.0",
    description="Safe read-only Text-to-SQL over the Olist Brazilian E-commerce star schema.",
)

# Simple in-memory per-IP rate limiter (for single-instance demos).
_request_log: dict[str, deque[float]] = defaultdict(deque)


def _check_rate_limit(client_ip: str, limit_per_minute: int) -> None:
    now = time.time()
    window_start = now - 60.0
    dq = _request_log[client_ip]
    while dq and dq[0] < window_start:
        dq.popleft()
    if len(dq) >= limit_per_minute:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({limit_per_minute} requests per minute). Please wait.",
        )
    dq.append(now)


def _json_safe(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)
    mode: str = Field(default="v4_repair", pattern="^(v2_retrieval|v3_examples|v4_repair)$")
    include_explanation: bool = Field(default=True)


class AskResponse(BaseModel):
    action: str
    message: str
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    latency_ms: float
    cost_usd: float
    retries: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


@app.get("/health")
def health() -> dict[str, str]:
    s = get_settings()
    return {"status": "ok", "provider": s.llm_provider, "model": s.llm_model}


@app.post("/ask", response_model=AskResponse)
def ask(payload: AskRequest, request: Request) -> AskResponse:
    s = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(client_ip, s.api_rate_limit_per_minute)

    resp = run_agent(
        payload.question,
        mode=payload.mode,
        include_explanation=payload.include_explanation,
        settings=s,
    )

    qr = resp.query_result
    rows = [[_json_safe(c) for c in row] for row in (qr.rows if qr else [])]
    return AskResponse(
        action=resp.action,
        message=resp.message,
        sql=resp.sql,
        columns=qr.columns if qr else [],
        rows=rows,
        row_count=qr.row_count if qr else 0,
        truncated=qr.truncated if qr else False,
        latency_ms=round(resp.latency_ms, 1),
        cost_usd=round(resp.cost_usd, 6),
        retries=resp.retries,
        metadata=resp.metadata,
    )
