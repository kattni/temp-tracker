"""Local storage: people, readings and settings in one SQLite file."""

from __future__ import annotations

import contextlib
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .units import to_celsius

LOCATIONS = {
    "forehead": "Forehead",
    "ear": "Ear",
    "armpit": "Armpit",
    "oral": "Oral",
    "rectal": "Rectal",
    "other": "Other",
}
SOURCES = ("wand", "health", "kinsa", "manual", "import")

PERSON_COLORS = ["#5B2A8C", "#8E1C6C", "#2A9D8F", "#D9822B", "#577590", "#7A9E3B"]
#: Person colors from the old indigo-and-amber palette, and what replaced them.
RETIRED_COLORS = {"#3D348B": "#5B2A8C", "#E07A1F": "#8E1C6C", "#B5476B": "#D9822B"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS person (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    color TEXT NOT NULL,
    created TEXT NOT NULL,
    source_id TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS reading (
    id INTEGER PRIMARY KEY,
    person_id INTEGER REFERENCES person(id) ON DELETE CASCADE,
    taken TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL CHECK (unit IN ('F', 'C')),
    location TEXT NOT NULL DEFAULT 'forehead',
    source TEXT NOT NULL DEFAULT 'manual',
    note TEXT NOT NULL DEFAULT '',
    source_id TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS reading_person_taken ON reading (person_id, taken);
CREATE TABLE IF NOT EXISTS setting (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _utc(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.astimezone()  # Naive means local time.
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


@dataclass
class Person:
    id: int
    name: str
    color: str
    created: datetime
    source_id: str | None = None


@dataclass
class Reading:
    id: int | None
    person_id: int | None
    taken: datetime
    value: float
    unit: str
    location: str = "forehead"
    source: str = "manual"
    note: str = ""
    source_id: str | None = field(default=None, repr=False)

    @property
    def celsius(self) -> float:
        return to_celsius(self.value, self.unit)

    @property
    def local_time(self) -> datetime:
        return self.taken.astimezone()


class Store:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self._batching = False
        self.db.executescript(SCHEMA)
        with self.db:
            for retired, replacement in RETIRED_COLORS.items():
                self.db.execute("UPDATE person SET color = ? WHERE color = ?", (replacement, retired))

    def close(self) -> None:
        self.db.close()

    # Settings.

    def get(self, key: str, default: str | None = None) -> str | None:
        row = self.db.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
        return default if row is None else row["value"]

    def set(self, key: str, value: str) -> None:
        with self._transaction():
            self.db.execute(
                "INSERT INTO setting (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # People.

    @staticmethod
    def _person(row) -> Person:
        return Person(row["id"], row["name"], row["color"], _parse(row["created"]), row["source_id"])

    def people(self) -> list[Person]:
        rows = self.db.execute("SELECT * FROM person ORDER BY name COLLATE NOCASE")
        return [self._person(r) for r in rows]

    def person(self, person_id: int) -> Person | None:
        row = self.db.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
        return None if row is None else self._person(row)

    def add_person(self, name: str, color: str | None = None, source_id: str | None = None) -> Person:
        if color is None:
            count = self.db.execute("SELECT COUNT(*) FROM person").fetchone()[0]
            color = PERSON_COLORS[count % len(PERSON_COLORS)]
        with self._transaction():
            cursor = self.db.execute(
                "INSERT INTO person (name, color, created, source_id) VALUES (?, ?, ?, ?)",
                (name.strip(), color, _utc(datetime.now(timezone.utc)), source_id),
            )
        return self.person(cursor.lastrowid)

    def update_person(self, person: Person) -> None:
        with self._transaction():
            self.db.execute(
                "UPDATE person SET name = ?, color = ? WHERE id = ?",
                (person.name.strip(), person.color, person.id),
            )

    def delete_person(self, person_id: int) -> None:
        """Delete a person and, with them, all their readings."""
        with self._transaction():
            self.db.execute("DELETE FROM person WHERE id = ?", (person_id,))

    # Readings.

    @staticmethod
    def _reading(row) -> Reading:
        return Reading(
            row["id"], row["person_id"], _parse(row["taken"]), row["value"], row["unit"],
            row["location"], row["source"], row["note"], row["source_id"],
        )

    def readings(self, person_id: int | None | type(...) = ..., since: datetime | None = None,
                 limit: int | None = None) -> list[Reading]:
        """Newest first. `person_id=None` means unassigned readings; leave it
        out for everyone's."""
        sql, args = "SELECT * FROM reading WHERE 1", []
        if person_id is None:
            sql += " AND person_id IS NULL"
        elif person_id is not ...:
            sql += " AND person_id = ?"
            args.append(person_id)
        if since is not None:
            sql += " AND taken >= ?"
            args.append(_utc(since))
        sql += " ORDER BY taken DESC, id DESC"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        return [self._reading(r) for r in self.db.execute(sql, args)]

    def latest_wand_reading(self) -> Reading | None:
        row = self.db.execute(
            "SELECT * FROM reading WHERE source = 'wand' ORDER BY taken DESC, id DESC LIMIT 1"
        ).fetchone()
        return None if row is None else self._reading(row)

    def reading(self, reading_id: int) -> Reading | None:
        row = self.db.execute("SELECT * FROM reading WHERE id = ?", (reading_id,)).fetchone()
        return None if row is None else self._reading(row)

    def save_reading(self, reading: Reading) -> Reading:
        """Insert a new reading (id None) or update an existing one."""
        values = (
            reading.person_id, _utc(reading.taken), reading.value, reading.unit,
            reading.location, reading.source, reading.note.strip(), reading.source_id,
        )
        with self._transaction():
            if reading.id is None:
                cursor = self.db.execute(
                    "INSERT INTO reading (person_id, taken, value, unit, location, source, note, source_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    values,
                )
                reading.id = cursor.lastrowid
            else:
                self.db.execute(
                    "UPDATE reading SET person_id = ?, taken = ?, value = ?, unit = ?, location = ?, "
                    "source = ?, note = ?, source_id = ? WHERE id = ?",
                    (*values, reading.id),
                )
        return reading

    def delete_reading(self, reading_id: int) -> None:
        with self._transaction():
            self.db.execute("DELETE FROM reading WHERE id = ?", (reading_id,))

    def clear_readings(self, person_id: int | None) -> int:
        """Delete a person's readings; None means the unassigned ones."""
        with self._transaction():
            return self.db.execute("DELETE FROM reading WHERE person_id IS ?", (person_id,)).rowcount

    def count_readings(self, person_id: int | None) -> int:
        """None counts the unassigned readings."""
        return self.db.execute("SELECT COUNT(*) FROM reading WHERE person_id IS ?", (person_id,)).fetchone()[0]

    # Import support.

    def person_by_source(self, source_id: str) -> Person | None:
        row = self.db.execute("SELECT * FROM person WHERE source_id = ?", (source_id,)).fetchone()
        return None if row is None else self._person(row)

    def person_by_name(self, name: str) -> Person | None:
        """An existing person with this name who wasn't imported from elsewhere."""
        row = self.db.execute(
            "SELECT * FROM person WHERE name = ? COLLATE NOCASE AND source_id IS NULL ORDER BY id",
            (name.strip(),),
        ).fetchone()
        return None if row is None else self._person(row)

    def set_person_source(self, person_id: int, source_id: str) -> None:
        with self._transaction():
            self.db.execute("UPDATE person SET source_id = ? WHERE id = ?", (source_id, person_id))

    @contextlib.contextmanager
    def batch(self):
        """Group many writes into one transaction, as an import does."""
        self._batching = True
        try:
            with self.db:
                yield
        finally:
            self._batching = False

    def _transaction(self):
        return contextlib.nullcontext() if self._batching else self.db

    def has_reading_source(self, source_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM reading WHERE source_id = ?", (source_id,)).fetchone() is not None
