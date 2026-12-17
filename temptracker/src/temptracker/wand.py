"""Talking to a ThermoWorks WAND Blue. The protocol is in docs/wand-protocol.md."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from caerulea import BluetoothError, Central

NAME = "TW_WANDBLUE"
TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"

#: A measurement takes seconds; replays arrive within 0.1 s of subscribing.
EARLY_SECONDS = 1.5
#: How old the last saved reading can be for an early match to count as a replay.
REPLAY_WINDOW = timedelta(minutes=10)

#: Connection states, passed to the `status` callback of `readings()`.
SEARCHING, CONNECTING, CONNECTED, LOST = "searching", "connecting", "connected", "lost"

_READING = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\*([FC])\s*$")


@dataclass(frozen=True)
class Reading:
    """One line from the Wand. `value` is None when the line isn't a number
    (the out-of-range messages haven't been decoded yet)."""

    text: str
    value: float | None = None
    unit: str | None = None
    #: True if it arrived so soon after subscribing that it can't be a new
    #: measurement: the Wand replays its last reading when reconnected.
    early: bool = False

    def __str__(self) -> str:
        if self.value is None:
            return self.text
        # Show the number exactly as the Wand sent it, so "100.0" stays "100.0".
        return f"{self.text.split('*')[0].strip()} °{self.unit}"


def is_replay(reading: Reading, last_saved, now: datetime) -> bool:
    """Whether `reading` is the Wand replaying `last_saved` (a store Reading
    from the Wand, or None). An early reading that matches nothing saved is
    kept: it was taken while the app wasn't connected."""
    return (
        reading.early
        and last_saved is not None
        and (reading.value, reading.unit) == (last_saved.value, last_saved.unit)
        and now - last_saved.taken <= REPLAY_WINDOW
    )


def parse(line: str) -> Reading:
    """Parse one line, without its line ending, such as '100.7*F'."""
    if match := _READING.match(line):
        return Reading(line, float(match[1]), match[2])
    return Reading(line.strip())


class LineBuffer:
    """Reassembles lines in case one arrives split across notifications."""

    def __init__(self) -> None:
        self._pending = b""

    def feed(self, data: bytes) -> list[str]:
        self._pending += data
        *lines, self._pending = self._pending.split(b"\r\n")
        return [line.decode("ascii", "replace") for line in lines if line]


async def readings(central: Central, status: Callable[[str, str], None]) -> AsyncIterator[Reading]:
    """Yield readings forever, reconnecting each time the Wand wakes up.

    `status` is called with a state (`SEARCHING`, `CONNECTING`, `CONNECTED` or
    `LOST`) and a short description whenever the state changes.
    """
    while True:
        status(SEARCHING, "Looking for your thermometer. Press its button to wake it.")
        try:
            advertisement = await central.find(name=NAME, timeout=None)
            status(CONNECTING, "Connecting…")
            async with await central.connect(advertisement) as conn:
                status(CONNECTED, "Connected. Take a reading.")
                buffer = LineBuffer()
                loop = asyncio.get_running_loop()
                async with conn.subscribe(TX) as notifications:
                    subscribed = loop.time()
                    async for data in notifications:
                        early = loop.time() - subscribed < EARLY_SECONDS
                        for line in buffer.feed(data):
                            yield replace(parse(line), early=early)
        except (BluetoothError, TimeoutError) as exc:
            status(LOST, f"Lost the thermometer: {exc}")
            # Android allows 5 scan starts per 30 seconds; don't spin.
            await asyncio.sleep(7)
