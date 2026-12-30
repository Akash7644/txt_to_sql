"""Print a markdown comparison table from saved eval/results/*.json files.

Usage:
    python eval/compare_modes.py --split dev
    python eval/compare_modes.py --split test
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parent / "results"
MODES = ["v1_baseline", "v2_retrieval", "v3_examples", "v4_repair"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare evaluation results across modes.")
    parser.add_argument("--split", choices=["dev", "test", "all"], default="test")
    args = parser.parse_args()

    rows = []
    for mode in MODES:
        path = RESULTS_DIR / f"{mode}_{args.split}.json"
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        rows.append(data["summary"])

    if not rows:
        print(f"No result files found in {RESULTS_DIR} for split='{args.split}'.")
        return 0

    print(f"\n### Evaluation Comparison (`{args.split}` split)\n")
    print("| Mode | Accuracy | Valid SQL | Refusals | Median (ms) | p95 (ms) | Avg Cost (USD) |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for s in rows:
        print(
            f"| `{s['mode']}` "
            f"| {s['answer_accuracy']*100:.1f}% ({s['answer_correct']}/{s['answer_total']}) "
            f"| {s['valid_sql_rate']*100:.1f}% "
            f"| {s['refusal_accuracy']*100:.1f}% ({s['refusal_correct']}/{s['refusal_total']}) "
            f"| {s['latency_median_ms']:.0f} "
            f"| {s['latency_p95_ms']:.0f} "
            f"| ${s['avg_cost_per_question_usd']:.6f} |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
