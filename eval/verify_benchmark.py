"""Validate eval/benchmark.json structure and execute every reference_sql
against the `analytics` database using the read-only user.

Usage:
    python eval/verify_benchmark.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import pymysql
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BENCHMARK_PATH = PROJECT_ROOT / "eval" / "benchmark.json"

load_dotenv(PROJECT_ROOT / ".env")


def get_ro_connection() -> pymysql.Connection:
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_RO_USER", "analytics_ro"),
        password=os.getenv("MYSQL_RO_PASSWORD", "analytics_ro_pass"),
        database=os.getenv("MYSQL_ANALYTICS_DB", "analytics"),
        charset="utf8mb4",
        read_timeout=10,
    )


def validate_counts(items: list[dict]) -> None:
    assert len(items) == 100, f"Expected 100 items, got {len(items)}"
    splits = Counter(i["split"] for i in items)
    assert splits == {"dev": 40, "test": 60}, f"Unexpected splits: {dict(splits)}"

    ids = [i["id"] for i in items]
    assert len(ids) == len(set(ids)), "Duplicate benchmark IDs found"

    diff = Counter(i["difficulty"] for i in items)
    print("Split counts:", dict(splits))
    print("Difficulty counts:", dict(diff))

    by_split_diff = Counter((i["split"], i["difficulty"]) for i in items)
    print("By (split, difficulty):")
    for k in sorted(by_split_diff):
        print(f"  {k}: {by_split_diff[k]}")

    for i in items:
        if i["expected_action"] == "answer":
            assert i.get("reference_sql"), f"{i['id']} missing reference_sql"
        else:
            assert i.get("reference_sql") is None, (
                f"{i['id']} ({i['expected_action']}) should have reference_sql=null"
            )


def main() -> int:
    items = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    validate_counts(items)

    conn = get_ro_connection()
    errors: list[tuple[str, str]] = []
    empty_results: list[str] = []
    verified_count = 0

    try:
        with conn.cursor() as cur:
            for item in items:
                if item["expected_action"] != "answer":
                    continue
                qid = item["id"]
                sql = item["reference_sql"]
                t0 = time.perf_counter()
                try:
                    cur.execute(sql)
                    rows = cur.fetchmany(5)
                    row_count_note = f"{len(rows)}+" if len(rows) == 5 else f"{len(rows)}"
                    dt_ms = (time.perf_counter() - t0) * 1000
                    if len(rows) == 0:
                        empty_results.append(qid)
                    verified_count += 1
                    print(f"[OK] {qid} ({item['split']}/{item['difficulty']}) {dt_ms:.1f}ms sample_rows={row_count_note}")
                except Exception as exc:
                    errors.append((qid, str(exc)))
                    print(f"[ERR] {qid}: {exc}")
    finally:
        conn.close()

    print("\n--- Summary ---")
    print(f"Executed reference queries: {verified_count}")
    print(f"Errors: {len(errors)}")
    print(f"Empty results: {len(empty_results)}")
    if empty_results:
        print("  Empty IDs:", empty_results)
    if errors:
        print("  Failed IDs:")
        for qid, msg in errors:
            print(f"    {qid}: {msg}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
