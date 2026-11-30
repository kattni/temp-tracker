from datetime import datetime, timezone

from temptracker.dates import when


def test_older_readings_show_their_year():
    reading_time = datetime(2025, 1, 21, 17, 2, tzinfo=timezone.utc)
    assert "2025" in when(reading_time, now=datetime(2026, 11, 19, tzinfo=timezone.utc))
