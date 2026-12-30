"""
Self-Correcting API Broker — application configuration.

All settings are loaded from environment variables (with .env file support).
Secrets are never hardcoded.
"""

from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class VerificationRule(BaseModel):
    """Operator-managed per ApiVersion rule. Only relative, correlation-bound GET polling."""
    model_config = ConfigDict(extra="forbid")
    success: dict[str, str | bool | int] = Field(min_length=1, max_length=12)
    failure: dict[str, str | bool | int] = Field(default_factory=dict, max_length=12)
    status_path: str | None = Field(default=None, pattern=r"^/(?:[a-zA-Z0-9_-]+/)+\{correlation_id\}$", max_length=200)

    def matches(self, body, *, failure=False):
        def match(key, expected):
            current = body
            for name in key.split("."):
                if not isinstance(current, dict) or name not in current:
                    return False
                current = current[name]
            return type(current) is type(expected) and current == expected

        checks = self.failure if failure else self.success
        return (any if failure else all)(match(k, v) for k, v in checks.items())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: Literal["development", "testing", "production"] = "development"
    secret_key: str = Field(min_length=32)
    log_level: str = "INFO"

    # Database
    database_url: str
    database_url_sync: str
    test_database_url: str = ""

    # LLM providers — all optional; broker degrades gracefully without them
    llm_enabled: bool = True
    public_repair_symbols: tuple[str, ...] = ()
    skip_redundant_mock: bool = False
    llm_provider: Literal["gemini", "groq", "mock"] = "mock"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    llm_max_tokens: int = Field(default=2048, ge=1, le=16384)
    llm_timeout_seconds: int = Field(default=30, ge=1, le=120)
    llm_call_upper_bound_usd: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    llm_cost_budget_usd_per_request: float = Field(default=0.05, ge=0, allow_inf_nan=False)

    # Recovery engine thresholds (configurable experimental parameters)
    confidence_threshold: float = 0.65
    min_evidence_count: int = 2
    ranking_weight_graph_similarity: float = 0.30
    ranking_weight_historical_success: float = 0.25
    ranking_weight_schema_compatibility: float = 0.20
    ranking_weight_failure_match: float = 0.15
    ranking_weight_provenance_quality: float = 0.10

    # Upstream execution
    approval_ttl_seconds: int = Field(default=1800, ge=60, le=86400)
    request_max_bytes: int = Field(default=1048576, ge=1024, le=16777216)
    upstream_max_bytes: int = Field(default=4194304, ge=1024, le=16777216)
    dispatches_per_minute: int = Field(default=100, ge=1)
    recoveries_per_minute: int = Field(default=50, ge=1)
    model_calls_per_minute: int = Field(default=10, ge=0)
    verification_rules: dict[str, VerificationRule] = Field(default_factory=dict)
    circuit_failures: int = Field(default=6, ge=2, le=100)
    circuit_seconds: int = Field(default=30, ge=1, le=3600)
    api_retries_per_minute: int = Field(default=30, ge=1)
    request_deadline_seconds: int = Field(default=65, ge=1, le=600)
    poll_interval_seconds: int = Field(default=30, ge=5, le=3600)
    operation_ttl_seconds: int = Field(default=86400, ge=60)
    upstream_timeout_seconds: int = Field(default=30, ge=1, le=120)
    upstream_max_redirects: int = Field(default=3, ge=0, le=5)
    upstream_verify_tls: bool = True
    upstream_allowed_hosts: str = ""  # comma-separated; empty = registry only

    # CORS
    cors_allow_origins: str = "http://localhost:3000,http://localhost:3005"

    # JWT
    jwt_access_token_expire_minutes: int = 60

    @field_validator("secret_key")
    @classmethod
    def secret_key_must_not_be_placeholder(cls, v: str) -> str:
        forbidden = {"change-me", "changeme", "secret", "placeholder"}
        if any(f in v.lower() for f in forbidden) and len(v) < 32:
            raise ValueError(
                "SECRET_KEY appears to be a placeholder. "
                "Set a real secret (≥32 chars) in your .env file."
            )
        return v

    @model_validator(mode="after")
    def production_controls(self):
        if self.app_env != "production":
            return self
        from urllib.parse import urlsplit
        if len(set(self.secret_key)) < 12 or any(x in self.secret_key.lower() for x in
                ("changeme", "change-me", "placeholder", "dev-secret", "test-secret")):
            raise ValueError("Configure a unique production signing secret")
        for url in (self.database_url, self.database_url_sync):
            db = urlsplit(url)
            if not db.scheme.startswith("postgresql") or any(x in (db.password or "").lower()
                    for x in ("changeme", "change-me", "test_password", "placeholder")):
                raise ValueError("Configure production PostgreSQL credentials")
        for origin in self.cors_origins_list:
            parsed = urlsplit(origin)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or "*" in origin or parsed.path or parsed.query or parsed.fragment):
                raise ValueError("CORS requires exact HTTPS origins in production")
        if not self.upstream_verify_tls or not self.allowed_upstream_hosts or any("*" in h for h in self.allowed_upstream_hosts):
            raise ValueError("Production requires verified TLS and an explicit upstream host list")
        if self.llm_enabled and self.llm_provider != "mock" and not getattr(self, self.llm_provider + "_api_key").strip():
            raise ValueError("Configure provider credentials or disable LLM escalation")
        return self

    @property
    def ranking_weights(self) -> dict[str, float]:
        return {
            "graph_similarity": self.ranking_weight_graph_similarity,
            "historical_success": self.ranking_weight_historical_success,
            "schema_compatibility": self.ranking_weight_schema_compatibility,
            "failure_match": self.ranking_weight_failure_match,
            "provenance_quality": self.ranking_weight_provenance_quality,
        }

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]

    @property
    def allowed_upstream_hosts(self) -> list[str]:
        return [h.strip() for h in self.upstream_allowed_hosts.split(",") if h.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
