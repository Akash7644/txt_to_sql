"""Version 1 Baseline: plain prompt with schema DDL, no retrieval, no examples, no repair."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.config import PROJECT_ROOT, Settings, get_settings
from agent.db import QueryResult, execute_readonly_query
from agent.llm import get_chat_model, invoke_llm
from agent.sql_validator import ValidationResult, validate_sql

SCHEMA_DDL_PATH = PROJECT_ROOT / "sql" / "02_analytics_schema.sql"


@dataclass
class AgentResponse:
    action: str  # answer | clarify | refuse
    sql: str | None = None
    validation: ValidationResult | None = None
    query_result: QueryResult | None = None
    message: str = ""
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    retries: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


def load_schema_ddl(path: Path = SCHEMA_DDL_PATH) -> str:
    return path.read_text(encoding="utf-8")


BASELINE_SYSTEM_PROMPT = """You are a MySQL 8 SQL assistant for the `analytics` database.
Given a user's business question and the schema below, return ONLY a single valid MySQL SELECT query.
Do not include markdown explanations.

Schema:
{schema_ddl}
"""


def run_v1_baseline(
    question: str,
    *,
    llm: Any | None = None,
    settings: Settings | None = None,
) -> AgentResponse:
    s = settings or get_settings()
    model = llm or get_chat_model(s)
    t0 = time.perf_counter()

    schema_ddl = load_schema_ddl()
    messages = [
        ("system", BASELINE_SYSTEM_PROMPT.format(schema_ddl=schema_ddl)),
        ("human", question),
    ]
    llm_res = invoke_llm(model, s.llm_model, messages)

    validation = validate_sql(llm_res.content, max_rows=s.agent_max_rows)
    if not validation.is_valid:
        return AgentResponse(
            action="answer",
            sql=validation.sql,
            validation=validation,
            query_result=None,
            message=f"SQL validation failed: {validation.error}",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            input_tokens=llm_res.input_tokens,
            output_tokens=llm_res.output_tokens,
            cost_usd=llm_res.cost_usd,
        )

    qr = execute_readonly_query(validation.sql, settings=s)
    return AgentResponse(
        action="answer",
        sql=validation.sql,
        validation=validation,
        query_result=qr,
        message=qr.error or f"Returned {qr.row_count} row(s).",
        latency_ms=(time.perf_counter() - t0) * 1000.0,
        input_tokens=llm_res.input_tokens,
        output_tokens=llm_res.output_tokens,
        cost_usd=llm_res.cost_usd,
    )
