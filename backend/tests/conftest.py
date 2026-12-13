from __future__ import annotations

import copy
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.clock import iso
from app.config import Config
from app.services.openrouter import AIService

NOW = datetime(2026, 12, 13, 18, 0, tzinfo=timezone.utc)
ADMIN_KEY = "test-admin-key"

CARD = [
    {"match_no": 1, "title": "Women's World Championship", "participants": ["Iyo Sky", "Rhea Ripley", "Bianca Belair"], "is_main_event": False},
    {"match_no": 2, "title": "Intercontinental Championship", "participants": ["Bron Breakker", "Finn Bálor", "Penta"], "is_main_event": False},
    {"match_no": 3, "title": "Tag Team Match", "participants": ["The Usos", "The Usos Jr", "DIY"], "is_main_event": False},
    {"match_no": 4, "title": "Undisputed WWE Championship", "participants": ["Cody Rhodes", "John Cena"], "is_main_event": True},
]


class FakeRepo:
    """In-memory stand-in for SupabaseRepo with the same method contract."""

    def __init__(self):
        self.events: dict[str, dict] = {}
        self.predictions: list[dict] = []
        self.leaders: list[dict] = []

    # helpers for tests
    def add_event(self, slug="demo", status="upcoming", event_date=None, matches=None, results=None, name="Demo Show"):
        row = {
            "id": str(uuid.uuid4()),
            "slug": slug,
            "name": name,
            "event_date": iso(event_date or NOW + timedelta(days=3)),
            "matches": copy.deepcopy(matches if matches is not None else CARD),
            "results_source_url": "https://en.wikipedia.org/wiki/Demo",
            "status": status,
            "results": results,
            "notified_at": None,
            "scored_at": None,
            "created_at": iso(NOW),
        }
        self.events[row["id"]] = row
        return row

    # Repo contract
    def get_event_by_slug(self, slug):
        return next((copy.deepcopy(e) for e in self.events.values() if e["slug"] == slug), None)

    def list_events(self, statuses, limit, descending):
        rows = [e for e in self.events.values() if e["status"] in statuses]
        rows.sort(key=lambda e: e["event_date"], reverse=descending)
        return copy.deepcopy(rows[:limit])

    def insert_event(self, row):
        new = {"id": str(uuid.uuid4()), "status": "upcoming", "results": None, "notified_at": None,
               "scored_at": None, "created_at": iso(NOW), **copy.deepcopy(row)}
        self.events[new["id"]] = new
        return copy.deepcopy(new)

    def update_event(self, event_id, fields):
        self.events[event_id].update(copy.deepcopy(fields))
        return copy.deepcopy(self.events[event_id])

    def get_prediction(self, event_id, discord_username):
        return next((copy.deepcopy(p) for p in self.predictions
                     if p["event_id"] == event_id and p["discord_username"] == discord_username), None)

    def upsert_prediction(self, row):
        for p in self.predictions:
            if p["event_id"] == row["event_id"] and p["discord_username"] == row["discord_username"]:
                p.update(copy.deepcopy(row))
                return copy.deepcopy(p)
        new = {"id": str(uuid.uuid4()), "submitted_at": iso(NOW), "scored": False,
               "points_awarded": None, "correct_picks": None, **copy.deepcopy(row)}
        self.predictions.append(new)
        return copy.deepcopy(new)

    def count_predictions(self, event_id):
        return sum(1 for p in self.predictions if p["event_id"] == event_id)

    def event_standings(self, event_id):
        rows = [p for p in self.predictions if p["event_id"] == event_id and p["scored"]]
        rows.sort(key=lambda p: (-(p["points_awarded"] or 0), -(p["correct_picks"] or 0)))
        return [{k: p[k] for k in ("display_name", "discord_username", "points_awarded", "correct_picks")} for p in rows]

    def leaderboard(self, limit):
        rows = sorted(self.leaders, key=lambda r: (-r["total_points"], -r["correct_picks"], r["display_name"]))
        return copy.deepcopy(rows[:limit])


def make_config(**overrides) -> Config:
    base = dict(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-key",
        cors_origins=["http://localhost:5173"],
        admin_api_key=ADMIN_KEY,
        n8n_prediction_webhook_url="https://n8n.example.com/webhook/prediction-saved",
        n8n_webhook_secret="shh",
        openrouter_api_key="",
        ratelimit_enabled=False,
    )
    base.update(overrides)
    return Config(**base)


@pytest.fixture
def frozen_now(monkeypatch):
    """Freeze app clock at NOW; tests can move it with frozen_now.set(dt)."""

    class Clock:
        value = NOW

        def set(self, dt):
            Clock.value = dt

    clock = Clock()
    for module in ("app.clock", "app.routes.events", "app.routes.predictions", "app.routes.admin"):
        monkeypatch.setattr(f"{module}.now", lambda: Clock.value)
    return clock


@pytest.fixture
def notifications(monkeypatch):
    """Capture n8n webhook calls instead of making HTTP requests."""
    calls: list[dict] = []

    class Resp:
        status_code = 200

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return Resp()

    monkeypatch.setattr("app.services.notify.requests.post", fake_post)
    return calls


@pytest.fixture
def repo():
    return FakeRepo()


@pytest.fixture
def make_app(repo, frozen_now, notifications):
    def _make(config: Config | None = None, ai: AIService | None = None):
        app = create_app(config or make_config(), repo=repo, ai=ai)
        app.testing = True
        return app

    return _make


@pytest.fixture
def client(make_app):
    return make_app().test_client()
