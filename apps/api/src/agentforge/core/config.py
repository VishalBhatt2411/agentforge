"""Application settings (12-factor). Fails fast on unsafe combinations."""

from __future__ import annotations

import base64
from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "test", "staging", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    environment: Environment = "local"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Database: three distinct roles (ADR-0006). The app/worker roles are NOBYPASSRLS non-owners.
    database_url: str = "postgresql+psycopg://agentforge_app:agentforge_app@127.0.0.1:5544/agentforge"
    worker_database_url: str | None = None
    migration_database_url: str = "postgresql+psycopg://postgres@127.0.0.1:5544/agentforge"
    db_pool_size: int = 10
    db_statement_timeout_ms: int = 30_000

    # Auth (ADR-0004)
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    dev_auth_enabled: bool = False
    dev_auth_secret: SecretStr = SecretStr("dev-only-secret-change-me-dev-only-secret")
    dev_auth_issuer: str = "agentforge-dev"

    # Crypto (ADR-0005)
    key_provider: Literal["local"] = "local"
    master_key: SecretStr | None = None  # base64, 32 bytes. Local provider only.
    kms_key_id: str | None = None

    # Storage
    storage_backend: Literal["local"] = "local"
    storage_local_root: str = ".localdata/storage"
    template_library_path: str | None = None  # default: <repo>/template-library

    # Salesforce
    salesforce_client_id: str | None = None
    salesforce_client_secret: SecretStr | None = None
    salesforce_redirect_uri: str = "http://localhost:3000/salesforce/callback"
    salesforce_scopes: str = "api refresh_token"
    salesforce_default_api_version: str = "68.0"
    sf_cli_path: str = "sf"
    cli_workspace_root: str | None = None  # parent dir for per-job CLI workspaces (default: system temp)
    sf_cli_timeout_seconds: int = 1800
    salesforce_http_timeout_seconds: float = 30.0

    allow_local_key_provider: bool = False  # explicit acknowledgement required in staging/production

    # AI (ADR-0009)
    llm_provider: Literal["heuristic", "anthropic"] = "heuristic"
    llm_model: str = "claude-sonnet-5-5"
    llm_api_key: SecretStr | None = None
    llm_max_repair_retries: int = 2

    # Jobs (ADR-0003)
    job_poll_interval_seconds: float = 1.0
    job_lock_timeout_seconds: int = 900
    job_default_max_attempts: int = 3

    @model_validator(mode="after")
    def _safety(self) -> Self:
        if self.dev_auth_enabled and self.environment != "local":
            raise ValueError("DEV_AUTH_ENABLED is only permitted when ENVIRONMENT=local (ADR-0004)")
        if self.environment in {"staging", "production"}:
            if not (self.oidc_issuer and self.oidc_audience):
                raise ValueError("OIDC_ISSUER and OIDC_AUDIENCE are required outside local/test")
            if self.llm_provider == "heuristic":
                raise ValueError("LLM_PROVIDER=heuristic is for offline/dev use only")
            if self.key_provider == "local" and not self.allow_local_key_provider:
                raise ValueError(
                    "KEY_PROVIDER=local keeps the master key in the environment (ADR-0005); use a KMS adapter, or set "
                    "ALLOW_LOCAL_KEY_PROVIDER=true to accept that risk explicitly"
                )
        if self.master_key is not None:
            raw = base64.b64decode(self.master_key.get_secret_value(), validate=True)
            if len(raw) != 32:
                raise ValueError("MASTER_KEY must be 32 bytes (base64-encoded)")
        return self

    @property
    def effective_worker_database_url(self) -> str:
        return self.worker_database_url or self.database_url

    @property
    def sf_scope_set(self) -> frozenset[str]:
        return frozenset(self.salesforce_scopes.split())


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
