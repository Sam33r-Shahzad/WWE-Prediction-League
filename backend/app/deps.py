"""Accessors for per-app services stored on app.extensions."""
from __future__ import annotations

from flask import current_app, request

from .config import Config
from .db import Repo
from .errors import ApiError
from .services.openrouter import AIService


def get_config() -> Config:
    return current_app.extensions["wwe"]["config"]


def get_repo() -> Repo:
    return current_app.extensions["wwe"]["repo"]


def get_ai() -> AIService:
    return current_app.extensions["wwe"]["ai"]


def json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "bad_request", "Expected a JSON object body with Content-Type: application/json.")
    return data
