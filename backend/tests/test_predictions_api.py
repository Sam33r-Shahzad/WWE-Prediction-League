from datetime import timedelta

import requests

from app.clock import iso

from .conftest import NOW


def post(client, **body):
    payload = {"event_slug": "demo", "discord_username": "RowdyRonda", "picks": {"1": "rhea", "4": "Cody"}}
    payload.update(body)
    return client.post("/api/predictions", json=payload)


def test_insert_then_update(client, repo, notifications):
    repo.add_event()
    first = post(client)
    assert first.status_code == 201
    assert first.json["is_update"] is False
    assert first.json["prediction"]["picks"] == {"1": "Rhea Ripley", "4": "Cody Rhodes"}

    second = post(client, discord_username="  rowdyronda ", picks={"4": "Cena"})
    assert second.status_code == 200
    assert second.json["is_update"] is True
    assert len(repo.predictions) == 1
    assert repo.predictions[0]["discord_username"] == "rowdyronda"
    assert repo.predictions[0]["picks"] == {"4": "John Cena"}

    assert [c["json"]["is_update"] for c in notifications] == [False, True]
    assert notifications[0]["json"] == {
        "event_name": "Demo Show", "event_slug": "demo", "display_name": "RowdyRonda",
        "pick_count": 2, "is_update": False,
    }
    assert notifications[0]["headers"] == {"X-Webhook-Secret": "shh"}
    assert notifications[0]["timeout"] == 3


def test_deadline_at_bell_time_rejected_even_if_still_upcoming(client, repo, frozen_now):
    repo.add_event(event_date=NOW + timedelta(minutes=5))
    frozen_now.set(NOW + timedelta(minutes=5))  # exactly bell time
    res = post(client)
    assert res.status_code == 409
    assert res.json["error"]["code"] == "deadline_passed"
    assert repo.predictions == []


def test_deadline_after_bell_time(client, repo, frozen_now):
    repo.add_event(event_date=NOW - timedelta(hours=1))
    res = post(client)
    assert res.status_code == 409
    assert repo.predictions == []


def test_locked_status_rejected(client, repo):
    repo.add_event(status="locked")
    assert post(client).status_code == 409


def test_invalid_picks_list_each_failure(client, repo, notifications):
    repo.add_event()
    res = post(client, picks={"1": "Hulk Hogan", "3": "the us", "4": "Cody", "12": "x"})
    assert res.status_code == 400
    err = res.json["error"]
    assert err["code"] == "invalid_picks"
    assert {d["match_no"]: d["reason"] for d in err["details"]} == {
        "1": "no_match", "3": "ambiguous", "12": "unknown_match"
    }
    assert repo.predictions == [] and notifications == []


def test_no_picks(client, repo):
    repo.add_event()
    res = post(client, picks={"1": "", "2": "  "})
    assert res.status_code == 400
    assert res.json["error"]["code"] == "invalid_picks"


def test_body_validation(client, repo):
    repo.add_event()
    res = post(client, discord_username="x")
    assert res.status_code == 400
    assert res.json["error"]["code"] == "validation_error"
    assert res.json["error"]["details"][0]["field"] == "discord_username"

    res = client.post("/api/predictions", data="not json", content_type="text/plain")
    assert res.status_code == 400

    res = post(client, extra="nope")
    assert res.status_code == 400


def test_unknown_event(client):
    assert post(client, event_slug="nope").status_code == 404


def test_n8n_down_does_not_fail_submission(client, repo, monkeypatch):
    repo.add_event()

    def boom(*a, **k):
        raise requests.ConnectionError("n8n is down")

    monkeypatch.setattr("app.services.notify.requests.post", boom)
    assert post(client).status_code == 201
    assert len(repo.predictions) == 1


def test_no_webhook_configured_skips_notify(make_app, repo, notifications):
    from .conftest import make_config

    repo.add_event()
    client = make_app(make_config(n8n_prediction_webhook_url="")).test_client()
    assert post(client).status_code == 201
    assert notifications == []


def test_no_endpoint_leaks_picks(client, repo):
    event = repo.add_event()
    post(client)
    p = repo.predictions[0]
    p.update(scored=True, points_awarded=30, correct_picks=2)
    repo.events[event["id"]].update(status="scored", results=[{"match_no": 1, "winner": "Rhea Ripley", "outcome": "win"}])
    repo.leaders.append({"discord_username": "rowdyronda", "display_name": "RowdyRonda", "total_points": 30,
                         "correct_picks": 2, "events_played": 1, "updated_at": iso(NOW)})

    for url in ("/api/events", "/api/events/demo", "/api/leaderboard"):
        res = client.get(url)
        assert res.status_code == 200
        text = res.get_data(as_text=True)
        assert '"picks"' not in text, url
    standings = client.get("/api/events/demo").json["standings"]
    assert standings == [{"rank": 1, "display_name": "RowdyRonda", "points_awarded": 30, "correct_picks": 2}]


def test_rate_limit(make_app, repo):
    from app.extensions import limiter

    from .conftest import make_config

    repo.add_event()
    client = make_app(make_config(ratelimit_enabled=True)).test_client()
    limiter.reset()
    codes = [post(client).status_code for _ in range(11)]
    limiter.reset()
    assert codes[:10].count(429) == 0
    assert codes[10] == 429
