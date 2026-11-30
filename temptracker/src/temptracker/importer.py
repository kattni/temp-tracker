"""Importing people and readings from a JSON file.

The file is produced by `tools/export_thermoworks.py` (from the official app's
data) or by hand. Its format:

    {
      "format": "temptracker-import", "version": 1,
      "people": [{"id": "abc", "name": "Alex"}],
      "readings": [{"id": "r1", "person": "abc", "taken": "2026-11-19T18:26:08-08:00",
                    "value": 100.7, "unit": "F", "location": "forehead",
                    "source": "wand", "note": ""}]
    }

`id`s are the original app's identifiers. They are remembered, so importing
the same file twice adds nothing new.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from .store import LOCATIONS, SOURCES, Reading, Store
from .units import UNITS


class ImportError_(ValueError):
    """The file isn't something we can import."""


@dataclass
class ImportResult:
    people_added: int = 0
    people_matched: int = 0
    readings_added: int = 0
    readings_skipped: int = 0

    def describe(self) -> str:
        text = (
            f"Added {self.people_added} {'person' if self.people_added == 1 else 'people'} "
            f"and {self.readings_added} reading{'' if self.readings_added == 1 else 's'}."
        )
        if self.people_matched:
            text += f" Matched {self.people_matched} by name to people already here."
        if self.readings_skipped:
            text += f" Skipped {self.readings_skipped} already imported or unreadable."
        return text


def import_json(store: Store, text: str) -> ImportResult:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ImportError_(f"This isn't a JSON file: {exc}") from None
    # "templog-import" is the format name from before the app was renamed.
    if not isinstance(data, dict) or data.get("format") not in ("temptracker-import", "templog-import"):
        raise ImportError_("This file wasn't made for Temp Tracker.")
    if data.get("version") != 1:
        raise ImportError_(f"Unsupported file version {data.get('version')!r}.")

    result = ImportResult()
    with store.batch():
        _import(store, data, result)
    return result


def _import(store: Store, data: dict, result: ImportResult) -> None:
    people: dict[str, int] = {}
    for entry in data.get("people", []):
        source_id = f"import:person:{entry['id']}"
        name = entry.get("name") or "Unnamed"
        person = store.person_by_source(source_id)
        if person is None and (person := store.person_by_name(name)) is not None:
            # Someone already added them here; merge rather than duplicate.
            store.set_person_source(person.id, source_id)
            result.people_matched += 1
        if person is None:
            person = store.add_person(name, source_id=source_id)
            result.people_added += 1
        people[entry["id"]] = person.id

    for entry in data.get("readings", []):
        source_id = f"import:reading:{entry.get('id')}"
        try:
            if store.has_reading_source(source_id):
                raise ValueError("already imported")
            unit = entry["unit"]
            if unit not in UNITS:
                raise ValueError(f"unit {unit!r}")
            reading = Reading(
                id=None,
                person_id=people.get(entry.get("person")),
                taken=datetime.fromisoformat(entry["taken"]),
                value=float(entry["value"]),
                unit=unit,
                location=entry.get("location") if entry.get("location") in LOCATIONS else "other",
                source=entry.get("source") if entry.get("source") in SOURCES else "import",
                note=entry.get("note") or "",
                source_id=source_id,
            )
        except (KeyError, TypeError, ValueError):
            result.readings_skipped += 1
            continue
        store.save_reading(reading)
        result.readings_added += 1
