"""POST /api/admin/events — create or edit an event by slug (X-Admin-Key)."""
from __future__ import annotations

import hmac
from functools import wraps

from flask import Blueprint, request

from ..clock import now
from ..deps import get_config, get_repo, json_body
from ..errors import ApiError
from ..extensions import ADMIN_LIMIT, limiter
from ..services.events import parse_event_payload, plan_event_write
from .events import event_detail

bp = Blueprint("admin", __name__)


def require_admin(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        expected = get_config().admin_api_key
        provided = request.headers.get("X-Admin-Key", "")
        if not expected or not hmac.compare_digest(provided.encode(), expected.encode()):
            raise ApiError(401, "unauthorized", "A valid X-Admin-Key header is required.")
        return view(*args, **kwargs)

    return wrapper


@bp.post("/api/admin/events")
@limiter.limit(ADMIN_LIMIT)
@require_admin
def upsert_event():
    event_in = parse_event_payload(json_body())
    repo = get_repo()
    existing = repo.get_event_by_slug(event_in.slug)
    count = repo.count_predictions(existing["id"]) if existing else 0

    fields, warnings = plan_event_write(event_in, existing, now(), count)
    if existing is None:
        saved = repo.insert_event(fields)
        status = 201
    else:
        saved = repo.update_event(existing["id"], fields)
        status = 200
    return {"event": event_detail(saved), "warnings": warnings}, status
