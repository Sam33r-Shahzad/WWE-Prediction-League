"""Deadline enforcement and pick canonicalization. Pure functions, no I/O.

Matching order for a typed name against a match's participants:
  1. exact (after normalization: case, accents, whitespace)
  2. unique prefix          ("cody"  -> "Cody Rhodes")
  3. unique substring       ("rhodes" -> "Cody Rhodes")
Fuzzy steps need at least MIN_FUZZY_LEN characters. Several candidates at a
step means "ambiguous"; none at any step means "no_match".
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from ..clock import parse_ts

MIN_FUZZY_LEN = 3


def normalize(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip().casefold()


def picks_open(event: dict, now: datetime) -> bool:
    """Picks are accepted only while the event is upcoming AND before bell time.
    The time check is what matters: workflow 3 may not have locked it yet."""
    return event.get("status") == "upcoming" and now < parse_ts(event["event_date"])


@dataclass(frozen=True)
class PickError:
    match_no: str
    value: str
    reason: str  # unknown_match | no_match | ambiguous
    candidates: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        messages = {
            "unknown_match": f"There is no match {self.match_no} on this card.",
            "no_match": f"\"{self.value}\" is not in match {self.match_no}.",
            "ambiguous": f"\"{self.value}\" matches more than one wrestler in match {self.match_no}: "
            + ", ".join(self.candidates)
            + ".",
        }
        out = {"match_no": self.match_no, "value": self.value, "reason": self.reason, "message": messages[self.reason]}
        if self.candidates:
            out["candidates"] = list(self.candidates)
        return out


def resolve_name(value: str, participants: list[str]) -> tuple[str | None, tuple[str, ...]]:
    """Return (canonical_name, ambiguous_candidates)."""
    target = normalize(value)
    if not target:
        return None, ()
    normalized = [(p, normalize(p)) for p in participants]

    exact = [p for p, n in normalized if n == target]
    if len(exact) == 1:
        return exact[0], ()
    if len(target) < MIN_FUZZY_LEN:
        return None, ()

    for test in (lambda n: n.startswith(target), lambda n: target in n):
        hits = [p for p, n in normalized if test(n)]
        if len(hits) == 1:
            return hits[0], ()
        if len(hits) > 1:
            return None, tuple(hits)
    return None, ()


def canonicalize_picks(matches: list[dict], picks: dict[str, str]) -> tuple[dict[str, str], list[PickError]]:
    """Map raw picks onto the card. Blank values are treated as "no pick"."""
    by_no = {str(m["match_no"]): m for m in matches}
    canonical: dict[str, str] = {}
    errors: list[PickError] = []

    for raw_key, raw_value in picks.items():
        key = str(raw_key).strip()
        value = (raw_value or "").strip()
        if not value:
            continue
        match = by_no.get(key)
        if match is None:
            errors.append(PickError(key, value, "unknown_match"))
            continue
        name, candidates = resolve_name(value, match.get("participants", []))
        if name is not None:
            canonical[key] = name
        elif candidates:
            errors.append(PickError(key, value, "ambiguous", candidates))
        else:
            errors.append(PickError(key, value, "no_match"))

    ordered = dict(sorted(canonical.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 10**9))
    return ordered, errors
