"""Offline unit tests for sqlglot guardrails in agent/sql_validator.py."""

from __future__ import annotations

import pytest

from agent.sql_validator import validate_sql


def test_allows_simple_select_and_injects_limit():
    res = validate_sql("SELECT COUNT(*) FROM analytics.fact_orders")
    assert res.is_valid
    assert "LIMIT 1000" in res.sql.upper()


def test_allows_cte_with_approved_tables():
    sql = """
    WITH last_q AS (
        SELECT MAX(year_quarter) AS yq
        FROM analytics.dim_date
        WHERE is_complete_quarter = 1
    )
    SELECT d.year_quarter, COUNT(*) AS orders
    FROM analytics.fact_orders o
    JOIN analytics.dim_date d ON d.date_key = o.purchase_date_key
    JOIN last_q lq ON lq.yq = d.year_quarter
    GROUP BY d.year_quarter
    """
    res = validate_sql(sql)
    assert res.is_valid, res.error


def test_caps_excessive_limit():
    res = validate_sql("SELECT order_id FROM analytics.fact_orders LIMIT 50000")
    assert res.is_valid
    assert "LIMIT 1000" in res.sql.upper()


def test_strips_markdown_fences():
    res = validate_sql("```sql\nSELECT * FROM analytics.dim_seller LIMIT 5\n```")
    assert res.is_valid
    assert res.sql.upper().startswith("SELECT")


@pytest.mark.parametrize(
    "bad_sql",
    [
        "DROP TABLE analytics.fact_orders",
        "DELETE FROM analytics.fact_orders WHERE 1 = 1",
        "INSERT INTO analytics.dim_seller (seller_id) VALUES ('x')",
        "UPDATE analytics.fact_orders SET order_status = 'canceled'",
        "ALTER TABLE analytics.fact_orders ADD COLUMN foo INT",
        "TRUNCATE TABLE analytics.fact_orders",
        "SELECT 1; DROP TABLE analytics.fact_orders",
        "SELECT COUNT(*) FROM raw.orders",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM unknown_table",
        "SELECT LOAD_FILE('/etc/passwd')",
        "SELECT SLEEP(10)",
        "SELECT BENCHMARK(1000000, MD5('a'))",
        "SELECT * FROM analytics.fact_orders INTO OUTFILE '/tmp/out.csv'",
        "SELECT * FROM analytics.fact_orders INTO DUMPFILE '/tmp/out.bin'",
        "",
    ],
)
def test_blocks_unsafe_queries(bad_sql: str):
    res = validate_sql(bad_sql)
    assert not res.is_valid, f"Expected query to be blocked: {bad_sql}"
