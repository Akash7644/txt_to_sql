"""Offline tests for ContextRetriever (anti-leakage) and FastAPI endpoints."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from agent.baseline import AgentResponse
from agent.db import QueryResult
from agent.retriever import ContextRetriever
from api.main import _request_log, app


def test_retriever_has_zero_test_leakage():
    ret = ContextRetriever()
    assert len(ret.dev_examples) > 0
    assert all(ex["split"] == "dev" for ex in ret.dev_examples)


def test_retriever_returns_fact_orders_and_revenue_metric():
    ret = ContextRetriever()
    ctx = ret.build_context("What is the total revenue from delivered orders?", include_examples=True)
    assert "fact_orders" in ctx["tables"]
    assert "Revenue" in ctx["metrics"]
    assert "SELECT" in ctx["examples"].upper()


def test_api_health_endpoint():
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert "model" in body


def test_api_ask_endpoint_mocked():
    fake_resp = AgentResponse(
        action="answer",
        sql="SELECT COUNT(*) AS total_orders FROM analytics.fact_orders LIMIT 1000",
        query_result=QueryResult(
            columns=["total_orders"],
            rows=[(99441,)],
            row_count=1,
            truncated=False,
            latency_ms=12.5,
        ),
        message="There are 99,441 total orders.",
        latency_ms=125.0,
        cost_usd=0.0,
        retries=0,
    )
    _request_log.clear()
    client = TestClient(app)
    with patch("api.main.run_agent", return_value=fake_resp):
        res = client.post("/ask", json={"question": "How many total orders?"})
    assert res.status_code == 200
    body = res.json()
    assert body["action"] == "answer"
    assert body["row_count"] == 1
    assert body["rows"] == [[99441]]


def test_api_rate_limit_returns_429():
    _request_log.clear()
    client = TestClient(app)
    with patch("api.main.run_agent") as mock_agent:
        mock_agent.return_value = AgentResponse(
            action="refuse",
            message="Not available.",
            latency_ms=10.0,
            cost_usd=0.0,
        )
        # Default API_RATE_LIMIT_PER_MINUTE is 20
        codes = [
            client.post("/ask", json={"question": "What is our profit margin?"}).status_code
            for _ in range(21)
        ]
    assert codes[:20] == [200] * 20
    assert codes[20] == 429
