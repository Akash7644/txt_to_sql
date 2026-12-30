"""Data quality and read-only privilege checks for the `analytics` star schema.

Run after `python data/rebuild_db.py`:
    pytest tests/test_data_quality.py -v
"""

from __future__ import annotations

import os

import pymysql
import pytest
from dotenv import load_dotenv

load_dotenv()


def _connect(user: str, password: str, database: str) -> pymysql.Connection:
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=user,
        password=password,
        database=database,
        charset="utf8mb4",
    )


@pytest.fixture(scope="module")
def admin_conn():
    conn = _connect(
        os.getenv("MYSQL_ADMIN_USER", "root"),
        os.getenv("MYSQL_ADMIN_PASSWORD", ""),
        os.getenv("MYSQL_ANALYTICS_DB", "analytics"),
    )
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def ro_conn():
    conn = _connect(
        os.getenv("MYSQL_RO_USER", "analytics_ro"),
        os.getenv("MYSQL_RO_PASSWORD", "analytics_ro_pass"),
        os.getenv("MYSQL_ANALYTICS_DB", "analytics"),
    )
    yield conn
    conn.close()


def _scalar(conn: pymysql.Connection, sql: str):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchone()[0]


def test_all_star_schema_tables_populated(admin_conn):
    expected_tables = [
        "dim_date",
        "dim_customer",
        "dim_seller",
        "dim_product",
        "fact_orders",
        "fact_order_items",
        "fact_payments",
        "fact_reviews",
    ]
    for table in expected_tables:
        count = _scalar(admin_conn, f"SELECT COUNT(*) FROM analytics.{table}")
        assert count > 0, f"Table analytics.{table} is empty"


def test_raw_and_analytics_row_counts_match(admin_conn):
    pairs = [
        ("raw.orders", "analytics.fact_orders"),
        ("raw.order_items", "analytics.fact_order_items"),
        ("raw.order_payments", "analytics.fact_payments"),
        ("raw.order_reviews", "analytics.fact_reviews"),
        ("raw.sellers", "analytics.dim_seller"),
        ("raw.products", "analytics.dim_product"),
    ]
    for raw_t, analytics_t in pairs:
        raw_n = _scalar(admin_conn, f"SELECT COUNT(*) FROM {raw_t}")
        ana_n = _scalar(admin_conn, f"SELECT COUNT(*) FROM {analytics_t}")
        assert raw_n == ana_n, f"Row count mismatch: {raw_t}={raw_n} vs {analytics_t}={ana_n}"

    unique_customers_raw = _scalar(
        admin_conn, "SELECT COUNT(DISTINCT customer_unique_id) FROM raw.customers"
    )
    dim_customer_n = _scalar(admin_conn, "SELECT COUNT(*) FROM analytics.dim_customer")
    assert unique_customers_raw == dim_customer_n


def test_primary_keys_unique(admin_conn):
    pk_checks = [
        ("dim_date", "date_key"),
        ("dim_customer", "customer_unique_id"),
        ("dim_seller", "seller_id"),
        ("dim_product", "product_id"),
        ("fact_orders", "order_id"),
    ]
    for table, pk in pk_checks:
        total = _scalar(admin_conn, f"SELECT COUNT(*) FROM analytics.{table}")
        distinct = _scalar(admin_conn, f"SELECT COUNT(DISTINCT {pk}) FROM analytics.{table}")
        assert total == distinct, f"Duplicate PKs in {table}.{pk}: total={total}, distinct={distinct}"


def test_no_negative_prices_or_payments(admin_conn):
    neg_price = _scalar(admin_conn, "SELECT COUNT(*) FROM analytics.fact_order_items WHERE price < 0")
    neg_freight = _scalar(
        admin_conn, "SELECT COUNT(*) FROM analytics.fact_order_items WHERE freight_value < 0"
    )
    neg_payment = _scalar(
        admin_conn, "SELECT COUNT(*) FROM analytics.fact_payments WHERE payment_value < 0"
    )
    assert neg_price == 0
    assert neg_freight == 0
    assert neg_payment == 0


def test_is_late_flag_matches_dates(admin_conn):
    mismatches = _scalar(
        admin_conn,
        """
        SELECT COUNT(*)
        FROM analytics.fact_orders
        WHERE order_status = 'delivered'
          AND order_delivered_customer_date IS NOT NULL
          AND order_estimated_delivery_date IS NOT NULL
          AND is_late <> (
              CASE WHEN DATE(order_delivered_customer_date) > DATE(order_estimated_delivery_date)
                   THEN 1 ELSE 0 END
          )
        """,
    )
    assert mismatches == 0


def test_complete_quarter_exists(admin_conn):
    last_q = _scalar(
        admin_conn,
        "SELECT MAX(year_quarter) FROM analytics.dim_date WHERE is_complete_quarter = 1",
    )
    assert last_q is not None and "-Q" in last_q


def test_readonly_user_can_select_analytics(ro_conn):
    count = _scalar(ro_conn, "SELECT COUNT(*) FROM analytics.fact_orders")
    assert count > 0


def test_readonly_user_cannot_access_raw(ro_conn):
    with pytest.raises(pymysql.err.OperationalError):
        _scalar(ro_conn, "SELECT COUNT(*) FROM raw.orders")


def test_readonly_user_cannot_write_or_drop(ro_conn):
    with pytest.raises(pymysql.err.OperationalError):
        with ro_conn.cursor() as cur:
            cur.execute("DELETE FROM analytics.fact_orders WHERE 1 = 0")

    with pytest.raises(pymysql.err.OperationalError):
        with ro_conn.cursor() as cur:
            cur.execute("DROP TABLE analytics.fact_orders")
