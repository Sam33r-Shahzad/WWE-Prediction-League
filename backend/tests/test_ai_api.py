import json

import requests

from app.services.openrouter import OPENROUTER_URL, AIService

from .conftest import make_config


class FakeResp:
    def __init__(self, status, content):
        self.status_code = status
        self._content = content
        self.text = str(content)

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


class FakeHTTP:
    def __init__(self, content, status=200, exc=None):
        self.content, self.status, self.exc = content, status, exc
        self.calls = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        if self.exc:
            raise self.exc
        return FakeResp(self.status, self.content)


def ai_with(http):
    return AIService("sk-or-test", "anthropic/claude-sonnet-4.5", "http://localhost:5173", 3600, session=http)


PREVIEW_JSON = json.dumps({"previews": [
    {"match_no": 4, "text": "Cody defends against Cena."},
    {"match_no": 1, "text": "Triple threat for the title."},
    {"match_no": 99, "text": "not on the card"},
]})


def test_ai_disabled_without_key(client, repo):
    repo.add_event()
    for url in ("/api/events/demo/preview", "/api/events/demo/recap"):
        res = client.get(url)
        assert res.status_code == 503
        assert res.json["error"]["code"] == "ai_disabled"


def test_preview_and_cache(make_app, repo):
    repo.add_event()
    http = FakeHTTP("```json\n" + PREVIEW_JSON + "\n```")
    client = make_app(make_config(openrouter_api_key="sk-or-test"), ai=ai_with(http)).test_client()

    assert client.get("/api/health").json["ai_enabled"] is True
    first = client.get("/api/events/demo/preview")
    assert first.status_code == 200, first.json
    assert first.json["cached"] is False
    assert first.json["model"] == "anthropic/claude-sonnet-4.5"
    assert [p["match_no"] for p in first.json["previews"]] == [1, 4]

    second = client.get("/api/events/demo/preview")
    assert second.json["cached"] is True
    assert len(http.calls) == 1

    call = http.calls[0]
    assert call["url"] == OPENROUTER_URL
    assert call["json"]["model"] == "anthropic/claude-sonnet-4.5"
    assert call["headers"]["Authorization"] == "Bearer sk-or-test"
    assert call["headers"]["HTTP-Referer"] == "http://localhost:5173"
    assert call["timeout"] == 90
    assert call["json"]["max_tokens"] == 4000
    assert "reasoning" not in call["json"]


def test_free_models_use_low_reasoning(make_app, repo):
    repo.add_event()
    http = FakeHTTP(PREVIEW_JSON)
    ai = AIService("sk-or-test", "openrouter/free", "http://localhost:5173", 3600, session=http)
    assert make_app(ai=ai).test_client().get("/api/events/demo/preview").status_code == 200
    assert http.calls[0]["json"]["reasoning"] == {"effort": "low"}


def test_preview_cache_invalidated_when_card_changes(make_app, repo):
    event = repo.add_event()
    http = FakeHTTP(PREVIEW_JSON)
    client = make_app(ai=ai_with(http)).test_client()
    client.get("/api/events/demo/preview")
    repo.events[event["id"]]["matches"][0]["participants"].append("Asuka")
    assert client.get("/api/events/demo/preview").json["cached"] is False
    assert len(http.calls) == 2


def test_recap_only_when_scored(make_app, repo):
    repo.add_event()
    repo.add_event(slug="done", status="scored", results=[
        {"match_no": 4, "winner": "John Cena", "outcome": "win"},
        {"match_no": 1, "winner": None, "outcome": "no_contest"},
    ])
    http = FakeHTTP("What a night.")
    client = make_app(ai=ai_with(http)).test_client()
    assert client.get("/api/events/demo/recap").status_code == 409
    res = client.get("/api/events/done/recap")
    assert res.status_code == 200
    assert res.json == {"recap": "What a night.", "model": "anthropic/claude-sonnet-4.5", "cached": False}
    prompt = http.calls[0]["json"]["messages"][1]["content"]
    assert "John Cena won" in prompt and "no contest" in prompt


def test_openrouter_failures_are_503(make_app, repo):
    repo.add_event()
    for http in (FakeHTTP("", status=402), FakeHTTP("not json at all"),
                 FakeHTTP("", exc=requests.Timeout("slow"))):
        client = make_app(ai=ai_with(http)).test_client()
        res = client.get("/api/events/demo/preview")
        assert res.status_code == 503
        assert res.json["error"]["code"] == "ai_unavailable"
