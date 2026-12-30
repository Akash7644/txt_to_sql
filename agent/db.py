"""Safe read-only MySQL query executor with timeout and row limit."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import pymysql

from agent.config import Settings, get_settings


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple[Any, ...]]
    row_count: int
    truncated: bool
    latency_ms: float
    error: str | None = None


def execute_readonly_query(
    sql: str,
    settings: Settings | None = None,
) -> QueryResult:
    """Execute a validated SELECT query as the read-only MySQL user."""
    s = settings or get_settings()
    t0 = time.perf_counter()
    conn: pymysql.Connection | None = None
    try:
        conn = pymysql.connect(
            host=s.mysql_host,
            port=s.mysql_port,
            user=s.mysql_ro_user,
            password=s.mysql_ro_password,
            database=s.mysql_analytics_db,
            charset="utf8mb4",
            read_timeout=s.agent_query_timeout_sec,
            write_timeout=s.agent_query_timeout_sec,
        )
        with conn.cursor() as cur:
            # MySQL 8.0/8.4 session-level SELECT timeout in milliseconds.
            cur.execute(f"SET SESSION MAX_EXECUTION_TIME = {s.max_execution_time_ms}")
            cur.execute(sql)
            columns = [desc[0] for desc in (cur.description or [])]
            fetched = cur.fetchmany(s.agent_max_rows + 1)
            truncated = len(fetched) > s.agent_max_rows
            rows = list(fetched[: s.agent_max_rows])
            latency_ms = (time.perf_counter() - t0) * 1000.0
            return QueryResult(
                columns=columns,
                rows=rows,
                row_count=len(rows),
                truncated=truncated,
                latency_ms=latency_ms,
                error=None,
            )
    except Exception as exc:
        latency_ms = (time.perf_counter() - t0) * 1000.0
        return QueryResult(
            columns=[],
            rows=[],
            row_count=0,
            truncated=False,
            latency_ms=latency_ms,
            error=str(exc),
        )
    finally:
        if conn is not None:
            conn.close()
