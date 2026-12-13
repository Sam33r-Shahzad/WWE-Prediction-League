"""Checks the PostgREST requests SupabaseRepo actually sends (no network)."""
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from postgrest import SyncPostgrestClient

from app.db import SupabaseRepo


@pytest.fixture
def captured():
    calls = []
    replies = {}

    def handler(request: httpx.Request):
        calls.append(request)
        body = replies.get(request.url.path, [{"id": "1", "updated_at": "2026-12-13T18:00:00+00:00"}])
        headers = {"content-range": "0-0/7"}
        return httpx.Response(200, json=body, headers=headers)

    http = httpx.Client(base_url="https://x.supabase.co/rest/v1", transport=httpx.MockTransport(handler))
    pg = SyncPostgrestClient("https://x.supabase.co/rest/v1", http_client=http)

    class Client:
        def table(self, name):
            return pg.from_(name)

    return SupabaseRepo("unused", "unused", client=Client()), calls


def q(req):
    return {k: v[0] if len(v) == 1 else v for k, v in parse_qs(urlparse(str(req.url)).query).items()}


def test_upsert_prediction_request(captured):
    repo, calls = captured
    repo.upsert_prediction({"event_id": "e", "discord_username": "u", "picks": {"1": "A"}, "updated_at": "t"})
    req = calls[0]
    assert req.method == "POST" and req.url.path.endswith("/predictions")
    assert q(req)["on_conflict"] == "event_id,discord_username"
    prefer = req.headers["prefer"]
    assert "resolution=merge-duplicates" in prefer
    assert "missing=default" in prefer  # submitted_at keeps its default / existing value
    assert json.loads(req.content)["picks"] == {"1": "A"}


def test_list_events_request(captured):
    repo, calls = captured
    repo.list_events(["locked", "scored"], 5, descending=True)
    params = q(calls[0])
    assert params["status"] == "in.(locked,scored)"
    assert params["order"] == "event_date.desc"
    assert params["limit"] == "5"


def test_count_predictions_uses_head_count(captured):
    repo, calls = captured
    assert repo.count_predictions("e") == 7
    assert calls[0].method == "HEAD"
    assert "count=exact" in calls[0].headers["prefer"]
    assert q(calls[0])["event_id"] == "eq.e"


def test_leaderboard_order(captured):
    repo, calls = captured
    repo.leaderboard(10)
    assert q(calls[0])["order"] == "total_points.desc,correct_picks.desc,display_name.asc"


def test_get_event_by_slug_empty(captured):
    repo, calls = captured
    calls.clear()
    # simulate no rows
    repo._db = type("C", (), {"table": lambda self, n: SyncPostgrestClient(
        "https://x/rest/v1", http_client=httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json=[])))).from_(n)})()
    assert repo.get_event_by_slug("nope") is None
