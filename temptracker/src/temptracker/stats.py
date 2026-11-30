"""Summaries of a set of readings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .store import Reading

#: Summary periods offered in Settings, as (key, label, length).
PERIODS = [
    ("1d", "Last 24 hours", timedelta(days=1)),
    ("3d", "Last 3 days", timedelta(days=3)),
    ("7d", "Last 7 days", timedelta(days=7)),
    ("all", "All time", None),
]
DEFAULT_PERIOD = "3d"


def period_start(key: str, now: datetime | None = None) -> datetime | None:
    length = next((p[2] for p in PERIODS if p[0] == key), None)
    if length is None:
        return None
    return (now or datetime.now(timezone.utc)) - length


def period_label(key: str) -> str:
    return next((p[1] for p in PERIODS if p[0] == key), "All time")


@dataclass
class Summary:
    count: int
    latest: Reading | None
    highest: Reading | None
    average_c: float | None
    high_count: int


def summarize(readings: list[Reading], high_c: float) -> Summary:
    if not readings:
        return Summary(0, None, None, None, 0)
    return Summary(
        count=len(readings),
        latest=max(readings, key=lambda r: r.taken),
        highest=max(readings, key=lambda r: r.celsius),
        average_c=sum(r.celsius for r in readings) / len(readings),
        high_count=sum(1 for r in readings if is_high(r, high_c)),
    )


def is_high(reading: Reading, high_c: float) -> bool:
    # Compare at the Wand's 0.1° resolution, so 100.4 °F counts as 38.0 °C.
    return round(reading.celsius, 2) >= round(high_c, 2)
