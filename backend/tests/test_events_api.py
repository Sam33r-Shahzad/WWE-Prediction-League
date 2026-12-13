from datetime import timedelta

from app.clock import iso

from .conftest import NOW


def test_health(client):
    assert client.get("/api/health").json == {"ok": True, "ai_enabled": False}


def test_list_orders_upcoming_first_then_recent(client, repo):
    repo.add_event(slug="old", status="scored", event_date=NOW - timedelta(days=60))
    repo.add_event(slug="recent", status="scored", event_date=NOW - timedelta(days=5),
                   results=[{"match_no": 1, "winner": "Iyo Sky", "outcome": "win"}])
    repo.add_event(slug="later", event_date=NOW + timedelta(days=40))
    repo.add_event(slug="next", event_date=NOW + timedelta(days=2))
    res = client.get("/api/events")
    assert res.status_code == 200
    assert res.json["server_time"] == iso(NOW)
    assert [e["slug"] for e in res.json["events"]] == ["next", "later", "recent", "old"]
    recent = res.json["events"][2]
    assert recent["results_ready"] is True and recent["match_count"] == 4


def test_list_status_filter_and_limit(client, repo):
    for i in range(3):
        repo.add_event(slug=f"s{i}", status="scored", event_date=NOW - timedelta(days=i + 1))
    repo.add_event(slug="up")
    res = client.get("/api/events?status=scored&limit=2")
    assert [e["slug"] for e in res.json["events"]] == ["s0", "s1"]
    assert client.get("/api/events?status=bogus").status_code == 400
    assert client.get("/api/events?limit=abc").status_code == 400


def test_detail_hides_results_until_scored(client, repo):
    repo.add_event(slug="locked", status="locked", results=[{"match_no": 1, "winner": "Iyo Sky", "outcome": "win"}])
    res = client.get("/api/events/locked")
    assert res.json["event"]["results"] is None
    assert res.json["standings"] is None
    assert res.json["prediction_count"] == 0
    assert client.get("/api/events/missing").status_code == 404


def test_standings_competition_rank(client, repo):
    e = repo.add_event(status="scored", results=[])
    for name, pts, cor in [("A", 40, 3), ("B", 30, 2), ("C", 30, 2), ("D", 30, 1), ("E", 0, 0)]:
        repo.predictions.append({"id": name, "event_id": e["id"], "discord_username": name.lower(),
                                 "display_name": name, "picks": {}, "scored": True,
                                 "points_awarded": pts, "correct_picks": cor})
    standings = client.get("/api/events/demo").json["standings"]
    assert [(s["display_name"], s["rank"]) for s in standings] == [("A", 1), ("B", 2), ("C", 2), ("D", 4), ("E", 5)]


def test_leaderboard_ranks_and_ties(client, repo):
    for name, pts, cor in [("Ace", 100, 9), ("Bo", 80, 7), ("Cy", 80, 7), ("Di", 80, 6)]:
        repo.leaders.append({"discord_username": name.lower(), "display_name": name, "total_points": pts,
                             "correct_picks": cor, "events_played": 3, "updated_at": iso(NOW)})
    res = client.get("/api/leaderboard?limit=10")
    assert [(r["display_name"], r["rank"]) for r in res.json["standings"]] == [
        ("Ace", 1), ("Bo", 2), ("Cy", 2), ("Di", 4)
    ]
    assert res.json["updated_at"] == iso(NOW)
    assert client.get("/api/leaderboard").json["standings"][0]["events_played"] == 3


def test_empty_leaderboard(client):
    assert client.get("/api/leaderboard").json == {"standings": [], "updated_at": None}


def test_cors(client):
    ok = client.get("/api/events", headers={"Origin": "http://localhost:5173"})
    assert ok.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
    blocked = client.get("/api/events", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in blocked.headers
    pre = client.options("/api/admin/events", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "X-Admin-Key, Content-Type"})
    assert "x-admin-key" in pre.headers.get("Access-Control-Allow-Headers", "").lower()


def test_unknown_route_is_json(client):
    res = client.get("/api/nope")
    assert res.status_code == 404
    assert res.json["error"]["code"] == "not_found"
