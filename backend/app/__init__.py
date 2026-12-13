"""App factory for the WWE Fantasy League API."""
from __future__ import annotations

import logging

from flask import Flask
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Config
from .db import Repo, SupabaseRepo
from .errors import register_error_handlers
from .extensions import limiter
from .services.openrouter import AIService


def create_app(config: Config | None = None, repo: Repo | None = None, ai: AIService | None = None) -> Flask:
    config = config or Config.from_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = Flask(__name__)
    app.json.sort_keys = False
    app.config.update(
        MAX_CONTENT_LENGTH=64 * 1024,
        RATELIMIT_ENABLED=config.ratelimit_enabled,
        RATELIMIT_STORAGE_URI=config.ratelimit_storage_uri,
        RATELIMIT_HEADERS_ENABLED=True,
    )
    if config.proxy_fix_hops > 0:
        hops = config.proxy_fix_hops
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)  # type: ignore[method-assign]

    app.extensions["wwe"] = {
        "config": config,
        "repo": repo or SupabaseRepo(config.supabase_url, config.supabase_service_role_key),
        "ai": ai
        or AIService(config.openrouter_api_key, config.llm_model, config.app_base_url, config.ai_cache_ttl_seconds),
    }

    CORS(
        app,
        resources={r"/api/*": {"origins": config.cors_origins}},
        methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Admin-Key", "X-Client"],
        supports_credentials=False,
        max_age=600,
    )
    limiter.init_app(app)
    register_error_handlers(app)

    from .routes import admin, events, health, leaderboard, predictions

    for module in (health, events, predictions, leaderboard, admin):
        app.register_blueprint(module.bp)

    return app
