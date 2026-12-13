from __future__ import annotations

from flask import Blueprint

from ..clock import iso, parse_ts
from ..deps import get_repo
from ..services.ranking import competition_rank
from .events import int_arg

bp = Blueprint("leaderboard", __name__)


@bp.get("/api/leaderboard")
def leaderboard():
    limit = int_arg("limit", 50, 1, 200)
    rows = get_repo().leaderboard(limit)
    standings = competition_rank(
        [
            {
                "display_name": r.get("display_name") or r["discord_username"],
                "total_points": r["total_points"],
                "correct_picks": r["correct_picks"],
                "events_played": r["events_played"],
            }
            for r in rows
        ],
        key=lambda r: (r["total_points"], r["correct_picks"]),
    )
    updated = max((parse_ts(r["updated_at"]) for r in rows if r.get("updated_at")), default=None)
    return {"standings": standings, "updated_at": iso(updated) if updated else None}
