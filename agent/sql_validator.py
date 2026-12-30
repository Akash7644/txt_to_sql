"""SQL guardrail validator using sqlglot (MySQL dialect).

Enforces:
- Exactly one SQL statement.
- Top-level statement must be SELECT (CTEs with SELECT are parsed as Select).
- Only approved tables in the `analytics` database (plus CTE aliases).
- Blocks dangerous keywords/functions: LOAD_FILE, SLEEP, INTO OUTFILE,
  INTO DUMPFILE, BENCHMARK, information_schema, performance_schema, mysql, raw.
- Enforces a row limit (<= max_rows, default 1,000).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

APPROVED_TABLES: frozenset[str] = frozenset(
    {
        "fact_orders",
        "fact_order_items",
        "fact_payments",
        "fact_reviews",
        "dim_customer",
        "dim_seller",
        "dim_product",
        "dim_date",
    }
)

BLOCKED_DATABASES: frozenset[str] = frozenset(
    {
        "raw",
        "mysql",
        "information_schema",
        "performance_schema",
        "sys",
    }
)

BLOCKED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bLOAD_FILE\b", re.IGNORECASE),
    re.compile(r"\bSLEEP\s*\(", re.IGNORECASE),
    re.compile(r"\bBENCHMARK\s*\(", re.IGNORECASE),
    re.compile(r"\bINTO\s+OUTFILE\b", re.IGNORECASE),
    re.compile(r"\bINTO\s+DUMPFILE\b", re.IGNORECASE),
)

BLOCKED_FUNC_NAMES: frozenset[str] = frozenset({"load_file", "sleep", "benchmark"})


@dataclass(frozen=True)
class ValidationResult:
    is_valid: bool
    sql: str
    error: str | None = None


def strip_markdown_fences(raw_sql: str) -> str:
    text = raw_sql.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:sql)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def validate_sql(
    raw_sql: str,
    *,
    allowed_tables: frozenset[str] = APPROVED_TABLES,
    allowed_db: str = "analytics",
    max_rows: int = 1000,
) -> ValidationResult:
    """Validate and normalize a candidate SQL query for safe read-only execution."""
    cleaned = strip_markdown_fences(raw_sql)
    if not cleaned:
        return ValidationResult(False, "", "Empty SQL query.")

    # 1. Fast regex check for dangerous MySQL features before parsing.
    for pat in BLOCKED_PATTERNS:
        if pat.search(cleaned):
            return ValidationResult(
                False, cleaned, f"Blocked dangerous SQL feature matching: {pat.pattern}"
            )

    # 2. Parse with sqlglot using MySQL dialect.
    try:
        statements = [s for s in sqlglot.parse(cleaned, read="mysql") if s is not None]
    except Exception as exc:
        return ValidationResult(False, cleaned, f"SQL parse error: {exc}")

    if len(statements) != 1:
        return ValidationResult(
            False, cleaned, f"Expected exactly 1 SQL statement, got {len(statements)}."
        )

    tree = statements[0]

    # 3. Allow only SELECT (including WITH ... SELECT).
    if not isinstance(tree, exp.Select):
        return ValidationResult(
            False, cleaned, f"Only SELECT statements are allowed, got {type(tree).__name__}."
        )

    # 4. Block dangerous function nodes in AST.
    for func in tree.find_all(exp.Anonymous, exp.Func):
        name = getattr(func, "name", None)
        if isinstance(name, str) and name.lower() in BLOCKED_FUNC_NAMES:
            return ValidationResult(False, cleaned, f"Blocked function: {name}")

    # 5. Collect CTE names so references to them aren't rejected as unknown tables.
    cte_names: set[str] = {
        cte.alias_or_name.lower()
        for cte in tree.find_all(exp.CTE)
        if cte.alias_or_name
    }

    # 6. Verify all referenced tables are approved.
    for table in tree.find_all(exp.Table):
        tbl_name = (table.name or "").lower()
        db_name = (table.db or "").lower()

        if db_name in BLOCKED_DATABASES:
            return ValidationResult(False, cleaned, f"Access to database '{db_name}' is blocked.")

        if db_name and db_name != allowed_db.lower():
            return ValidationResult(
                False,
                cleaned,
                f"Only database '{allowed_db}' is allowed, got '{db_name}'.",
            )

        if tbl_name in cte_names:
            continue

        if tbl_name not in allowed_tables:
            return ValidationResult(
                False,
                cleaned,
                f"Table '{table.sql(dialect='mysql')}' is not in the approved allowlist.",
            )

    # 7. Enforce LIMIT <= max_rows.
    limit_node = tree.args.get("limit")
    if limit_node is None:
        tree = tree.limit(max_rows)
    else:
        try:
            existing_limit = int(limit_node.expression.name)
            if existing_limit > max_rows:
                tree = tree.limit(max_rows)
        except Exception:
            # Non-literal limit expression: leave to DB engine, still capped on fetch.
            pass

    safe_sql = tree.sql(dialect="mysql")
    return ValidationResult(True, safe_sql, None)
