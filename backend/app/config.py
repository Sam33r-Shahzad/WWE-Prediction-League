"""Environment-driven configuration, validated at startup."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

REQUIRED = ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "CORS_ORIGINS")


class ConfigError(RuntimeError):
    """Raised when required environment variables are missing or invalid."""


def _int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Config:
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    cors_origins: list[str] = field(default_factory=list)
    admin_api_key: str = ""
    n8n_prediction_webhook_url: str = ""
    n8n_webhook_secret: str = ""
    openrouter_api_key: str = ""
    llm_model: str = "anthropic/claude-sonnet-4.5"
    app_base_url: str = "http://localhost:5173"
    ai_cache_ttl_seconds: int = 21600
    ratelimit_storage_uri: str = "memory://"
    ratelimit_enabled: bool = True
    proxy_fix_hops: int = 0
    port: int = 5001

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()
        missing = [name for name in REQUIRED if not os.getenv(name, "").strip()]
        if missing:
            raise ConfigError(
                "Missing required environment variables: "
                + ", ".join(missing)
                + ". Copy backend/.env.example to backend/.env and fill them in."
            )
        return cls(
            supabase_url=os.environ["SUPABASE_URL"].strip().rstrip("/"),
            supabase_service_role_key=os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip(),
            cors_origins=[o.strip().rstrip("/") for o in os.environ["CORS_ORIGINS"].split(",") if o.strip()],
            admin_api_key=os.getenv("ADMIN_API_KEY", "").strip(),
            n8n_prediction_webhook_url=os.getenv("N8N_PREDICTION_WEBHOOK_URL", "").strip(),
            n8n_webhook_secret=os.getenv("N8N_WEBHOOK_SECRET", "").strip(),
            openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
            llm_model=os.getenv("LLM_MODEL", "").strip() or "anthropic/claude-sonnet-4.5",
            app_base_url=os.getenv("APP_BASE_URL", "").strip() or "http://localhost:5173",
            ai_cache_ttl_seconds=_int("AI_CACHE_TTL_SECONDS", 21600),
            ratelimit_storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "").strip() or "memory://",
            proxy_fix_hops=_int("PROXY_FIX_HOPS", 0),
            port=_int("PORT", 5001),
        )
