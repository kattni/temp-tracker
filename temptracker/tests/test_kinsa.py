import asyncio

from caerulea import Central, Properties
from caerulea.backends import fake

from temptracker import kinsa, thermometers


def test_only_finished_readings_are_used():
    # Captured from a Smart Ear: turning off, and a reading.
    turning_off = bytes.fromhex("0d 04")
    finished = bytes.fromhex("43 03 0e 92 00 00 08 00 00 00 00 00 00")
    device = fake.FakePeripheral("AA:BB:CC:DD:EE:FF", service_uuids=[kinsa.SERVICE])
    messages = device.add_service(kinsa.SERVICE).add_characteristic(kinsa.MESSAGES, Properties.NOTIFY)

    async def first_reading():
        async with Central(backend=fake.FakeBackend([device])) as central:
            readings = thermometers.readings(central, lambda state, text: None)
            reading = asyncio.ensure_future(anext(readings))
            while not reading.done():
                device.notify(messages, turning_off)
                device.notify(messages, finished)
                await asyncio.sleep(0.01)
            await readings.aclose()
            return reading.result()

    assert str(asyncio.run(asyncio.wait_for(first_reading(), 5))) == "37.3 °C"
