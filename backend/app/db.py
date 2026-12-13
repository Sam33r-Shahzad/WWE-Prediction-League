"""Data access. Routes depend on this small interface only, so tests can swap
in an in-memory fake (see tests/conftest.py)."""
from __future__ import annotations

from typing import Any, Protocol

EVENT_COLUMNS = "id,slug,name,event_date,matches,results_source_url,status,results,notified_at,scored_at,created_at"


class Repo(Protocol):
    def get_event_by_slug(self, slug: str) -> dict | None: ...
    def list_events(self, statuses: list[str], limit: int, descending: bool) -> list[dict]: ...
    def insert_event(self, row: dict) -> dict: ...
    def update_event(self, event_id: str, fields: dict) -> dict: ...
    def get_prediction(self, event_id: str, discord_username: str) -> dict | None: ...
    def upsert_prediction(self, row: dict) -> dict: ...
    def count_predictions(self, event_id: str) -> int: ...
    def event_standings(self, event_id: str) -> list[dict]: ...
    def leaderboard(self, limit: int) -> list[dict]: ...


class SupabaseRepo:
    """Repo backed by supabase-py, using the service-role key (bypasses RLS)."""

    def __init__(self, url: str, service_role_key: str, client=None):
        if client is None:
            from supabase import create_client

            client = create_client(url, service_role_key)
        self._db = client  # anything with .table(name) -> postgrest request builder

    def _t(self, name: str):
        return self._db.table(name)

    @staticmethod
    def _first(data: list[dict[str, Any]] | None) -> dict | None:
        return data[0] if data else None

    # ---- events ---------------------------------------------------------------
    def get_event_by_slug(self, slug: str) -> dict | None:
        res = self._t("events").select(EVENT_COLUMNS).eq("slug", slug).limit(1).execute()
        return self._first(res.data)

    def list_events(self, statuses: list[str], limit: int, descending: bool) -> list[dict]:
        res = (
            self._t("events")
            .select(EVENT_COLUMNS)
            .in_("status", statuses)
            .order("event_date", desc=descending)
            .limit(limit)
            .execute()
        )
        return res.data or []

    def insert_event(self, row: dict) -> dict:
        res = self._t("events").insert(row).execute()
        return res.data[0]

    def update_event(self, event_id: str, fields: dict) -> dict:
        res = self._t("events").update(fields).eq("id", event_id).execute()
        return res.data[0]

    # ---- predictions ----------------------------------------------------------
    def get_prediction(self, event_id: str, discord_username: str) -> dict | None:
        res = (
            self._t("predictions")
            .select("id,submitted_at,updated_at")
            .eq("event_id", event_id)
            .eq("discord_username", discord_username)
            .limit(1)
            .execute()
        )
        return self._first(res.data)

    def upsert_prediction(self, row: dict) -> dict:
        # default_to_null=False: columns we don't send (submitted_at) keep their
        # default on insert and their existing value on update.
        res = (
            self._t("predictions")
            .upsert(row, on_conflict="event_id,discord_username", default_to_null=False)
            .execute()
        )
        return res.data[0]

    def count_predictions(self, event_id: str) -> int:
        res = self._t("predictions").select("id", count="exact", head=True).eq("event_id", event_id).execute()
        return res.count or 0

    def event_standings(self, event_id: str) -> list[dict]:
        res = (
            self._t("predictions")
            .select("display_name,discord_username,points_awarded,correct_picks")
            .eq("event_id", event_id)
            .eq("scored", True)
            .order("points_awarded", desc=True)
            .order("correct_picks", desc=True)
            .execute()
        )
        return res.data or []

    # ---- leaderboard ----------------------------------------------------------
    def leaderboard(self, limit: int) -> list[dict]:
        res = (
            self._t("leaderboard")
            .select("discord_username,display_name,total_points,correct_picks,events_played,updated_at")
            .order("total_points", desc=True)
            .order("correct_picks", desc=True)
            .order("display_name")
            .limit(limit)
            .execute()
        )
        return res.data or []
