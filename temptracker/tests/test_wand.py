from dataclasses import replace
from datetime import datetime, timedelta, timezone

from temptracker.store import Reading as Saved
from temptracker.units import plausible
from temptracker.wand import LineBuffer, is_replay, parse


def test_replayed_reading_is_recognised():
    # Captured on the phone: 99.4 saved, then the same line 87 ms after a reconnect.
    now = datetime(2026, 11, 19, 19, 19, 23, tzinfo=timezone.utc)
    saved = Saved(1, None, now - timedelta(seconds=39), 99.4, "F", source="wand")
    assert is_replay(replace(parse("99.4*F"), early=True), saved, now)
    # Early but different: taken while the app wasn't connected, so keep it.
    assert not is_replay(replace(parse("99.7*F"), early=True), saved, now)
    # Same value, but measured normally: a genuine repeat reading.
    assert not is_replay(parse("99.4*F"), saved, now)


def test_wand_zero_is_not_a_body_temperature():
    # Captured on the phone: "00.0*F" 3.9 s after subscribing, then a real 99.7.
    zero, real = parse("00.0*F"), parse("99.7*F")
    assert not plausible(zero.value, zero.unit)
    assert plausible(real.value, real.unit)


def test_parse_captured_readings():
    assert (parse("100.7*F").value, parse("100.7*F").unit) == (100.7, "F")
    assert str(parse("100.0*F")) == "100.0 °F"


def test_unrecognised_line_is_kept_as_text():
    reading = parse("HI")
    assert reading.value is None and str(reading) == "HI"


def test_line_split_across_notifications():
    buffer = LineBuffer()
    assert buffer.feed(b"100.") == []
    assert buffer.feed(b"7*F\r\n99.5*F\r\n") == ["100.7*F", "99.5*F"]
