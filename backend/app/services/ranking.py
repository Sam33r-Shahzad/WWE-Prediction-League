"""Standard competition ranking ("1224"): equal sort keys share a rank."""
from __future__ import annotations

from typing import Callable, Hashable


def competition_rank(rows: list[dict], key: Callable[[dict], Hashable]) -> list[dict]:
    """rows must already be sorted best-first by `key`. Returns copies with "rank"."""
    ranked: list[dict] = []
    prev = object()
    rank = 0
    for i, row in enumerate(rows, start=1):
        k = key(row)
        if k != prev:
            rank, prev = i, k
        ranked.append({"rank": rank, **row})
    return ranked
