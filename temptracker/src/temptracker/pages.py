"""The app's pages. Each tab holds a `Stack` of pages with a back button."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal

import toga
from toga.constants import BOLD, CENTER, COLUMN
from toga.style import Pack

from . import chart, stats, theme
from .dates import when
from .health_thermometer import RECENT, is_repeat
from .importer import ImportError_, import_json
from .store import LOCATIONS, Person, Reading
from .units import C, DEFAULT_HIGH_C, F, format_temp, from_celsius, label, plausible, to_celsius
from .wand import Reading as Received, is_replay

log = logging.getLogger("temptracker")


class Page:
    content: toga.Widget
    stack: Stack | None = None

    def __init__(self, app):
        self.app = app

    def refresh(self) -> None:
        pass


class Stack:
    """A tab's pages; only the top one is shown."""

    def __init__(self, root: Page):
        self.box = toga.Box(style=Pack(direction=COLUMN, flex=1))
        self.pages: list[Page] = []
        self.push(root)

    def push(self, page: Page) -> None:
        page.stack = self
        self.pages.append(page)
        self._show()

    def pop(self) -> None:
        if len(self.pages) > 1:
            self.pages.pop()
            self._show()

    def reset(self, root: Page) -> None:
        """Replace every page with `root`."""
        self.pages = []
        self.push(root)

    def refresh(self) -> None:
        self.pages[-1].refresh()

    def _show(self) -> None:
        self.box.clear()
        self.box.add(self.pages[-1].content)
        self.pages[-1].refresh()


def back_button(page: Page, text: str = "‹ Back") -> toga.Box:
    # In a row, the button keeps its own width instead of spanning the page.
    return theme.row(theme.button(text, lambda w: page.stack.pop()))


async def confirm_clear(app, person_id: int | None, who: str) -> bool:
    """Ask, then delete every reading for `person_id` (None: unassigned)."""
    count = app.store.count_readings(person_id)
    if not count:
        return False
    if await app.main_window.dialog(toga.ConfirmDialog(
        "Clear readings?", f"This deletes all {count:,} readings for {who}. It can't be undone.",
    )):
        app.store.clear_readings(person_id)
        app.changed()
        return True
    return False


class PersonChoice:
    """A Selection of people, plus 'Nobody yet' for unassigned readings."""

    NOBODY = "Nobody yet"

    def __init__(self, app, on_change=None):
        self.app = app
        self._on_change = on_change
        self._updating = False
        self.widget = toga.Selection(accessor="label", on_change=self._changed)

    def refresh(self, selected_id: int | None) -> None:
        self._updating = True
        try:
            items = [{"label": self.NOBODY, "id": None}]
            items += [{"label": p.name, "id": p.id} for p in self.app.store.people()]
            self.widget.items = items
            self.select(selected_id)
        finally:
            self._updating = False

    def select(self, person_id: int | None) -> None:
        for item in self.widget.items:
            if item.id == person_id:
                self.widget.value = item
                return

    @property
    def person_id(self) -> int | None:
        return self.widget.value.id if self.widget.value is not None else None

    def _changed(self, widget) -> None:
        if not self._updating and self._on_change:
            self._on_change(self.person_id)


def location_choice(selected: str = "forehead") -> toga.Selection:
    selection = toga.Selection(
        items=[{"label": name, "key": key} for key, name in LOCATIONS.items()], accessor="label",
    )
    for item in selection.items:
        if item.key == selected:
            selection.value = item
    return selection


# The Now tab.


def status_color(state: str) -> str:
    """The color of the dot beside the thermometer's connection status."""
    return {
        "connecting": theme.ACCENT,
        "connected": theme.NORMAL,
        "lost": theme.HIGH,
        "error": theme.HIGH,
    }.get(state, theme.MUTED)


class NowPage(Page):
    def __init__(self, app):
        super().__init__(app)
        #: The reading a thermometer saved during this run, which Undo removes.
        self.last: Reading | None = None
        #: The reading on the card: `last`, or else the latest one saved.
        self.shown: Reading | None = None
        self.status_dot = toga.Label("●", style=Pack(color=theme.MUTED))
        self.status = toga.Label("Starting Bluetooth…", style=Pack(color=theme.MUTED, flex=1))
        self.kicker = toga.Label("", style=Pack(font_size=11, font_weight=BOLD, color=theme.MUTED, text_align=CENTER))
        self.big = toga.Label("—", style=Pack(font_size=56, font_weight=BOLD, color=theme.MUTED, text_align=CENTER))
        self.caption = toga.Label("Take a reading with your thermometer.", style=Pack(color=theme.MUTED, text_align=CENTER))
        self.person = PersonChoice(app, on_change=self.person_changed)
        self.location = location_choice(app.store.get("wand_location", "forehead"))
        self.location.on_change = lambda w: app.store.set("wand_location", w.value.key)
        self.undo = theme.button("Undo", self.undo_last)
        self.add_note = theme.button("Add note", self.note_last)
        self.recent = toga.Table(
            columns=["When", "Who", "Temperature"],
            on_select=self.open_reading, style=Pack(flex=1),
        )
        self.content = theme.page(
            theme.row(self.status_dot, self.status),
            theme.card(self.kicker, self.big, self.caption, theme.row(self.add_note, self.undo)),
            theme.field("Reading for", self.person.widget),
            theme.field("Taken at", self.location),
            theme.buttons(theme.button("Add a reading by hand", self.add_manual, primary=True)),
            theme.heading("Latest readings"),
            self.recent,
        )

    def set_status(self, state: str, text: str) -> None:
        self.status_dot.style.color = status_color(state)
        self.status.text = theme.wrap(text, theme.PAGE_INSET + theme.text_width("●") + 8)

    def person_changed(self, person_id: int | None) -> None:
        self.app.store.set("active_person", "" if person_id is None else str(person_id))
        self.show_last()

    def active_person(self) -> int | None:
        value = self.app.store.get("active_person", "")
        return int(value) if value else None

    def received(self, received: Received) -> None:
        now = datetime.now(timezone.utc)
        if received.taken:
            repeat = is_repeat(received, self.app.store)
        else:
            repeat = is_replay(received, self.app.store.latest_wand_reading(), now)
        if repeat:
            log.info("Ignoring a reading that was sent before: %s", received)
            return
        if received.value is None:
            problem = "isn't a temperature"
        elif not plausible(received.value, received.unit):
            problem = "can't be a body temperature"
        elif received.taken and abs(now - received.taken) > RECENT:
            problem = f"it says was taken {when(received.taken)}"
        else:
            self.last = self.app.store.save_reading(Reading(
                id=None, person_id=self.person.person_id, taken=received.taken or now,
                value=received.value, unit=received.unit, location=self.location.value.key,
                source=received.source,
            ))
            self.app.changed()
            return
        log.info("Not saving %r: %s", received.text, problem)
        self.kicker.text = "NOT SAVED"
        self.big.text = str(received)
        self.big.style.color = theme.ACCENT
        self.caption.text = theme.wrap(f"The thermometer sent “{received}”, which {problem}. Not saved.", theme.CARD_INSET)

    def show_last(self) -> None:
        saved = self.app.store.reading(self.last.id) if self.last else None
        self.last = saved
        reading = self.shown = saved or self.latest_reading()
        self.undo.enabled = saved is not None
        self.add_note.enabled = reading is not None
        if reading is None:
            self.kicker.text = ""
            self.big.text = "—"
            self.big.style.color = theme.MUTED
            self.caption.text = "Take a reading with your thermometer."
            return
        self.kicker.text = "JUST SAVED" if saved else "LAST READING"
        self.big.text = format_temp(reading.value, reading.unit, self.app.display_unit)
        self.big.style.color = theme.HIGH if stats.is_high(reading, self.app.high_c) else theme.NORMAL
        person = self.app.store.person(reading.person_id) if reading.person_id else None
        who = person.name if person else "Nobody yet"
        self.caption.text = theme.wrap(f"{who} · {LOCATIONS[reading.location]} · {when(reading.taken)}", theme.CARD_INSET)

    def latest_reading(self) -> Reading | None:
        """The active person's latest reading, or anyone's if nobody is chosen."""
        person_id = self.person.person_id
        found = self.app.store.readings(limit=1) if person_id is None else self.app.store.readings(person_id, limit=1)
        return found[0] if found else None

    def refresh(self) -> None:
        self.person.refresh(self.active_person())
        self.show_last()
        names = {p.id: p.name for p in self.app.store.people()}
        unit, high_c = self.app.display_unit, self.app.high_c
        self.recent.data = [
            {
                "id": r.id, "when": when(r.taken), "who": names.get(r.person_id, "—"),
                "temperature": format_temp(r.value, r.unit, unit) + ("  ▲" if stats.is_high(r, high_c) else ""),
            }
            for r in self.app.store.readings(limit=20)
        ]

    async def undo_last(self, widget) -> None:
        if self.last is not None:
            self.app.store.delete_reading(self.last.id)
            self.last = None
            self.app.changed()

    def note_last(self, widget) -> None:
        if self.shown is not None and (reading := self.app.store.reading(self.shown.id)):
            self.stack.push(ReadingForm(self.app, reading))

    def add_manual(self, widget) -> None:
        self.stack.push(ReadingForm(self.app, person_id=self.person.person_id))

    def open_reading(self, widget) -> None:
        if (row := widget.selection) is not None and (reading := self.app.store.reading(row.id)):
            self.stack.push(ReadingForm(self.app, reading))


# The People tab.


class PeoplePage(Page):
    def __init__(self, app):
        super().__init__(app)
        self.empty = theme.note()
        self.table = toga.Table(
            columns=["Name", "Latest", "Highest"],
            on_select=self.open_person, style=Pack(flex=1),
        )
        self.period = theme.note()
        self.content = theme.page(
            theme.title("People"),
            self.period,
            self.table,
            self.empty,
        )

    def refresh(self) -> None:
        store, unit, high_c = self.app.store, self.app.display_unit, self.app.high_c
        since = stats.period_start(self.app.period)
        self.period.text = f"Highest: {stats.period_label(self.app.period).lower()}."
        rows = []
        people: list[Person | None] = list(store.people())
        if store.readings(person_id=None, limit=1):
            people.append(None)
        for person in people:
            pid = person.id if person else None
            summary = stats.summarize(store.readings(person_id=pid, since=since), high_c)
            latest = store.readings(person_id=pid, limit=1)
            highest = summary.highest
            rows.append({
                "id": pid,
                "name": person.name if person else "Unassigned readings",
                "latest": format_temp(latest[0].value, latest[0].unit, unit) if latest else "—",
                "highest": (format_temp(highest.value, highest.unit, unit) + ("  ▲" if summary.high_count else ""))
                if highest else "—",
            })
        self.table.data = rows
        self.empty.text = "" if rows else theme.wrap("Add the people whose temperatures you take with ⋮ › Add person.")

    def open_person(self, widget) -> None:
        if (row := widget.selection) is not None:
            self.stack.push(PersonPage(self.app, row.id))


class PersonPage(Page):
    """One person's summary, chart and readings. `person_id` None shows
    readings not yet assigned to anyone. `back` is False when the page is
    the People tab itself, because there's only one person."""

    def __init__(self, app, person_id: int | None, back: bool = True):
        super().__init__(app)
        self.person_id = person_id
        self.name = theme.title("")
        self.latest = theme.note()
        self.period = theme.heading("")
        self.highest, self.average, self.count = toga.Label("—"), toga.Label("—"), toga.Label("—")
        self.count_caption = toga.Label("readings")
        self.size = (0.0, 0.0)
        self.canvas = toga.Canvas(on_resize=self.resized, style=Pack(height=200))
        self.table = toga.Table(
            columns=["When", "Temperature", "Where", "Note"],
            on_select=self.open_reading, style=Pack(flex=1),
        )
        # Toga's Android Table creates a view for every row, so show a page
        # of readings at a time rather than years of history at once.
        self.shown = self.PAGE
        self.showing = theme.note()
        self.more = theme.button("Show older readings", self.show_more)
        buttons = [theme.button("Add reading", self.add_reading, primary=True)]
        if person_id is not None:
            buttons.append(theme.button("Edit", lambda w: self.stack.push(PersonForm(self.app, self.person))))
        else:
            buttons.append(theme.button("Clear readings", self.clear_readings))
        self.content = theme.page(
            *([back_button(self, "‹ People")] if back else []),
            self.name, self.latest,
            self.period,
            theme.row(
                theme.tile(self.highest, "highest"),
                theme.tile(self.average, "average"),
                theme.tile(self.count, self.count_caption),
            ),
            self.canvas,
            theme.buttons(*buttons),
            self.table,
            theme.buttons(self.more),
            self.showing,
        )

    PAGE = 100

    @property
    def person(self) -> Person | None:
        return self.app.store.person(self.person_id) if self.person_id is not None else None

    def refresh(self) -> None:
        store, unit, high_c = self.app.store, self.app.display_unit, self.app.high_c
        person = self.person
        if self.person_id is not None and person is None:  # Deleted elsewhere.
            self.stack.pop()
            return
        self.name.text = person.name if person else "Unassigned readings"
        self.name.style.color = theme.person_color(person.color) if person else theme.INK
        since = stats.period_start(self.app.period)
        self.period_readings = store.readings(person_id=self.person_id, since=since)
        summary = stats.summarize(self.period_readings, high_c)
        self.period.text = stats.period_label(self.app.period)
        if summary.count:
            self.highest.text = format_temp(summary.highest.value, summary.highest.unit, unit)
            self.highest.style.color = theme.HIGH if stats.is_high(summary.highest, high_c) else theme.INK
            self.average.text = format_temp(summary.average_c, C, unit)
            self.count.text = f"{summary.count:,}"
        else:
            self.highest.text = self.average.text = self.count.text = "—"
            self.highest.style.color = theme.INK
        self.count_caption.text = f"reading{'s' if summary.count != 1 else ''}" + (
            f" · {summary.high_count} high" if summary.high_count else ""
        )
        shown = store.readings(person_id=self.person_id, limit=self.shown)
        total = store.count_readings(self.person_id)
        self.latest.text = (
            f"Latest {format_temp(shown[0].value, shown[0].unit, unit)} · {when(shown[0].taken)}"
            if shown else "No readings yet."
        )
        self.table.data = [
            {
                "id": r.id, "when": when(r.taken),
                "temperature": format_temp(r.value, r.unit, unit) + ("  ▲" if stats.is_high(r, high_c) else ""),
                "where": LOCATIONS[r.location], "note": r.note.splitlines()[0] if r.note else "",
            }
            for r in shown
        ]
        self.showing.text = f"Showing the latest {len(shown)} of {total:,} readings." if total > len(shown) else ""
        self.more.enabled = total > len(shown)
        self.redraw()

    def show_more(self, widget) -> None:
        self.shown += self.PAGE * 2
        self.refresh()

    def resized(self, widget, width, height, **kwargs) -> None:
        self.size = (width, height)
        self.redraw()

    def redraw(self) -> None:
        chart.draw(self.canvas, *self.size, getattr(self, "period_readings", []), self.app.high_c, self.app.display_unit)

    def add_reading(self, widget) -> None:
        self.stack.push(ReadingForm(self.app, person_id=self.person_id))

    def open_reading(self, widget) -> None:
        if (row := widget.selection) is not None and (reading := self.app.store.reading(row.id)):
            self.stack.push(ReadingForm(self.app, reading))

    async def clear_readings(self, widget) -> None:
        await confirm_clear(self.app, None, "unassigned readings")


# Forms.


class PersonForm(Page):
    def __init__(self, app, person: Person | None = None):
        super().__init__(app)
        self.person = person
        self.name = toga.TextInput(value=person.name if person else "", placeholder="Name")
        self.color = toga.Selection(
            items=[{"label": name, "color": color} for name, color in theme.PERSON_COLORS], accessor="label",
        )
        if person:
            for item in self.color.items:
                if item.color == person.color:
                    self.color.value = item
        self.error = toga.Label("", style=Pack(color=theme.HIGH))
        content = [
            back_button(self, "‹ Cancel"),
            theme.title("Edit person" if person else "Add person"),
            theme.field("Name", self.name),
            theme.field("Color", self.color),
            self.error,
            theme.button("Save", self.save, primary=True),
        ]
        if person:
            content += [
                theme.heading("Remove"),
                theme.note("Clearing deletes their readings but keeps them. Deleting removes them and their "
                           "readings. Neither can be undone."),
                theme.buttons(
                    theme.button("Clear readings", self.clear_readings),
                    theme.button("Delete person", self.delete_person),
                ),
            ]
        self.content = theme.page(*content, scroll=True)

    def save(self, widget) -> None:
        name = self.name.value.strip()
        if not name:
            self.error.text = "Give this person a name."
            return
        if self.person:
            self.person.name, self.person.color = name, self.color.value.color
            self.app.store.update_person(self.person)
        else:
            person = self.app.store.add_person(name, self.color.value.color if self.color.value else None)
            if self.app.now.active_person() is None:
                self.app.store.set("active_person", str(person.id))
        self.stack.pop()
        self.app.changed()

    async def clear_readings(self, widget) -> None:
        if await confirm_clear(self.app, self.person.id, self.person.name):
            self.stack.pop()

    async def delete_person(self, widget) -> None:
        person = self.person
        count = self.app.store.count_readings(person.id)
        if await self.app.main_window.dialog(toga.ConfirmDialog(
            f"Delete {person.name}?",
            f"This deletes {person.name} and their {count:,} reading{'s' if count != 1 else ''}. It can't be undone.",
        )):
            self.app.store.delete_person(person.id)
            if self.app.now.active_person() == person.id:
                self.app.store.set("active_person", "")
            # Back to the person's page, which sees they're gone and closes too.
            self.stack.pop()
            self.app.changed()


class ReadingForm(Page):
    """Add a reading by hand, or edit any reading's details and note."""

    def __init__(self, app, reading: Reading | None = None, person_id: int | None = None):
        super().__init__(app)
        self.reading = reading
        unit = reading.unit if reading else app.display_unit
        taken = (reading.taken if reading else datetime.now(timezone.utc)).astimezone()
        self.person = PersonChoice(app)
        self.initial_person = reading.person_id if reading else person_id
        self.value = toga.NumberInput(step=Decimal("0.1"), value=Decimal(f"{reading.value:.1f}") if reading else None)
        self.unit = toga.Selection(items=[label(F), label(C)], value=label(unit))
        self.location = location_choice(reading.location if reading else "forehead")
        self.date = toga.DateInput(value=taken.date())
        self.time = toga.TimeInput(value=taken.time().replace(second=0, microsecond=0))
        self.note = toga.MultilineTextInput(value=reading.note if reading else "", placeholder="Symptoms, medicine…",
                                            style=Pack(height=110))
        self.error = toga.Label("", style=Pack(color=theme.HIGH))
        source = {"manual": "Added by hand", "import": "Imported"}
        widgets = [
            back_button(self, "‹ Cancel"),
            theme.title("Edit reading" if reading else "Add a reading"),
            theme.note(source.get(reading.source, "From the thermometer") if reading else "For readings from another thermometer."),
            theme.field("For", self.person.widget),
            theme.field("Temperature", self.value),
            theme.field("Unit", self.unit),
            theme.field("Taken at", self.location),
            theme.field("Date", self.date),
            theme.field("Time", self.time),
            theme.field("Note", self.note),
            self.error,
            theme.button("Save", self.save, primary=True),
        ]
        if reading:
            widgets.append(theme.button("Delete reading", self.delete))
        self.content = theme.page(*widgets, scroll=True)

    def refresh(self) -> None:
        if not self.person.widget.items:
            self.person.refresh(self.initial_person)

    def save(self, widget) -> None:
        if self.value.value is None:
            self.error.text = "Enter a temperature."
            return
        value = float(self.value.value)
        unit = F if self.unit.value == label(F) else C
        if not plausible(value, unit):
            self.error.text = theme.wrap(f"{value} {label(unit)} doesn't look like a body temperature. Check the unit.")
            return
        taken = datetime.combine(self.date.value, self.time.value).astimezone()
        reading = self.reading or Reading(id=None, person_id=None, taken=taken, value=value, unit=unit, source="manual")
        reading.person_id = self.person.person_id
        reading.taken, reading.value, reading.unit = taken, value, unit
        reading.location = self.location.value.key
        reading.note = self.note.value
        self.app.store.save_reading(reading)
        self.stack.pop()
        self.app.changed()

    async def delete(self, widget) -> None:
        if await self.app.main_window.dialog(toga.ConfirmDialog("Delete this reading?", "It can't be undone.")):
            self.app.store.delete_reading(self.reading.id)
            self.stack.pop()
            self.app.changed()


# The Settings tab.


class SettingsPage(Page):
    def __init__(self, app):
        super().__init__(app)
        self._updating = False
        self.unit = toga.Selection(items=[label(F), label(C)], value=label(app.display_unit), on_change=self.unit_changed)
        self.high = toga.NumberInput(step=Decimal("0.1"), on_change=self.high_changed, style=Pack(flex=1))
        self.high_unit = toga.Label("", style=Pack(width=30))
        self.period = toga.Selection(
            items=[{"label": text, "key": key} for key, text, _ in stats.PERIODS], accessor="label",
            on_change=self.period_changed,
        )
        self.import_status = theme.note()
        self.content = theme.page(
            theme.title("Settings"),
            theme.field("Show in", self.unit),
            theme.heading("High temperature"),
            theme.note("Readings at or above this are flagged, and it's drawn on charts."),
            theme.row(self.high, self.high_unit, theme.button("Default", self.reset_high)),
            theme.heading("Summaries"),
            theme.field("Cover", self.period),
            theme.heading("Import"),
            theme.note("Bring in people and readings from a Temp Tracker import file, such as one exported "
                       "from ThermoWorks Health. Importing the same file again adds nothing twice."),
            theme.button("Import from a file…", self.import_file),
            self.import_status,
            theme.heading("About"),
            theme.note(f"{app.formal_name} {app.version}. Works with the ThermoWorks WAND Blue, "
                       "Beurer FT 95, and Kinsa Smart Ear, and should work with other thermometers that use Bluetooth's "
                       "Health Thermometer service. Not made by or affiliated with ThermoWorks, Beurer, or Kinsa."),
            scroll=True,
        )

    def refresh(self) -> None:
        self._updating = True
        try:
            unit = self.app.display_unit
            self.unit.value = label(unit)
            self.high.value = Decimal(f"{from_celsius(self.app.high_c, unit):.1f}")
            self.high_unit.text = label(unit)
            for item in self.period.items:
                if item.key == self.app.period:
                    self.period.value = item
        finally:
            self._updating = False

    def unit_changed(self, widget) -> None:
        if not self._updating:
            self.app.store.set("unit", F if widget.value == label(F) else C)
            self.refresh()
            self.app.changed()

    def high_changed(self, widget) -> None:
        if self._updating or widget.value is None:
            return
        celsius = to_celsius(float(widget.value), self.app.display_unit)
        if 30 <= celsius <= 45:
            self.app.store.set("high_c", f"{celsius:.4f}")
            self.app.changed()

    def reset_high(self, widget) -> None:
        self.app.store.set("high_c", str(DEFAULT_HIGH_C))
        self.refresh()
        self.app.changed()

    def period_changed(self, widget) -> None:
        if not self._updating and widget.value is not None:
            self.app.store.set("period", widget.value.key)
            self.app.changed()

    async def import_file(self, widget) -> None:
        try:
            text = await self.app.choose_import_file()
        except Exception as exc:
            self.import_status.text = theme.wrap(f"Couldn't open the file: {exc}")
            return
        if text is None:
            return
        try:
            result = import_json(self.app.store, text)
        except ImportError_ as exc:
            self.import_status.text = theme.wrap(str(exc))
            return
        self.import_status.text = theme.wrap(result.describe())
        self.app.changed()
