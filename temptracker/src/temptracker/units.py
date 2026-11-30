"""Temperature units and formatting."""

from __future__ import annotations

F, C = "F", "C"
UNITS = (F, C)

#: 100.4 °F, the usual fever threshold. Users can change it in Settings.
DEFAULT_HIGH_C = 38.0

#: Anything outside this range is a typo or a Wand error, such as the 00.0 it
#: sometimes sends, not a body temperature.
PLAUSIBLE_C = (20.0, 50.0)


def to_celsius(value: float, unit: str) -> float:
    return value if unit == C else (value - 32) * 5 / 9


def plausible(value: float, unit: str) -> bool:
    low, high = PLAUSIBLE_C
    return low <= to_celsius(value, unit) <= high


def from_celsius(celsius: float, unit: str) -> float:
    return celsius if unit == C else celsius * 9 / 5 + 32


def convert(value: float, from_unit: str, to_unit: str) -> float:
    if from_unit == to_unit:
        return value
    return from_celsius(to_celsius(value, from_unit), to_unit)


def label(unit: str) -> str:
    return f"°{unit}"


def format_temp(value: float, unit: str, display_unit: str | None = None) -> str:
    """'100.4 °F'. Converts to `display_unit` if given; always one decimal place,
    which is what the Wand shows."""
    display_unit = display_unit or unit
    return f"{convert(value, unit, display_unit):.1f} {label(display_unit)}"
