from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )
    app_env: Literal["development", "staging", "production"] = "development"
    database_url: PostgresDsn
    auth_database_url: PostgresDsn | None = None
    access_database_url: PostgresDsn | None = None
    redis_url: RedisDsn | None = None
    mailbox: Path = Path(".mailbox")
    browser_origin: str = "https://localhost:5173"
    cors_origins: str = "http://localhost:3000,https://localhost:5173"
    signing_key: Path | None = None
    signing_kid: str = "local"
    previous_public_key: Path | None = None
    previous_kid: str = "previous"

    # AI / LLM & Embedding settings (default safe/mock)
    model_provider: Literal["mock", "openai", "gemini"] = "mock"
    external_ai_enabled: bool = False
    allow_paid_extraction: str = "no"
    allow_paid_assistant: str = "no"
    openai_api_key: SecretStr | None = None
    openai_chat_model: str = "gpt-4.1-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_embedding_dimensions: int = Field(default=384, ge=64, le=3072)
    gemini_api_key: SecretStr | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    gemini_chat_model: str = "gemini-2.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"
    token_cap: int = Field(default=0, ge=0)
    extraction_input_nanousd: int = Field(default=0, ge=0)
    extraction_output_nanousd: int = Field(default=0, ge=0)
    extraction_redis_url: RedisDsn | None = None

    # Simulated .txt transcript organization
    simulation_org_dir: Path = Path("tests/fixtures/org_sim")
    simulation_org_name: str = "Acme Payments (Sim)"

    @field_validator(
        "auth_database_url",
        "access_database_url",
        "redis_url",
        "extraction_redis_url",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def allowed_origins(self) -> list[str]:
        """Return deduplicated CORS origins including browser_origin."""
        origins = [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]
        if self.browser_origin and self.browser_origin not in origins:
            origins.append(self.browser_origin)
        return origins
