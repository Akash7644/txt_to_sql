"""Full 7-step Text-to-SQL Analytics Agent workflow.

Supports ablation modes:
- v2_retrieval: intent router + table/metric retrieval
- v3_examples:  + dev-only few-shot examples
- v4_repair:    + error-repair retry loop (max 2 retries) + grounded explanation
"""

from __future__ import annotations

import json
import time
from typing import Any

from agent.baseline import AgentResponse
from agent.config import Settings, get_settings
from agent.db import execute_readonly_query
from agent.llm import get_chat_model, invoke_llm
from agent.retriever import ContextRetriever
from agent.sql_validator import validate_sql

ROUTER_SYSTEM_PROMPT = """You are a router for an e-commerce analytics database (Olist, 2016–2018).
Available tables: fact_orders, fact_order_items, fact_payments, fact_reviews, dim_customer, dim_seller, dim_product, dim_date.
Data does NOT include: COGS/profit margin, ad spend/marketing channels, web traffic/sessions, customer age/gender, or inventory/stock levels.

Decide the right action for the user's question and respond with ONLY valid JSON:
{"action": "answer" | "clarify" | "refuse", "message": "short reason or clarifying question"}

Rules:
- "clarify": the question is too vague/ambiguous (e.g. missing metric, entity, or time range).
- "refuse": the required data does not exist in the Olist dataset.
- "answer": the question can be answered with SQL over the available tables.
"""

SQL_SYSTEM_PROMPT = """You are an expert MySQL 8 SQL analyst for the `analytics` database.
Return ONLY a single valid MySQL SELECT query (no markdown explanations).

Rules:
- Qualify tables with `analytics.` (e.g. `analytics.fact_orders`).
- Always use `customer_unique_id` for unique/repeat customer analysis.
- Never join `fact_order_items`, `fact_payments`, and `fact_reviews` directly without aggregating to `order_id` first in a CTE.
- For "last quarter", use `MAX(year_quarter)` from `analytics.dim_date` where `is_complete_quarter = 1` (never CURDATE()).

Relevant Table Descriptions:
{tables}

Relevant Metric Definitions:
{metrics}

Example Queries (from dev split only):
{examples}
"""

REPAIR_USER_PROMPT = """The previous SQL query failed. Fix it and return ONLY a single valid MySQL SELECT query.

Original question: {question}
Previous SQL:
{previous_sql}

Error:
{error}
"""

EXPLAIN_SYSTEM_PROMPT = """Write a concise 1–3 sentence business explanation of the query results.
STRICT RULE: Base your explanation ONLY on the returned rows provided below. Do not invent numbers or facts."""


def _parse_router_json(raw: str) -> tuple[str, str]:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`").replace("json", "", 1).strip()
    try:
        data = json.loads(text)
        action = str(data.get("action", "answer")).lower().strip()
        if action not in {"answer", "clarify", "refuse"}:
            action = "answer"
        return action, str(data.get("message", ""))
    except Exception:
        return "answer", ""


def _format_rows_preview(columns: list[str], rows: list[tuple[Any, ...]], max_rows: int = 15) -> str:
    if not rows:
        return "(0 rows returned)"
    header = " | ".join(columns)
    lines = [header, "-" * len(header)]
    for r in rows[:max_rows]:
        lines.append(" | ".join(str(c) for c in r))
    if len(rows) > max_rows:
        lines.append(f"... ({len(rows) - max_rows} more rows)")
    return "\n".join(lines)


def run_agent(
    question: str,
    *,
    mode: str = "v4_repair",
    include_explanation: bool = False,
    llm: Any | None = None,
    retriever: ContextRetriever | None = None,
    settings: Settings | None = None,
) -> AgentResponse:
    s = settings or get_settings()
    model = llm or get_chat_model(s)
    ret = retriever or ContextRetriever()
    t0 = time.perf_counter()

    total_in = 0
    total_out = 0
    total_cost = 0.0

    # Step 1: Route question (answer / clarify / refuse)
    route_res = invoke_llm(
        model,
        s.llm_model,
        [("system", ROUTER_SYSTEM_PROMPT), ("human", question)],
    )
    total_in += route_res.input_tokens
    total_out += route_res.output_tokens
    total_cost += route_res.cost_usd

    action, route_msg = _parse_router_json(route_res.content)
    if action in {"clarify", "refuse"}:
        return AgentResponse(
            action=action,
            sql=None,
            validation=None,
            query_result=None,
            message=route_msg or f"Cannot answer directly ({action}).",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            input_tokens=total_in,
            output_tokens=total_out,
            cost_usd=total_cost,
        )

    # Step 2: Retrieve relevant tables, metrics, and (for v3/v4) dev-only examples
    use_examples = mode in {"v3_examples", "v4_repair"}
    use_repair = mode == "v4_repair"
    ctx = ret.build_context(question, include_examples=use_examples)

    # Step 3: Generate SQL
    sys_prompt = SQL_SYSTEM_PROMPT.format(
        tables=ctx["tables"],
        metrics=ctx["metrics"],
        examples=ctx["examples"],
    )
    gen_res = invoke_llm(
        model,
        s.llm_model,
        [("system", sys_prompt), ("human", question)],
    )
    total_in += gen_res.input_tokens
    total_out += gen_res.output_tokens
    total_cost += gen_res.cost_usd

    candidate_sql = gen_res.content
    max_retries = s.agent_max_retries if use_repair else 0
    retries_used = 0

    # Steps 4–6: Validate -> Execute -> Repair loop (up to max_retries)
    validation = validate_sql(candidate_sql, max_rows=s.agent_max_rows)
    qr = execute_readonly_query(validation.sql, settings=s) if validation.is_valid else None

    while retries_used < max_retries and (
        not validation.is_valid or (qr is not None and qr.error is not None)
    ):
        err_msg = validation.error if not validation.is_valid else (qr.error if qr else "Unknown error")
        retries_used += 1
        repair_res = invoke_llm(
            model,
            s.llm_model,
            [
                ("system", sys_prompt),
                (
                    "human",
                    REPAIR_USER_PROMPT.format(
                        question=question,
                        previous_sql=validation.sql or candidate_sql,
                        error=err_msg,
                    ),
                ),
            ],
        )
        total_in += repair_res.input_tokens
        total_out += repair_res.output_tokens
        total_cost += repair_res.cost_usd
        candidate_sql = repair_res.content
        validation = validate_sql(candidate_sql, max_rows=s.agent_max_rows)
        qr = execute_readonly_query(validation.sql, settings=s) if validation.is_valid else None

    # Step 7: Build final message (optional LLM explanation grounded in returned rows)
    if not validation.is_valid:
        message = f"SQL validation failed: {validation.error}"
    elif qr is not None and qr.error is not None:
        message = f"Query execution failed: {qr.error}"
    elif include_explanation and qr is not None:
        preview = _format_rows_preview(qr.columns, qr.rows)
        exp_res = invoke_llm(
            model,
            s.llm_model,
            [
                ("system", EXPLAIN_SYSTEM_PROMPT),
                ("human", f"Question: {question}\n\nSQL:\n{validation.sql}\n\nRows:\n{preview}"),
            ],
        )
        total_in += exp_res.input_tokens
        total_out += exp_res.output_tokens
        total_cost += exp_res.cost_usd
        message = exp_res.content.strip()
    else:
        message = f"Returned {qr.row_count if qr else 0} row(s)."

    return AgentResponse(
        action="answer",
        sql=validation.sql,
        validation=validation,
        query_result=qr,
        message=message,
        latency_ms=(time.perf_counter() - t0) * 1000.0,
        input_tokens=total_in,
        output_tokens=total_out,
        cost_usd=total_cost,
        retries=retries_used,
        metadata={"retrieved_tables": ctx["table_names"]},
    )
