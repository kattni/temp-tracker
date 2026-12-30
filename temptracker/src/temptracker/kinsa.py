"""Talking to a Kinsa Smart Ear Thermometer. It sends each reading as it's taken,
and doesn't need to be paired.

Kinsa doesn't publish its protocol. The UUIDs are from
https://github.com/buttplugio/stpihkal/issues/46, and the rest is from watching
one thermometer on 2026-12-30. A reading looks like this:

    43 03 0e 92 00 00 08 00 00 00 00 00 00

43 means a finished reading, and 0e 92 is 37.30 °C in hundredths of a degree.
00 00 08 seems to be a clock in seconds, which keeps running while the thermometer
is off. The meaning of 03 is unknown.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from caerulea import Connection, normalize_uuid

from .wand import Reading

log = logging.getLogger("temptracker")

SERVICE = normalize_uuid("00000000-0068-746c-6165-4861736e694b")
MESSAGES = "00000002-0068-746c-6165-4861736e694b"

#: The first byte of a finished reading. It sends other messages too, such as
#: 0d 04 when it turns off.
FINISHED = 0x43


def decode(data: bytes) -> Reading:
    if len(data) < 4:
        return Reading(data.hex(" "), source="kinsa")
    value = int.from_bytes(data[2:4], "big") / 100
    return Reading(str(value), value, "C", source="kinsa")


async def receive(conn: Connection) -> AsyncIterator[Reading]:
    async with conn.subscribe(MESSAGES) as messages:
        async for data in messages:
            log.info("The thermometer sent %s", data.hex(" "))
            if data[:1] == bytes([FINISHED]):
                yield decode(data)
