"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONTRACT_", extra="ignore")

    database_url: str | None = None          # None: in-memory store (tests, local demo)
    model_provider: str = "offline"          # "offline" or "bedrock"
    bedrock_model_id: str = "anthropic.claude-3-5-haiku-20241022-v1:0"
    aws_region: str = "us-east-1"
    guardrail_id: str | None = None          # Bedrock Guardrail id; None: no guardrail call
    input_price_per_1k: float = 0.0008       # illustrative price in USD per 1,000 input tokens
    output_price_per_1k: float = 0.004       # illustrative price in USD per 1,000 output tokens
    budget_per_contract_usd: float = 0.05    # Requirement: cost per contract is under the set budget
    renewal_alert_days: int = 90             # Requirement: alert 90 days before a renewal date


@lru_cache
def get_settings() -> Settings:
    return Settings()
