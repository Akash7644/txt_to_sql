"""Lightweight keyword-overlap retriever over docs/ and dev-only benchmark examples.

No extra vector DB required. Zero risk of test-set leakage:
examples are loaded strictly where split == "dev" and expected_action == "answer".
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from agent.config import PROJECT_ROOT

DATA_DICT_PATH = PROJECT_ROOT / "docs" / "data_dictionary.md"
METRICS_PATH = PROJECT_ROOT / "docs" / "metrics.md"
BENCHMARK_PATH = PROJECT_ROOT / "eval" / "benchmark.json"

STOPWORDS = frozenset(
    {
        "the", "a", "an", "of", "in", "on", "to", "for", "with", "and", "or", "by",
        "is", "are", "was", "were", "be", "been", "how", "what", "which", "who",
        "where", "when", "many", "much", "show", "list", "give", "find", "me",
        "our", "their", "from", "that", "this", "each", "all", "per", "has", "have",
    }
)


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9_]+", text.lower())
    return {w for w in words if w not in STOPWORDS and len(w) > 1}


@dataclass(frozen=True)
class Chunk:
    title: str
    content: str
    tokens: frozenset[str]


def _split_markdown_sections(path: Path, heading_prefix: str = "### ") -> list[Chunk]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    sections: list[Chunk] = []
    current_title: str | None = None
    buffer: list[str] = []

    for line in text.splitlines():
        if line.startswith(heading_prefix):
            if current_title and buffer:
                body = "\n".join(buffer).strip()
                sections.append(Chunk(current_title, body, frozenset(_tokenize(current_title + " " + body))))
            current_title = line[len(heading_prefix):].strip()
            buffer = [line]
        elif current_title is not None:
            buffer.append(line)

    if current_title and buffer:
        body = "\n".join(buffer).strip()
        sections.append(Chunk(current_title, body, frozenset(_tokenize(current_title + " " + body))))
    return sections


def _load_dev_examples(path: Path = BENCHMARK_PATH) -> list[dict[str, str]]:
    if not path.exists():
        return []
    items = json.loads(path.read_text(encoding="utf-8"))
    examples = [
        {
            "id": i["id"],
            "question": i["question"],
            "sql": i["reference_sql"],
            "split": i["split"],
        }
        for i in items
        if i.get("split") == "dev" and i.get("expected_action") == "answer" and i.get("reference_sql")
    ]
    # Hard guardrail against accidental test-set leakage.
    assert all(e["split"] == "dev" for e in examples), "Test-set leakage detected in examples!"
    return examples


def _score(query_tokens: set[str], doc_tokens: set[str] | frozenset[str]) -> float:
    if not query_tokens or not doc_tokens:
        return 0.0
    overlap = len(query_tokens & doc_tokens)
    return overlap / (len(query_tokens) ** 0.5)


class ContextRetriever:
    def __init__(self) -> None:
        self.table_chunks = _split_markdown_sections(DATA_DICT_PATH, heading_prefix="### ")
        self.metric_chunks = _split_markdown_sections(METRICS_PATH, heading_prefix="## ")
        self.dev_examples = _load_dev_examples(BENCHMARK_PATH)

    def retrieve_tables(self, question: str, top_k: int = 4) -> list[Chunk]:
        q_tok = _tokenize(question)
        ranked = sorted(self.table_chunks, key=lambda c: _score(q_tok, c.tokens), reverse=True)
        # Always include fact_orders if not already picked (central hub of star schema).
        picked = ranked[:top_k]
        if not any("fact_orders" in c.title for c in picked):
            fo = next((c for c in self.table_chunks if "fact_orders" in c.title), None)
            if fo:
                picked = picked[:-1] + [fo] if picked else [fo]
        return picked

    def retrieve_metrics(self, question: str, top_k: int = 3) -> list[Chunk]:
        q_tok = _tokenize(question)
        ranked = sorted(self.metric_chunks, key=lambda c: _score(q_tok, c.tokens), reverse=True)
        return [c for c in ranked[:top_k] if _score(q_tok, c.tokens) > 0]

    def retrieve_examples(self, question: str, top_k: int = 3) -> list[dict[str, str]]:
        q_tok = _tokenize(question)
        scored = [
            (_score(q_tok, _tokenize(ex["question"])), ex)
            for ex in self.dev_examples
        ]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [ex for sc, ex in scored[:top_k] if sc > 0]

    def build_context(
        self,
        question: str,
        *,
        include_examples: bool = False,
        top_tables: int = 4,
        top_metrics: int = 3,
        top_examples: int = 3,
    ) -> dict[str, str]:
        tables = self.retrieve_tables(question, top_k=top_tables)
        metrics = self.retrieve_metrics(question, top_k=top_metrics)
        examples = self.retrieve_examples(question, top_k=top_examples) if include_examples else []

        table_text = "\n\n".join(c.content for c in tables)
        metric_text = "\n\n".join(c.content for c in metrics) if metrics else "None matched."
        example_text = (
            "\n\n".join(f"Q: {ex['question']}\nSQL:\n{ex['sql']}" for ex in examples)
            if examples
            else "None provided."
        )
        return {
            "tables": table_text,
            "metrics": metric_text,
            "examples": example_text,
            "table_names": ", ".join(c.title for c in tables),
        }
