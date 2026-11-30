import json
from datetime import datetime, timezone

from temptracker.importer import import_json
from temptracker.stats import is_high, summarize
from temptracker.store import Reading, Store
from temptracker.units import C, F, format_temp


def reading(value, unit=F, person_id=None):
    return Reading(None, person_id, datetime(2026, 11, 19, 18, 0, tzinfo=timezone.utc), value, unit)


def test_threshold_is_unit_independent():
    # 100.4 °F is exactly 38.0 °C; both count as high against a 38.0 °C threshold.
    assert is_high(reading(100.4, F), 38.0) and is_high(reading(38.0, C), 38.0)
    assert not is_high(reading(100.3, F), 38.0)
    assert format_temp(100.4, F, C) == "38.0 °C"


def test_deleting_a_person_deletes_their_readings():
    store = Store(":memory:")
    alex = store.add_person("Alex")
    store.save_reading(reading(99.5, person_id=alex.id))
    store.delete_person(alex.id)
    assert store.readings() == []


def test_summary():
    summary = summarize([reading(99.0), reading(101.0), reading(37.0, C)], high_c=38.0)
    assert (summary.count, summary.highest.value, summary.high_count) == (3, 101.0, 1)


def test_import_twice_adds_nothing_new():
    store = Store(":memory:")
    data = json.dumps({
        "format": "temptracker-import", "version": 1,
        "people": [{"id": "p1", "name": "Alex"}],
        "readings": [{"id": "r1", "person": "p1", "taken": "2026-11-19T18:26:08-08:00",
                      "value": 100.7, "unit": "F", "location": "forehead", "source": "wand"}],
    })
    first = import_json(store, data)
    second = import_json(store, data)
    assert (first.people_added, first.readings_added) == (1, 1)
    assert (second.people_added, second.readings_added, second.readings_skipped) == (0, 0, 1)
    assert store.readings()[0].person_id == store.people()[0].id


def test_import_merges_into_person_with_same_name():
    store = Store(":memory:")
    kattni = store.add_person("Kattni")
    data = json.dumps({
        "format": "temptracker-import", "version": 1,
        "people": [{"id": "Kattni", "name": "Kattni"}],
        "readings": [{"id": "r1", "person": "Kattni", "taken": "2021-10-07T20:50:48-04:00",
                      "value": 98.1, "unit": "F"}],
    })
    result = import_json(store, data)
    assert (result.people_added, result.people_matched) == (0, 1)
    assert [p.id for p in store.people()] == [kattni.id]
    assert store.readings()[0].person_id == kattni.id
