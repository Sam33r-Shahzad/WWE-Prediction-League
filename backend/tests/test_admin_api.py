from datetime import timedelta

from app.clock import iso

from .conftest import ADMIN_KEY, CARD, NOW, make_config

H = {"X-Admin-Key": ADMIN_KEY}


def payload(**overrides):
    body = {
        "slug": "wrestlemania-43",
        "name": "WrestleMania 43",
        "event_date": iso(NOW + timedelta(days=30)),
        "results_source_url": "https://en.wikipedia.org/wiki/WrestleMania_43",
        "matches": CARD,
    }
    body.update(overrides)
    return body


def test_requires_key(client):
    assert client.post("/api/admin/events", json=payload()).status_code == 401
    assert client.post("/api/admin/events", json=payload(), headers={"X-Admin-Key": "wrong"}).status_code == 401


def test_unset_key_rejects_everything(make_app):
    client = make_app(make_config(admin_api_key="")).test_client()
    res = client.post("/api/admin/events", json=payload(), headers={"X-Admin-Key": ""})
    assert res.status_code == 401


def test_create(client, repo):
    res = client.post("/api/admin/events", json=payload(), headers=H)
    assert res.status_code == 201, res.json
    assert res.json["event"]["slug"] == "wrestlemania-43"
    assert res.json["event"]["status"] == "upcoming"
    assert res.json["warnings"] == []
    assert len(repo.events) == 1


def test_create_in_past_rejected(client):
    res = client.post("/api/admin/events", json=payload(event_date=iso(NOW - timedelta(hours=1))), headers=H)
    assert res.status_code == 400
    assert res.json["error"]["details"][0]["field"] == "event_date"


def test_validation_rules(client):
    cases = {
        "slug": payload(slug="Bad Slug!"),
        "naive date": payload(event_date="2027-01-01T20:00:00"),
        "url host": payload(results_source_url="https://example.com/results"),
        "url scheme": payload(results_source_url="http://en.wikipedia.org/wiki/X"),
        "dup match_no": payload(matches=[CARD[0], {**CARD[1], "match_no": 1}]),
        "two main events": payload(matches=[{**CARD[0], "is_main_event": True}, CARD[3]]),
        "one participant": payload(matches=[{**CARD[0], "participants": ["Solo"]}]),
        "dup participants": payload(matches=[{**CARD[0], "participants": ["Iyo Sky", "iyo  sky"]}]),
        "no matches": payload(matches=[]),
        "unknown field": payload(status="scored"),
    }
    for label, body in cases.items():
        res = client.post("/api/admin/events", json=body, headers=H)
        assert res.status_code == 400, label
        assert res.json["error"]["code"] == "validation_error", label


def test_more_than_8_slots_warns(client):
    matches = [{"match_no": i, "title": f"Match {i}", "participants": [f"A{i}", f"B{i}"]} for i in range(1, 11)]
    res = client.post("/api/admin/events", json=payload(matches=matches), headers=H)
    assert res.status_code == 201
    assert len(res.json["warnings"]) == 1 and "9, 10" in res.json["warnings"][0]


def test_edit_upcoming_everything(client, repo):
    event = repo.add_event(slug="wrestlemania-43")
    new_card = [CARD[0], CARD[3]]
    res = client.post("/api/admin/events", json=payload(name="WM 43 (updated)", matches=new_card), headers=H)
    assert res.status_code == 200
    stored = repo.events[event["id"]]
    assert stored["name"] == "WM 43 (updated)"
    assert [m["match_no"] for m in stored["matches"]] == [1, 4]


def test_edit_upcoming_warns_about_removed_matches_with_predictions(client, repo):
    event = repo.add_event(slug="wrestlemania-43")
    repo.upsert_prediction({"event_id": event["id"], "discord_username": "a", "picks": {"2": "Penta"}})
    res = client.post("/api/admin/events", json=payload(matches=[CARD[0], CARD[3]]), headers=H)
    assert res.status_code == 200
    assert "2, 3" in res.json["warnings"][0]


def test_edit_locked_only_source_url(client, repo):
    event = repo.add_event(slug="wrestlemania-43", status="locked", event_date=NOW - timedelta(hours=2))
    base = payload(event_date=event["event_date"], name=event["name"])

    res = client.post("/api/admin/events",
                      json={**base, "results_source_url": "https://www.cagematch.net/?id=1&nr=1"}, headers=H)
    assert res.status_code == 200, res.json
    assert repo.events[event["id"]]["results_source_url"] == "https://www.cagematch.net/?id=1&nr=1"

    res = client.post("/api/admin/events", json={**base, "matches": [CARD[0]]}, headers=H)
    assert res.status_code == 409
    assert res.json["error"]["code"] == "not_editable"
    assert res.json["error"]["details"] == [{"field": "matches", "message": "cannot change while the event is locked"}]

    res = client.post("/api/admin/events", json={**base, "name": "Renamed"}, headers=H)
    assert res.status_code == 409


def test_edit_scored_rejected(client, repo):
    event = repo.add_event(slug="wrestlemania-43", status="scored", event_date=NOW - timedelta(days=2))
    res = client.post("/api/admin/events", json=payload(event_date=event["event_date"]), headers=H)
    assert res.status_code == 409
