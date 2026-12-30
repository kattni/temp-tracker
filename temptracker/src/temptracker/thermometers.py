"""Waiting for a thermometer to wake up, and receiving its readings."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable

from caerulea import Advertisement, BluetoothError, Central

from . import health_thermometer, kinsa, wand
from .wand import Reading

#: Connection states, passed to the `status` callback of `readings()`.
SEARCHING, CONNECTING, CONNECTED, LOST = "searching", "connecting", "connected", "lost"


def protocol(advertisement: Advertisement):
    """The module that can talk to this device, or None if it isn't a
    thermometer we know how to use."""
    if advertisement.name == wand.NAME:
        return wand
    if health_thermometer.SERVICE in advertisement.service_uuids:
        return health_thermometer
    if kinsa.SERVICE in advertisement.service_uuids:
        return kinsa
    return None


async def readings(central: Central, status: Callable[[str, str], None]) -> AsyncIterator[Reading]:
    """Yield readings forever, reconnecting each time a thermometer wakes up.

    `status` is called with a state (`SEARCHING`, `CONNECTING`, `CONNECTED` or
    `LOST`) and a short description whenever the state changes.
    """
    while True:
        status(SEARCHING, "Looking for your thermometer. Press its button to wake it.")
        try:
            advertisement = await central.find(match=protocol, timeout=None)
            status(CONNECTING, "Connecting…")
            async with await central.connect(advertisement) as conn:
                status(CONNECTED, "Connected. Take a reading.")
                async for reading in protocol(advertisement).receive(conn):
                    yield reading
        except (BluetoothError, TimeoutError) as exc:
            status(LOST, f"Lost the thermometer: {exc}")
            # Android allows 5 scan starts per 30 seconds; don't spin.
            await asyncio.sleep(7)
