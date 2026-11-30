"""How dates and times are shown."""

from __future__ import annotations

from datetime import datetime, timedelta


def _clock(local: datetime) -> str:
    return local.strftime("%I:%M %p").lstrip("0")


def when(moment: datetime, now: datetime | None = None) -> str:
    """'Today 7:02 PM', 'Yesterday 7:02 PM' or 'Nov 17, 2025, 7:02 PM'."""
    local = moment.astimezone()
    today = (now or datetime.now()).astimezone().date()
    if local.date() == today:
        return f"Today {_clock(local)}"
    if local.date() == today - timedelta(days=1):
        return f"Yesterday {_clock(local)}"
    return f"{day(local)}, {_clock(local)}"


def day(moment: datetime) -> str:
    """'Nov 17, 2025'."""
    local = moment.astimezone()
    return f"{local:%b} {local.day}, {local.year}"
