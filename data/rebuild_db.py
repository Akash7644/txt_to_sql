"""One-command rebuild for the Olist MySQL databases:
1. Initialize `raw`, `analytics`, and read-only user (`MYSQL_RO_USER`).
2. Create `raw` staging tables.
3. Load the 9 Olist CSVs into `raw`.
4. Create `analytics` star schema tables.
5. Transform `raw` -> `analytics`.
6. Optionally run pytest data quality checks (--skip-tests to omit).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import pymysql
from dotenv import load_dotenv

from load_raw import get_admin_connection, load_all_csvs

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = PROJECT_ROOT / "sql"

load_dotenv(PROJECT_ROOT / ".env")


def run_sql_file(conn: pymysql.Connection, sql_path: Path) -> None:
    print(f"Executing {sql_path.relative_to(PROJECT_ROOT)} ...")
    sql_text = sql_path.read_text(encoding="utf-8")
    # Strip full-line comments and split on semicolons.
    lines = [
        line for line in sql_text.splitlines() if not line.strip().startswith("--")
    ]
    statements = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    with conn.cursor() as cur:
        for stmt in statements:
            cur.execute(stmt)
    conn.commit()


def ensure_databases_and_ro_user(conn: pymysql.Connection) -> None:
    raw_db = os.getenv("MYSQL_RAW_DB", "raw")
    analytics_db = os.getenv("MYSQL_ANALYTICS_DB", "analytics")
    ro_user = os.getenv("MYSQL_RO_USER", "analytics_ro")
    ro_pass = os.getenv("MYSQL_RO_PASSWORD", "analytics_ro_pass")

    print(f"Ensuring databases `{raw_db}`, `{analytics_db}`, and read-only user `{ro_user}` ...")
    with conn.cursor() as cur:
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{raw_db}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{analytics_db}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        for host in ("%", "localhost"):
            cur.execute(
                f"CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s",
                (ro_user, host, ro_pass),
            )
            cur.execute(f"ALTER USER %s@%s IDENTIFIED BY %s", (ro_user, host, ro_pass))
            cur.execute(f"REVOKE ALL PRIVILEGES, GRANT OPTION FROM %s@%s", (ro_user, host))
            cur.execute(f"GRANT SELECT ON `{analytics_db}`.* TO %s@%s", (ro_user, host))
        cur.execute("FLUSH PRIVILEGES")
    conn.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild raw and analytics MySQL databases.")
    parser.add_argument(
        "--csv-dir",
        type=Path,
        default=None,
        help="Path to folder containing Olist CSVs (overrides OLIST_CSV_DIR).",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Skip running pytest data quality checks after rebuild.",
    )
    args = parser.parse_args()

    conn = get_admin_connection()
    try:
        ensure_databases_and_ro_user(conn)
        run_sql_file(conn, SQL_DIR / "01_raw_schema.sql")
    finally:
        conn.close()

    load_all_csvs(csv_dir=args.csv_dir)

    conn = get_admin_connection()
    try:
        run_sql_file(conn, SQL_DIR / "02_analytics_schema.sql")
        run_sql_file(conn, SQL_DIR / "03_build_analytics.sql")
    finally:
        conn.close()

    print("\nDatabase rebuild finished successfully.")

    if not args.skip_tests:
        print("\nRunning data quality checks ...")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/test_data_quality.py", "-v"],
            cwd=PROJECT_ROOT,
        )
        return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
