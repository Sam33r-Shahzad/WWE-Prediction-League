"""Optional AI match previews and recaps through OpenRouter.

Fixed prompt templates filled only with event data from the database; no user
input ever reaches a prompt. Responses are cached in-process with a TTL.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from typing import Any

import requests

from ..errors import ApiError

log = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT_SECONDS = 90
# Reasoning models spend part of this budget thinking before they answer, so it
# must be far larger than the visible text needs or the reply is cut off.
PREVIEW_MAX_TOKENS = 4000
RECAP_MAX_TOKENS = 3000
MAX_PREVIEW_CHARS = 600
MAX_RECAP_CHARS = 2000

PREVIEW_SYSTEM = (
    "You write short, neutral previews of professional wrestling matches for a fantasy prediction league. "
    "Describe each match's stakes and storyline context in 1-3 sentences. Never predict or hint at a winner. "
    "If you don't know a storyline, describe the match type and participants generically. "
    'Reply with JSON only: {"previews": [{"match_no": <int>, "text": "<preview>"}]}, one entry per match.'
)

RECAP_SYSTEM = (
    "You write an energetic but factual recap of a professional wrestling event for a fantasy league. "
    "Use ONLY the results provided; do not invent finishes, moves or match times. "
    "Two short paragraphs, plain text, no markdown headings."
)


class AIService:
    def __init__(self, api_key: str, model: str, app_base_url: str, ttl_seconds: int, session: Any = None):
        self.api_key = api_key
        self.model = model
        self.app_base_url = app_base_url
        self.ttl = ttl_seconds
        self._http = session or requests
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def preview(self, event: dict) -> tuple[list[dict], bool]:
        matches = event.get("matches") or []
        key = self._key("preview", event["slug"], matches)

        def build() -> list[dict]:
            card = [
                {"match_no": m["match_no"], "title": m["title"], "participants": m["participants"],
                 "is_main_event": bool(m.get("is_main_event"))}
                for m in matches
            ]
            user = f"Event: {event['name']}\nMatch card (JSON):\n{json.dumps(card, ensure_ascii=False)}"
            raw = self._complete(PREVIEW_SYSTEM, user, max_tokens=PREVIEW_MAX_TOKENS, json_mode=True)
            return self._parse_previews(raw, {int(m["match_no"]) for m in matches})

        return self._cached(key, build)

    def recap(self, event: dict) -> tuple[str, bool]:
        results = event.get("results") or []
        key = self._key("recap", event["slug"], results)

        def build() -> str:
            by_no = {int(m["match_no"]): m for m in event.get("matches") or []}
            lines = []
            for r in results:
                m = by_no.get(int(r["match_no"]), {})
                title = m.get("title", f"Match {r['match_no']}")
                people = " vs. ".join(m.get("participants", []))
                if r.get("outcome") == "win":
                    lines.append(f"- {title} ({people}): {r.get('winner')} won")
                else:
                    lines.append(f"- {title} ({people}): {str(r.get('outcome', 'unknown')).replace('_', ' ')}")
            user = f"Event: {event['name']}\nResults:\n" + "\n".join(lines)
            text = self._complete(RECAP_SYSTEM, user, max_tokens=RECAP_MAX_TOKENS, json_mode=False).strip()
            if not text:
                raise ApiError(503, "ai_unavailable", "The AI service returned an empty recap.")
            return text[:MAX_RECAP_CHARS]

        return self._cached(key, build)

    @staticmethod
    def _key(kind: str, slug: str, content: Any) -> str:
        digest = hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()[:16]
        return f"{kind}:{slug}:{digest}"

    def _cached(self, key: str, build):
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return hit[1], True
        value = build()
        with self._lock:
            self._cache[key] = (now + self.ttl, value)
        return value, False

    def _complete(self, system: str, user: str, max_tokens: int, json_mode: bool) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.4,
            "max_tokens": max_tokens,
        }
        if self.model == "openrouter/free" or self.model.endswith(":free"):
            body["reasoning"] = {"effort": "low"}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            resp = self._http.post(
                OPENROUTER_URL,
                json=body,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "HTTP-Referer": self.app_base_url,
                    "X-Title": "WWE Fantasy League",
                },
                timeout=TIMEOUT_SECONDS,
            )
        except requests.RequestException as exc:
            log.warning("OpenRouter request failed: %s", exc)
            raise ApiError(503, "ai_unavailable", "The AI service is unreachable right now.") from exc
        if resp.status_code != 200:
            log.warning("OpenRouter returned %s: %s", resp.status_code, resp.text[:300])
            raise ApiError(503, "ai_unavailable", "The AI service is unavailable right now.")
        try:
            return resp.json()["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ApiError(503, "ai_unavailable", "The AI service returned an unexpected response.") from exc

    @staticmethod
    def _parse_previews(raw: str, valid_numbers: set[int]) -> list[dict]:
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
        start, end = text.find("{"), text.rfind("}")
        try:
            data = json.loads(text[start : end + 1] if start != -1 else text)
            items = data["previews"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ApiError(503, "ai_unavailable", "The AI service returned an unreadable preview.") from exc
        previews = []
        seen: set[int] = set()
        for item in items if isinstance(items, list) else []:
            try:
                no = int(item["match_no"])
                body = str(item["text"]).strip()
            except (KeyError, TypeError, ValueError):
                continue
            if no in valid_numbers and no not in seen and body:
                seen.add(no)
                previews.append({"match_no": no, "text": body[:MAX_PREVIEW_CHARS]})
        if not previews:
            raise ApiError(503, "ai_unavailable", "The AI service returned no usable previews.")
        return sorted(previews, key=lambda p: p["match_no"])
