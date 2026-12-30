"""Swappable LangChain chat model factory and simple cost estimator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.config import Settings, get_settings

# Approximate USD per 1M tokens (input, output) for cost tracking.
# Override or extend as needed for your configured model.
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-1.5-flash": (0.075, 0.30),
    "gemini-1.5-pro": (1.25, 5.00),
}


@dataclass
class LLMCallResult:
    content: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    in_price, out_price = MODEL_PRICING_PER_1M.get(model, (0.0, 0.0))
    return (input_tokens * in_price + output_tokens * out_price) / 1_000_000.0


def get_chat_model(settings: Settings | None = None) -> Any:
    """Instantiate a LangChain chat model based on LLM_PROVIDER and LLM_MODEL."""
    s = settings or get_settings()
    provider = s.llm_provider.lower().strip()

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        kwargs: dict[str, Any] = {
            "model": s.llm_model,
            "temperature": s.llm_temperature,
            "api_key": s.llm_api_key or None,
        }
        if s.llm_base_url:
            kwargs["base_url"] = s.llm_base_url
        return ChatOpenAI(**kwargs)

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=s.llm_model,
            temperature=s.llm_temperature,
            api_key=s.llm_api_key or None,
        )

    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=s.llm_model,
            temperature=s.llm_temperature,
            google_api_key=s.llm_api_key or None,
        )

    if provider == "ollama":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=s.llm_model,
            temperature=s.llm_temperature,
            api_key="ollama",
            base_url=s.llm_base_url or "http://localhost:11434/v1",
        )

    raise ValueError(
        f"Unsupported LLM_PROVIDER '{s.llm_provider}'. "
        "Choose one of: openai, anthropic, google, ollama."
    )


def _extract_text_content(raw_content: Any) -> str:
    """Extract plain text from LangChain response content (str or list of blocks)."""
    if isinstance(raw_content, str):
        return raw_content
    if isinstance(raw_content, list):
        parts: list[str] = []
        for block in raw_content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "\n".join(parts).strip()
    return str(raw_content)


def invoke_llm(llm: Any, model_name: str, messages: list[tuple[str, str]]) -> LLMCallResult:
    """Invoke a LangChain chat model and return text plus token/cost metadata."""
    response = llm.invoke(messages)
    content = _extract_text_content(response.content)

    usage = getattr(response, "usage_metadata", None) or {}
    in_tok = int(usage.get("input_tokens", 0) or 0)
    out_tok = int(usage.get("output_tokens", 0) or 0)
    cost = estimate_cost_usd(model_name, in_tok, out_tok)

    return LLMCallResult(
        content=content,
        input_tokens=in_tok,
        output_tokens=out_tok,
        cost_usd=cost,
    )
