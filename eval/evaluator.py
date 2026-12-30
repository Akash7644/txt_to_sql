"""Result-based evaluation harness for the Text-to-SQL benchmark.

Compares returned result sets (NOT SQL text) against each benchmark question's
reference SQL output. Tracks:
- Result accuracy (on answerable questions)
- Valid SQL rate
- Correct refusal / clarification rate
- Median and p95 latency (ms)
- Mean cost per question (USD)

Usage:
    python eval/evaluator.py --mode v1_baseline --split dev
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.baseline import AgentResponse, run_v1_baseline
from agent.config import get_settings
from agent.db import execute_readonly_query
from agent.workflow import run_agent

BENCHMARK_PATH = PROJECT_ROOT / "eval" / "benchmark.json"
RESULTS_DIR = PROJECT_ROOT / "eval" / "results"


def _normalize_cell(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, Decimal):
        return round(float(val), 2)
    if isinstance(val, float):
        return round(val, 2)
    if isinstance(val, (datetime, date)):
        return val.isoformat()[:10]
    if isinstance(val, str):
        return val.strip().lower()
    return val


def _rows_match(
    pred_rows: list[tuple[Any, ...]],
    ref_rows: list[tuple[Any, ...]],
    *,
    num_tol: float = 0.01,
) -> bool:
    """Compare two result sets ignoring column names and row order."""
    if len(pred_rows) != len(ref_rows):
        return False
    if not pred_rows:
        return True
    if len(pred_rows[0]) != len(ref_rows[0]):
        return False

    def row_key(row: tuple[Any, ...]) -> tuple[Any, ...]:
        return tuple(str(_normalize_cell(c)) for c in row)

    p_sorted = sorted(pred_rows, key=row_key)
    r_sorted = sorted(ref_rows, key=row_key)

    for pr, rr in zip(p_sorted, r_sorted):
        for pc, rc in zip(pr, rr):
            pn = _normalize_cell(pc)
            rn = _normalize_cell(rc)
            if isinstance(pn, (int, float)) and isinstance(rn, (int, float)):
                if abs(float(pn) - float(rn)) > num_tol:
                    return False
            elif pn != rn:
                return False
    return True


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return s[idx]


def run_mode(mode: str, question: str) -> AgentResponse:
    if mode == "v1_baseline":
        return run_v1_baseline(question)
    if mode in {"v2_retrieval", "v3_examples", "v4_repair"}:
        return run_agent(question, mode=mode, include_explanation=False)
    raise ValueError(
        f"Mode '{mode}' is not implemented. Available: v1_baseline, v2_retrieval, v3_examples, v4_repair."
    )


def evaluate(mode: str, split: str = "dev", sleep_sec: float = 0.0) -> dict[str, Any]:
    items = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    if split != "all":
        items = [i for i in items if i["split"] == split]

    settings = get_settings()
    details: list[dict[str, Any]] = []

    answer_total = 0
    answer_correct = 0
    valid_sql_count = 0
    refusal_total = 0
    refusal_correct = 0
    latencies: list[float] = []
    total_cost = 0.0

    for item in items:
        qid = item["id"]
        expected = item["expected_action"]
        resp = run_mode(mode, item["question"])
        latencies.append(resp.latency_ms)
        total_cost += resp.cost_usd

        if expected == "answer":
            answer_total += 1
            is_valid = bool(
                resp.validation
                and resp.validation.is_valid
                and resp.query_result
                and resp.query_result.error is None
            )
            if is_valid:
                valid_sql_count += 1

            is_correct = False
            if is_valid and resp.action == "answer":
                ref_res = execute_readonly_query(item["reference_sql"], settings=settings)
                if ref_res.error is None:
                    is_correct = _rows_match(resp.query_result.rows, ref_res.rows)

            if is_correct:
                answer_correct += 1

            details.append(
                {
                    "id": qid,
                    "difficulty": item["difficulty"],
                    "expected_action": expected,
                    "predicted_action": resp.action,
                    "valid_sql": is_valid,
                    "correct": is_correct,
                    "latency_ms": round(resp.latency_ms, 1),
                    "cost_usd": round(resp.cost_usd, 6),
                    "error": (resp.validation.error if resp.validation and not resp.validation.is_valid else None)
                    or (resp.query_result.error if resp.query_result else None),
                    "predicted_sql": resp.sql,
                }
            )
            status = "PASS" if is_correct else "FAIL"
            print(f"[{status}] {qid} ({item['difficulty']}) valid={is_valid} {resp.latency_ms:.0f}ms")
        else:
            refusal_total += 1
            is_correct = resp.action == expected
            if is_correct:
                refusal_correct += 1
            details.append(
                {
                    "id": qid,
                    "difficulty": item["difficulty"],
                    "expected_action": expected,
                    "predicted_action": resp.action,
                    "correct": is_correct,
                    "latency_ms": round(resp.latency_ms, 1),
                    "cost_usd": round(resp.cost_usd, 6),
                }
            )
            status = "PASS" if is_correct else "FAIL"
            print(f"[{status}] {qid} ({item['difficulty']}) expected={expected} got={resp.action}")

        if sleep_sec > 0:
            time.sleep(sleep_sec)

    summary = {
        "mode": mode,
        "split": split,
        "model": settings.llm_model,
        "provider": settings.llm_provider,
        "total_questions": len(items),
        "answer_accuracy": round(answer_correct / answer_total, 4) if answer_total else 0.0,
        "answer_correct": answer_correct,
        "answer_total": answer_total,
        "valid_sql_rate": round(valid_sql_count / answer_total, 4) if answer_total else 0.0,
        "refusal_accuracy": round(refusal_correct / refusal_total, 4) if refusal_total else 0.0,
        "refusal_correct": refusal_correct,
        "refusal_total": refusal_total,
        "latency_median_ms": round(statistics.median(latencies), 1) if latencies else 0.0,
        "latency_p95_ms": round(_percentile(latencies, 95), 1) if latencies else 0.0,
        "avg_cost_per_question_usd": round(total_cost / len(items), 6) if items else 0.0,
        "total_cost_usd": round(total_cost, 6),
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / f"{mode}_{split}.json"
    out_path.write_text(json.dumps({"summary": summary, "details": details}, indent=2), encoding="utf-8")

    print("\n--- Evaluation Summary ---")
    for k, v in summary.items():
        print(f"  {k}: {v}")
    print(f"Saved to {out_path}")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Text-to-SQL agent modes.")
    parser.add_argument("--mode", default="v1_baseline")
    parser.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    parser.add_argument("--sleep", type=float, default=0.0, help="Seconds to pause between questions (for API RPM limits).")
    args = parser.parse_args()
    evaluate(args.mode, args.split, sleep_sec=args.sleep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
