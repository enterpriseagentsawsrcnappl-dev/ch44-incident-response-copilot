"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INCIDENT_", extra="ignore")

    database_url: str | None = None      # None: in-memory store (tests, local demo)
    model_provider: str = "offline"      # the cause analyser is rule-based; no LLM adapter in this project
    evidence_source: str = "replay"      # "replay" (synthetic incidents) or "aws" (read-only CloudWatch and X-Ray)
    aws_region: str = "us-east-1"
    log_window_minutes: int = 30         # PRD: last 30 minutes of logs for the affected service
    max_causes: int = 3                  # PRD: up to three likely causes


@lru_cache
def get_settings() -> Settings:
    return Settings()
