import asyncio
from datetime import datetime

import pytest
from caerulea import Central, GattError, Properties
from caerulea.backends import fake

from temptracker import thermometers
from temptracker.health_thermometer import decode, is_repeat
from temptracker.store import Store


@pytest.mark.parametrize("needs_pairing", [True, False])
def test_any_health_thermometer_is_used_and_paired_only_if_needed(monkeypatch, needs_pairing):
    data = bytes.fromhex("07 e1 03 00 ff ea 07 0c 1d 16 0b 38 02")  # Captured from an FT 95.
    device = fake.FakePeripheral("AA:BB:CC:DD:EE:FF", name="Another brand", service_uuids=["1809"])
    measurement = device.add_service("1809").add_characteristic("2a1c", Properties.INDICATE)
    set_notify = fake._FakeConnection.set_notify

    async def refuse_until_paired(self, characteristic, enabled):
        if needs_pairing and not device.paired:
            raise GattError("Descriptor write failed", 0x0F)
        await set_notify(self, characteristic, enabled)

    monkeypatch.setattr(fake._FakeConnection, "set_notify", refuse_until_paired)

    async def first_reading():
        async with Central(backend=fake.FakeBackend([device])) as central:
            readings = thermometers.readings(central, lambda state, text: None)
            reading = asyncio.ensure_future(anext(readings))
            while not reading.done():
                device.notify(measurement, data)
                await asyncio.sleep(0.01)
            await readings.aclose()
            return reading.result()

    reading = asyncio.run(asyncio.wait_for(first_reading(), 5))
    assert device.paired == needs_pairing
    assert str(reading) == "99.3 °F"
    assert reading.taken == datetime(2026, 12, 29, 22, 11, 56).astimezone()


def test_resent_reading_is_a_repeat_even_if_it_was_undone():
    # Captured from an FT 95: each connection resends everything stored.
    store = Store(":memory:")
    first = decode(bytes.fromhex("07 df 03 00 ff ea 07 0c 1d 16 0b 23 02"))
    second = decode(bytes.fromhex("07 e1 03 00 ff ea 07 0c 1d 16 0b 38 02"))
    assert [is_repeat(r, store) for r in (first, first, second)] == [False, True, False]
