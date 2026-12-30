"""Centralized configuration loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # MySQL connection
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_analytics_db: str = "analytics"
    mysql_ro_user: str = "analytics_ro"
    mysql_ro_password: str = "analytics_ro_pass"

    # Swappable LLM configuration
    llm_provider: str = "openai"  # openai | anthropic | google | ollama
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""
    llm_base_url: str | None = None
    llm_temperature: float = 0.0

    # Agent safety limits
    agent_query_timeout_sec: int = 10
    agent_max_rows: int = 1000
    agent_max_retries: int = 2

    # API rate limiting
    api_rate_limit_per_minute: int = 20

    @property
    def max_execution_time_ms(self) -> int:
        return self.agent_query_timeout_sec * 1000


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
