"""Talking to any thermometer that uses Bluetooth's standard Health Thermometer
service. Tested with a Beurer FT 95, which only sends readings to a phone it's
paired with. Each time it connects, it sends every reading it has stored, oldest
first, then disconnects."""

from __future__ import annotations

import contextlib
import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timedelta

from caerulea import Connection, GattError, normalize_uuid

from .store import Store
from .wand import Reading

log = logging.getLogger("temptracker")

SERVICE = normalize_uuid("1809")
TEMPERATURE = "2a1c"
#: Statuses that mean a thermometer won't send readings until it's paired:
#: insufficient authentication or encryption, and Android's GATT_AUTH_FAIL.
NEEDS_PAIRING = {0x05, 0x0F, 0x89}

#: Some thermometers send stored readings. One older than this wasn't just taken.
RECENT = timedelta(minutes=10)
#: How many readings to remember. The FT 95's manual says it stores 60.
REMEMBERED = 500


def decode(data: bytes) -> Reading:
    """Decode a Temperature Measurement, as the Bluetooth SIG defines it: flags,
    a decimal mantissa and exponent, then the local time if flag 2 is set."""
    flags = data[0]
    mantissa = int.from_bytes(data[1:4], "little", signed=True)
    exponent = int.from_bytes(data[4:5], "little", signed=True)
    value = round(mantissa * 10.0**exponent, 2)
    taken = None
    if flags & 2:
        taken = datetime(int.from_bytes(data[5:7], "little"), *data[7:12]).astimezone()
    return Reading(str(value), value, "F" if flags & 1 else "C", taken=taken, source="health")


def is_repeat(reading: Reading, store: Store) -> bool:
    """Whether a thermometer has sent `reading` before, even if it wasn't saved or
    has been deleted since. Remembers it for next time."""
    key = f"{reading.taken:%Y-%m-%d %H:%M:%S} {reading}"
    seen = json.loads(store.get("seen_readings", "[]"))
    if key in seen:
        return True
    store.set("seen_readings", json.dumps([*seen, key][-REMEMBERED:]))
    return False


async def receive(conn: Connection) -> AsyncIterator[Reading]:
    try:
        async for reading in _measurements(conn):
            yield reading
    except GattError as exc:
        if exc.status not in NEEDS_PAIRING:
            raise
        with contextlib.suppress(NotImplementedError):  # Apple platforms pair by themselves.
            await conn.pair()
        async for reading in _measurements(conn):
            yield reading


async def _measurements(conn: Connection) -> AsyncIterator[Reading]:
    # The system may ask for the thermometer's code here, so allow time to type it.
    async with conn.subscribe(TEMPERATURE, timeout=60) as measurements:
        async for data in measurements:
            log.info("The thermometer sent %s", data.hex(" "))
            try:
                yield decode(data)
            except (IndexError, TypeError, ValueError):
                yield Reading(data.hex(" "), source="health")
