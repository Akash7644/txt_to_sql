"""Load the 9 Olist Brazilian E-commerce CSV files into the MySQL `raw` database.

Reads connection settings and OLIST_CSV_DIR from environment / .env file.
Uses chunked executemany inserts so it works even when LOCAL INFILE is disabled.
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pymysql
from dotenv import load_dotenv

load_dotenv()

CSV_TABLE_MAP: list[tuple[str, str, list[str]]] = [
    (
        "olist_customers_dataset.csv",
        "customers",
        [
            "customer_id",
            "customer_unique_id",
            "customer_zip_code_prefix",
            "customer_city",
            "customer_state",
        ],
    ),
    (
        "olist_sellers_dataset.csv",
        "sellers",
        ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
    ),
    (
        "olist_products_dataset.csv",
        "products",
        [
            "product_id",
            "product_category_name",
            "product_name_lenght",
            "product_description_lenght",
            "product_photos_qty",
            "product_weight_g",
            "product_length_cm",
            "product_height_cm",
            "product_width_cm",
        ],
    ),
    (
        "product_category_name_translation.csv",
        "product_category_name_translation",
        ["product_category_name", "product_category_name_english"],
    ),
    (
        "olist_orders_dataset.csv",
        "orders",
        [
            "order_id",
            "customer_id",
            "order_status",
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ],
    ),
    (
        "olist_order_items_dataset.csv",
        "order_items",
        [
            "order_id",
            "order_item_id",
            "product_id",
            "seller_id",
            "shipping_limit_date",
            "price",
            "freight_value",
        ],
    ),
    (
        "olist_order_payments_dataset.csv",
        "order_payments",
        [
            "order_id",
            "payment_sequential",
            "payment_type",
            "payment_installments",
            "payment_value",
        ],
    ),
    (
        "olist_order_reviews_dataset.csv",
        "order_reviews",
        [
            "review_id",
            "order_id",
            "review_score",
            "review_comment_title",
            "review_comment_message",
            "review_creation_date",
            "review_answer_timestamp",
        ],
    ),
    (
        "olist_geolocation_dataset.csv",
        "geolocation",
        [
            "geolocation_zip_code_prefix",
            "geolocation_lat",
            "geolocation_lng",
            "geolocation_city",
            "geolocation_state",
        ],
    ),
]


def get_admin_connection(database: str | None = None) -> pymysql.Connection:
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_ADMIN_USER", "root"),
        password=os.getenv("MYSQL_ADMIN_PASSWORD", ""),
        database=database,
        charset="utf8mb4",
        autocommit=False,
    )


def _clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Convert pandas NaN/NaT/empty strings to None for MySQL NULL insertion."""
    return df.astype(object).where(pd.notna(df), None)


def load_all_csvs(csv_dir: Path | None = None, batch_size: int = 5000) -> dict[str, int]:
    csv_dir = csv_dir or Path(os.getenv("OLIST_CSV_DIR", "data/raw"))
    if not csv_dir.exists():
        raise FileNotFoundError(f"OLIST_CSV_DIR does not exist: {csv_dir}")

    raw_db = os.getenv("MYSQL_RAW_DB", "raw")
    row_counts: dict[str, int] = {}

    conn = get_admin_connection(database=raw_db)
    try:
        with conn.cursor() as cur:
            for filename, table, columns in CSV_TABLE_MAP:
                csv_path = csv_dir / filename
                if not csv_path.exists():
                    raise FileNotFoundError(f"Missing CSV file: {csv_path}")

                print(f"Loading {filename} -> {raw_db}.{table} ...")
                cur.execute(f"TRUNCATE TABLE `{table}`")

                placeholders = ", ".join(["%s"] * len(columns))
                col_list = ", ".join(f"`{c}`" for c in columns)
                insert_sql = f"INSERT INTO `{table}` ({col_list}) VALUES ({placeholders})"

                total = 0
                for chunk in pd.read_csv(csv_path, chunksize=batch_size, dtype=str, keep_default_na=True):
                    chunk = chunk[columns]
                    chunk = _clean_dataframe(chunk)
                    rows = list(chunk.itertuples(index=False, name=None))
                    cur.executemany(insert_sql, rows)
                    total += len(rows)

                conn.commit()
                row_counts[table] = total
                print(f"  Loaded {total:,} rows into {raw_db}.{table}")
    finally:
        conn.close()

    return row_counts


if __name__ == "__main__":
    counts = load_all_csvs()
    print("\nRaw load complete:")
    for table, count in counts.items():
        print(f"  {table}: {count:,}")
