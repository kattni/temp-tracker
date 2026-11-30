"""Colors and shared widget styles. Temp Tracker's own palette: purple and dark magenta."""

from __future__ import annotations

import textwrap

import toga
from toga.constants import BOLD, CENTER, COLUMN, ROW
from toga.style import Pack

from . import store

LIGHT = {
    "ink": "#211A2C", "muted": "#6E6580", "primary": "#5B2A8C", "accent": "#8E1C6C",
    "high": "#C2412D", "normal": "#2A7F62", "surface": "#F5F0FA", "grid": "#E8E0F0",
}
DARK = {
    "ink": "#ECE6F3", "muted": "#A9A1B6", "primary": "#CDA8F2", "accent": "#EE92CC",
    "high": "#FF8E78", "normal": "#72D6AC", "surface": "#2A2335", "grid": "#3B3248",
}
#: Filled buttons keep the brand purple in both modes; white reads on it.
BUTTON = "#5B2A8C"

#: The palette in use. `use_palette()` sets these before any page is built.
DARK_MODE = False
INK, MUTED, PRIMARY, ACCENT = LIGHT["ink"], LIGHT["muted"], LIGHT["primary"], LIGHT["accent"]
HIGH, NORMAL, SURFACE, GRID = LIGHT["high"], LIGHT["normal"], LIGHT["surface"], LIGHT["grid"]


def use_palette(dark_mode: bool | None) -> None:
    """Choose light or dark colors, following `toga.App.dark_mode`. Toga has no
    event for the system changing mode, so this happens once, at startup."""
    global DARK_MODE, INK, MUTED, PRIMARY, ACCENT, HIGH, NORMAL, SURFACE, GRID
    DARK_MODE = bool(dark_mode)
    p = DARK if DARK_MODE else LIGHT
    INK, MUTED, PRIMARY, ACCENT = p["ink"], p["muted"], p["primary"], p["accent"]
    HIGH, NORMAL, SURFACE, GRID = p["high"], p["normal"], p["surface"], p["grid"]

#: Colors a person can have, as (name, color), in the order new people get them.
PERSON_COLORS = list(zip(["Purple", "Magenta", "Teal", "Orange", "Slate", "Olive"], store.PERSON_COLORS))
#: People's colors are stored as these light-mode versions; on dark, show lighter ones.
DARK_PERSON_COLORS = dict(zip(store.PERSON_COLORS, ["#CDA8F2", "#EE92CC", "#5FD1C3", "#F2A65A", "#9DB4CC", "#B5D67A"]))


def person_color(color: str) -> str:
    return DARK_PERSON_COLORS.get(color, color) if DARK_MODE else color


def page(*children, scroll: bool = False) -> toga.Widget:
    box = toga.Box(children=list(children), style=Pack(direction=COLUMN, margin=16, gap=10, flex=1))
    if scroll:
        return toga.ScrollContainer(content=box, horizontal=False, style=Pack(flex=1))
    return box


def title(text: str, color: str | None = None) -> toga.Label:
    # INK is looked up here, not as a default argument, so dark mode applies.
    return toga.Label(text, style=Pack(font_size=22, font_weight=BOLD, color=color or INK))


def heading(text: str) -> toga.Label:
    return toga.Label(text, style=Pack(font_size=15, font_weight=BOLD, color=PRIMARY, margin_top=8))


#: Horizontal space taken by a page's margins, and by a card's inside a page.
PAGE_INSET = 2 * 16
CARD_INSET = PAGE_INSET + 2 * 12


def wrap(text: str, inset: float = PAGE_INSET) -> str:
    """Break `text` into lines that fit the window's width less `inset`.

    Toga's labels don't word-wrap on Android (notes/toga-label-wrap-brief.md),
    so measure the words and put the line breaks in here. Assumes the default
    font, which is what every wrapped label uses."""
    width = _window_width()
    if width is None:  # Too early to know; fall back to a phone-sized guess.
        return "\n".join(textwrap.fill(paragraph, 44) for paragraph in text.split("\n"))
    width = (width - inset) * 0.97  # A little slack for rounding.
    text = text.replace(" °", " °")  # Keep "99.7 °F" on one line.
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            candidate = f"{line} {word}" if line else word
            if line and text_width(candidate) > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return "\n".join(lines)


_measurer: toga.Canvas | None = None


def text_width(text: str) -> float:
    """The width of `text` in the default font, in CSS pixels."""
    global _measurer
    if _measurer is None:
        _measurer = toga.Canvas()  # Never shown: Toga can only measure text with a Canvas.
    return _measurer.measure_text(text)[0]


def _window_width() -> float | None:
    app = toga.App.app
    if app is None:
        return None
    try:
        return app.main_window.size.width
    except (ValueError, AttributeError):  # No main window yet: use the screen.
        return app.screens[0].size.width if app.screens else None


def note(text: str = "") -> toga.Label:
    return toga.Label(wrap(text), style=Pack(color=MUTED))


def row(*children) -> toga.Box:
    return toga.Box(children=list(children), style=Pack(direction=ROW, gap=8, align_items=CENTER))


def field(label_text: str, widget: toga.Widget) -> toga.Box:
    widget.style.flex = 1
    return row(toga.Label(label_text, style=Pack(width=110, color=INK)), widget)


def button(text: str, on_press, primary: bool = False) -> toga.Button:
    # Every button gets white text: in dark mode, Material3 pairs the theme's
    # purple with dark "on primary" text, because Briefcase can't give the
    # theme a lighter primary color for night mode.
    style = Pack(color="#FFFFFF")
    if primary:
        style.background_color = BUTTON
    return toga.Button(text, on_press=on_press, style=style)


def buttons(*children: toga.Button) -> toga.Box:
    """A row of buttons sharing the width equally."""
    for child in children:
        child.style.flex = 1
    return row(*children)


def card(*children) -> toga.Box:
    # In a row, only a flexible child stretches; centre the card's contents.
    inner = toga.Box(children=list(children), style=Pack(direction=COLUMN, gap=4, margin=12, flex=1, align_items=CENTER))
    return toga.Box(children=[inner], style=Pack(background_color=SURFACE))


def tile(value: toga.Label, caption: str | toga.Label) -> toga.Box:
    """A small statistic: a big value over a caption. Put several in a `row()`."""
    if isinstance(caption, str):
        caption = toga.Label(caption)
    value.style.update(font_size=18, font_weight=BOLD, color=INK, text_align=CENTER, margin_top=10)
    caption.style.update(font_size=11, color=MUTED, text_align=CENTER, margin_bottom=10)
    return toga.Box(
        children=[value, caption],
        style=Pack(direction=COLUMN, background_color=SURFACE, flex=1, gap=2, align_items=CENTER),
    )


CENTERED = Pack(text_align=CENTER)
