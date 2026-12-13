"""Public event reads + optional AI preview/recap. Never returns anyone's picks."""
from __future__ import annotations

from flask import Blueprint, request

from ..clock import iso, now, parse_ts
from ..deps import get_ai, get_repo
from ..errors import ApiError
from ..extensions import AI_LIMIT, limiter
from ..services.ranking import competition_rank

bp = Blueprint("events", __name__)

STATUSES = ("upcoming", "locked", "scored")


def int_arg(name: str, default: int, lo: int, hi: int) -> int:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ApiError(400, "validation_error", f"Query parameter '{name}' must be an integer.") from exc
    return max(lo, min(hi, value))


def load_event(slug: str) -> dict:
    event = get_repo().get_event_by_slug(slug)
    if event is None:
        raise ApiError(404, "not_found", f"No event with slug '{slug}'.")
    return event


def event_summary(e: dict) -> dict:
    return {
        "slug": e["slug"],
        "name": e["name"],
        "event_date": iso(parse_ts(e["event_date"])),
        "status": e["status"],
        "match_count": len(e.get("matches") or []),
        "results_ready": e["status"] == "scored" and bool(e.get("results")),
    }


def event_detail(e: dict) -> dict:
    scored = e["status"] == "scored"
    return {
        "slug": e["slug"],
        "name": e["name"],
        "event_date": iso(parse_ts(e["event_date"])),
        "status": e["status"],
        "matches": e.get("matches") or [],
        "results": e.get("results") if scored else None,
        "results_source_url": e.get("results_source_url"),
    }


@bp.get("/api/events")
def list_events():
    raw = request.args.get("status") or ",".join(STATUSES)
    statuses = [s.strip() for s in raw.split(",") if s.strip()]
    bad = [s for s in statuses if s not in STATUSES]
    if bad or not statuses:
        raise ApiError(400, "validation_error", f"status must be a comma-separated subset of {', '.join(STATUSES)}.")
    limit = int_arg("limit", 20, 1, 100)

    repo = get_repo()
    rows: list[dict] = []
    if "upcoming" in statuses:
        rows += repo.list_events(["upcoming"], limit, descending=False)
    others = [s for s in statuses if s != "upcoming"]
    if others:
        rows += repo.list_events(others, limit, descending=True)

    return {"server_time": iso(now()), "events": [event_summary(e) for e in rows[:limit]]}


@bp.get("/api/events/<slug>")
def get_event(slug: str):
    repo = get_repo()
    event = load_event(slug)
    standings = None
    if event["status"] == "scored":
        rows = [
            {
                "display_name": r.get("display_name") or r["discord_username"],
                "points_awarded": r.get("points_awarded") or 0,
                "correct_picks": r.get("correct_picks") or 0,
            }
            for r in repo.event_standings(event["id"])
        ]
        rows.sort(key=lambda r: (-r["points_awarded"], -r["correct_picks"], r["display_name"].casefold()))
        standings = competition_rank(rows, key=lambda r: (r["points_awarded"], r["correct_picks"]))

    return {
        "server_time": iso(now()),
        "event": event_detail(event),
        "prediction_count": repo.count_predictions(event["id"]),
        "standings": standings,
    }


def _require_ai():
    ai = get_ai()
    if not ai.enabled:
        raise ApiError(503, "ai_disabled", "AI features are not configured on this server.")
    return ai


@bp.get("/api/events/<slug>/preview")
@limiter.limit(AI_LIMIT)
def preview(slug: str):
    ai = _require_ai()
    event = load_event(slug)
    if event["status"] not in ("upcoming", "locked"):
        raise ApiError(409, "not_available", "Previews are only available before results are in.")
    if not event.get("matches"):
        raise ApiError(409, "not_available", "This event has no matches yet.")
    previews, cached = ai.preview(event)
    return {"previews": previews, "model": ai.model, "cached": cached}


@bp.get("/api/events/<slug>/recap")
@limiter.limit(AI_LIMIT)
def recap(slug: str):
    ai = _require_ai()
    event = load_event(slug)
    if event["status"] != "scored" or not event.get("results"):
        raise ApiError(409, "not_available", "A recap is available once the event has been scored.")
    text, cached = ai.recap(event)
    return {"recap": text, "model": ai.model, "cached": cached}
