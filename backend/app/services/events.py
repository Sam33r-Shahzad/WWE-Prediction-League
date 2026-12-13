"""Admin event payload validation and the edit-by-status rules (spec §6.3)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from urllib.parse import urlparse

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..clock import iso, parse_ts
from ..errors import ApiError, pydantic_details
from .picks import normalize

ALLOWED_SOURCE_HOSTS = ("wikipedia.org", "cagematch.net")
FORM_SLOTS = 8  # n8n fallback form has "Match 1..8 Winner" fields


class MatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    match_no: int = Field(ge=1, le=99)
    title: str = Field(min_length=1, max_length=120)
    participants: list[str] = Field(min_length=2, max_length=8)
    is_main_event: bool = False

    @field_validator("participants")
    @classmethod
    def _participants(cls, value: list[str]) -> list[str]:
        cleaned = [" ".join(p.split()) for p in value]
        if any(not p for p in cleaned):
            raise ValueError("participant names cannot be empty")
        if any(len(p) > 80 for p in cleaned):
            raise ValueError("participant names must be at most 80 characters")
        if len({normalize(p) for p in cleaned}) != len(cleaned):
            raise ValueError("participants must be unique")
        return cleaned


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    slug: str = Field(pattern=r"^[a-z0-9-]{3,64}$")
    name: str = Field(min_length=1, max_length=120)
    event_date: AwareDatetime
    results_source_url: Optional[str] = None
    matches: list[MatchIn] = Field(min_length=1, max_length=15)

    @field_validator("results_source_url")
    @classmethod
    def _source_url(cls, value: Optional[str]) -> Optional[str]:
        if value in (None, ""):
            return None
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not any(host == h or host.endswith("." + h) for h in ALLOWED_SOURCE_HOSTS):
            raise ValueError("must be an https URL on wikipedia.org or cagematch.net")
        return value

    @field_validator("matches")
    @classmethod
    def _matches(cls, value: list[MatchIn]) -> list[MatchIn]:
        numbers = [m.match_no for m in value]
        if len(set(numbers)) != len(numbers):
            raise ValueError("match_no values must be unique")
        if sum(m.is_main_event for m in value) > 1:
            raise ValueError("at most one match can be the main event")
        return value


def parse_event_payload(data: object) -> EventIn:
    try:
        return EventIn.model_validate(data)
    except ValidationError as exc:
        raise ApiError(400, "validation_error", "Event is invalid.", pydantic_details(exc)) from exc


def _matches_json(event_in: EventIn) -> list[dict]:
    return [m.model_dump() for m in event_in.matches]


def _same_matches(a: list[dict], b: list[dict]) -> bool:
    def key(ms: list[dict]):
        return [
            (int(m["match_no"]), m["title"], [normalize(p) for p in m["participants"]], bool(m.get("is_main_event")))
            for m in ms
        ]

    return key(a) == key(b)


def plan_event_write(
    event_in: EventIn, existing: dict | None, now: datetime, prediction_count: int = 0
) -> tuple[dict, list[str]]:
    """Return (fields_to_write, warnings) or raise ApiError per the edit rules."""
    warnings: list[str] = []
    row = {
        "slug": event_in.slug,
        "name": event_in.name,
        "event_date": iso(event_in.event_date),
        "results_source_url": event_in.results_source_url,
        "matches": _matches_json(event_in),
    }

    over = [m.match_no for m in event_in.matches if m.match_no > FORM_SLOTS]
    if over:
        warnings.append(
            f"Match numbers above {FORM_SLOTS} ({', '.join(map(str, over))}) can't be picked on the n8n "
            "fallback form; the web pick sheet supports them."
        )

    if existing is None:
        if event_in.event_date <= now:
            raise ApiError(400, "validation_error", "Event is invalid.",
                           [{"field": "event_date", "message": "must be in the future for a new event"}])
        return row, warnings

    status = existing.get("status")
    if status == "scored":
        raise ApiError(409, "not_editable", "This event has been scored and can no longer be edited.")

    if status == "locked":
        changed = []
        if event_in.name != existing["name"]:
            changed.append("name")
        if event_in.event_date != parse_ts(existing["event_date"]):
            changed.append("event_date")
        if not _same_matches(row["matches"], existing.get("matches") or []):
            changed.append("matches")
        if changed:
            raise ApiError(
                409, "not_editable",
                "Picks are locked for this event; only results_source_url can be changed.",
                [{"field": f, "message": "cannot change while the event is locked"} for f in changed],
            )
        return {"results_source_url": row["results_source_url"]}, warnings

    # upcoming: everything is editable
    if prediction_count:
        old = {str(m["match_no"]) for m in existing.get("matches") or []}
        new = {str(m.match_no) for m in event_in.matches}
        removed = sorted(old - new, key=int)
        if removed:
            warnings.append(
                f"{prediction_count} prediction(s) exist; picks for removed match(es) "
                f"{', '.join(removed)} will be ignored when scoring."
            )
    return {k: v for k, v in row.items() if k != "slug"}, warnings
