from datetime import timedelta

import pytest

from app.clock import iso
from app.services.picks import canonicalize_picks, normalize, picks_open, resolve_name

from .conftest import CARD, NOW


@pytest.mark.parametrize(
    "raw, expected",
    [("  Finn   BÁLOR ", "finn balor"), ("Rhea\tRipley", "rhea ripley"), ("ÉCLAIR", "eclair")],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        ("Cody Rhodes", "Cody Rhodes"),      # exact
        ("cody rhodes", "Cody Rhodes"),      # case
        ("  CODY   rhodes ", "Cody Rhodes"), # whitespace
        ("Cody", "Cody Rhodes"),             # unique prefix
        ("rhodes", "Cody Rhodes"),           # unique substring
        ("cena", "John Cena"),
    ],
)
def test_resolve_main_event(value, expected):
    assert resolve_name(value, CARD[3]["participants"]) == (expected, ())


def test_resolve_accents():
    assert resolve_name("finn balor", CARD[1]["participants"])[0] == "Finn Bálor"
    assert resolve_name("Bálor", CARD[1]["participants"])[0] == "Finn Bálor"


def test_exact_beats_prefix():
    # "The Usos" is a prefix of "The Usos Jr" but an exact match wins.
    assert resolve_name("the usos", CARD[2]["participants"]) == ("The Usos", ())


def test_ambiguous_prefix():
    name, candidates = resolve_name("the us", CARD[2]["participants"])
    assert name is None
    assert set(candidates) == {"The Usos", "The Usos Jr"}


def test_short_fuzzy_rejected():
    assert resolve_name("ri", CARD[0]["participants"]) == (None, ())


def test_no_match():
    assert resolve_name("Hulk Hogan", CARD[3]["participants"]) == (None, ())


def test_canonicalize_mixed():
    picks = {"1": "rhea", "4": "cena", "2": "  ", "3": "the us", "9": "Someone", "2 ": ""}
    canonical, errors = canonicalize_picks(CARD, picks)
    assert canonical == {"1": "Rhea Ripley", "4": "John Cena"}
    reasons = {e.match_no: e.reason for e in errors}
    assert reasons == {"3": "ambiguous", "9": "unknown_match"}
    ambiguous = next(e for e in errors if e.reason == "ambiguous").as_dict()
    assert "more than one" in ambiguous["message"]
    assert set(ambiguous["candidates"]) == {"The Usos", "The Usos Jr"}


def test_canonical_order_is_numeric():
    canonical, _ = canonicalize_picks(CARD, {"4": "Cody", "1": "Iyo Sky", "2": "Penta"})
    assert list(canonical) == ["1", "2", "4"]


def test_picks_open_boundaries():
    event = {"status": "upcoming", "event_date": iso(NOW)}
    assert picks_open(event, NOW - timedelta(seconds=1))
    assert not picks_open(event, NOW)                       # exactly at bell time: closed
    assert not picks_open(event, NOW + timedelta(minutes=1))
    assert not picks_open({**event, "status": "locked"}, NOW - timedelta(days=1))
