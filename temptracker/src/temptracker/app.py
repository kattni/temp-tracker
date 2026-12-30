"""Temp Tracker: a temperature diary for the ThermoWorks WAND Blue."""

from __future__ import annotations

import asyncio
import logging

import toga
from toga.style import Pack

from caerulea import BluetoothError, Central

from . import stats, theme, thermometers
from .pages import NowPage, PeoplePage, PersonForm, PersonPage, SettingsPage, Stack
from .store import Store
from .units import DEFAULT_HIGH_C, F

log = logging.getLogger("temptracker")


class TempTracker(toga.App):
    def startup(self):
        theme.use_palette(self.dark_mode)
        self.paths.data.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.paths.data / "temptracker.sqlite3")

        self.now = NowPage(self)
        self.now_stack = Stack(self.now)
        self.only_person: int | None = None
        self.people_stack = Stack(PeoplePage(self))
        self.settings_stack = Stack(SettingsPage(self))
        self.tabs = toga.OptionContainer(
            content=[
                ("Now", self.now_stack.box, toga.Icon("resources/now")),
                ("People", self.people_stack.box, toga.Icon("resources/people")),
                ("Settings", self.settings_stack.box, toga.Icon("resources/settings")),
            ],
            on_select=self.tab_selected,
            style=Pack(flex=1),
        )
        # On Android, app commands appear in the ⋮ menu.
        self.commands.add(toga.Command(self.add_person, text="Add person…"))
        self.main_window = toga.MainWindow(title=self.formal_name)
        self.main_window.content = self.tabs
        self.update_people_tab()
        self.main_window.show()

    def add_person(self, command, **kwargs) -> None:
        self.tabs.current_tab = 1  # People
        self.people_stack.push(PersonForm(self))

    # Settings.

    @property
    def display_unit(self) -> str:
        return self.store.get("unit", F)

    @property
    def high_c(self) -> float:
        return float(self.store.get("high_c", str(DEFAULT_HIGH_C)))

    @property
    def period(self) -> str:
        return self.store.get("period", stats.DEFAULT_PERIOD)

    # Keeping pages current.

    def changed(self) -> None:
        """Data or settings changed; refresh what's on screen."""
        self.update_people_tab()
        self.now_stack.refresh()
        self.people_stack.refresh()

    def update_people_tab(self) -> None:
        """With only one person, the People tab is their page, under their
        name. Unassigned readings need the list, so they count as another."""
        people = self.store.people()
        only = people[0] if len(people) == 1 and not self.store.readings(person_id=None, limit=1) else None
        if (only.id if only else None) != self.only_person:
            self.only_person = only.id if only else None
            self.people_stack.reset(PersonPage(self, only.id, back=False) if only else PeoplePage(self))
        self.tabs.content[1].text = only.name if only else "People"

    def tab_selected(self, widget, **kwargs) -> None:
        {0: self.now_stack, 1: self.people_stack, 2: self.settings_stack}.get(
            widget.content.index(widget.current_tab), self.now_stack
        ).refresh()

    # The thermometers.

    async def on_running(self):
        self.central = Central()
        try:
            await self.central.open()
        except BluetoothError as exc:
            self.now.set_status("error", f"Bluetooth isn't available: {exc}")
            return
        async for reading in thermometers.readings(self.central, self.set_status):
            log.info("Reading: %s", reading)
            self.now.received(reading)

    def set_status(self, state: str, text: str) -> None:
        log.info("Status: %s", text)
        self.now.set_status(state, text)

    # Importing.

    async def choose_import_file(self) -> str | None:
        """Let the user pick a file; return its text, or None if they cancel."""
        if toga.platform.current_platform == "android":
            return await self._choose_android_document()
        path = await self.main_window.dialog(toga.OpenFileDialog("Import", file_types=["json"]))
        return None if path is None else path.read_text(encoding="utf-8")

    async def _choose_android_document(self) -> str | None:
        # Toga's file dialogs aren't implemented on Android, so use the
        # system document picker directly.
        from android.app import Activity
        from android.content import Intent
        from java.io import BufferedReader, InputStreamReader

        loop = asyncio.get_running_loop()
        picked = loop.create_future()
        intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.setType("*/*")

        def on_complete(code, data):
            loop.call_soon_threadsafe(lambda: picked.done() or picked.set_result((code, data)))

        self._impl.start_activity(intent, on_complete=on_complete)
        code, data = await picked
        if code != Activity.RESULT_OK or data is None:
            return None
        stream = self._impl.native.getContentResolver().openInputStream(data.getData())
        reader = BufferedReader(InputStreamReader(stream, "UTF-8"))
        lines = []
        try:
            while (line := reader.readLine()) is not None:
                lines.append(line)
        finally:
            reader.close()
        return "\n".join(lines)


def main():
    # While caerulea's Android backend is new, log every Bluetooth step.
    logging.basicConfig(level=logging.DEBUG, format="%(name)s %(levelname)s %(message)s")
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    return TempTracker()
