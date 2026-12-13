"""Uniform JSON error responses: {"error": {"code", "message", "details"?}}."""
from __future__ import annotations

import logging
from typing import Any

from flask import Flask, jsonify
from flask_limiter.errors import RateLimitExceeded
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException

log = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def error_body(code: str, message: str, details: Any = None) -> dict:
    err: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        err["details"] = details
    return {"error": err}


def pydantic_details(exc: ValidationError) -> list[dict]:
    return [
        {"field": ".".join(str(p) for p in e["loc"]) or None, "message": e["msg"]}
        for e in exc.errors(include_url=False)
    ]


_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
    415: "unsupported_media_type",
}


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def _api_error(exc: ApiError):
        return jsonify(error_body(exc.code, exc.message, exc.details)), exc.status

    @app.errorhandler(ValidationError)
    def _validation_error(exc: ValidationError):
        return jsonify(error_body("validation_error", "Request body is invalid.", pydantic_details(exc))), 400

    @app.errorhandler(RateLimitExceeded)
    def _rate_limited(exc: RateLimitExceeded):
        return jsonify(error_body("rate_limited", f"Too many requests: limit is {exc.description}.")), 429

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):
        status = exc.code or 500
        return jsonify(error_body(_HTTP_CODES.get(status, "http_error"), exc.description or exc.name)), status

    @app.errorhandler(Exception)
    def _unhandled(exc: Exception):
        log.exception("Unhandled error")
        return jsonify(error_body("internal_error", "Something went wrong.")), 500
