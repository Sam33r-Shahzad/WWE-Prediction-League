"""POST /api/predictions — the single validator for picks (React + n8n form)."""
from __future__ import annotations

from flask import Blueprint
from pydantic import BaseModel, ConfigDict, Field

from ..clock import iso, now, parse_ts
from ..deps import get_config, get_repo, json_body
from ..errors import ApiError
from ..extensions import PREDICTION_LIMIT, limiter
from ..services.notify import notify_prediction_saved
from ..services.picks import canonicalize_picks, picks_open

bp = Blueprint("predictions", __name__)


class PredictionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event_slug: str = Field(min_length=1, max_length=64)
    discord_username: str = Field(min_length=2, max_length=32)
    picks: dict[str, str] = Field(max_length=20)


@bp.post("/api/predictions")
@limiter.limit(PREDICTION_LIMIT)
def submit_prediction():
    body = PredictionIn.model_validate(json_body())
    repo = get_repo()

    event = repo.get_event_by_slug(body.event_slug)
    if event is None:
        raise ApiError(404, "not_found", f"No event with slug '{body.event_slug}'.")

    if not picks_open(event, now()):
        closed_at = iso(parse_ts(event["event_date"]))
        raise ApiError(409, "deadline_passed", f"Picks for {event['name']} closed at {closed_at}.")

    canonical, errors = canonicalize_picks(event.get("matches") or [], body.picks)
    if errors:
        raise ApiError(400, "invalid_picks", "Some picks don't match the card.", [e.as_dict() for e in errors])
    if not canonical:
        raise ApiError(400, "invalid_picks", "Pick at least one winner.")

    username = body.discord_username.lower()
    existing = repo.get_prediction(event["id"], username)
    saved = repo.upsert_prediction(
        {
            "event_id": event["id"],
            "discord_username": username,
            "display_name": body.discord_username,
            "picks": canonical,
            "updated_at": iso(now()),
        }
    )
    is_update = existing is not None

    cfg = get_config()
    notify_prediction_saved(
        cfg.n8n_prediction_webhook_url,
        cfg.n8n_webhook_secret,
        {
            "event_name": event["name"],
            "event_slug": event["slug"],
            "display_name": body.discord_username,
            "pick_count": len(canonical),
            "is_update": is_update,
        },
    )

    return {
        "prediction": {
            "event_slug": event["slug"],
            "display_name": body.discord_username,
            "picks": canonical,
            "updated_at": iso(parse_ts(saved["updated_at"])),
        },
        "is_update": is_update,
    }, (200 if is_update else 201)
