"""A small temperature-over-time chart, drawn on a Toga Canvas."""

from __future__ import annotations

from datetime import datetime, timezone

import toga
from toga.constants import SANS_SERIF, Baseline

from . import theme
from .dates import day
from .stats import is_high
from .store import Reading
from .units import convert, from_celsius, label

LEFT, RIGHT, TOP, BOTTOM = 46, 14, 14, 30
FONT = None  # Created on first draw: a Font needs the Toga backend running.

MAX_POINTS = 200


def thin(points: list[Reading], limit: int = MAX_POINTS) -> list[Reading]:
    """At most `limit` readings, in time order: the highest in each equal slice
    of time, so fevers stay visible. Every drawing call crosses into Java on
    Android, so years of readings would make redraws slow."""
    if len(points) <= limit:
        return points
    t0, t1 = points[0].taken.timestamp(), points[-1].taken.timestamp()
    span = max(t1 - t0, 1.0)
    slices: dict[int, Reading] = {}
    for reading in points:
        index = min(int((reading.taken.timestamp() - t0) / span * limit), limit - 1)
        if index not in slices or reading.celsius > slices[index].celsius:
            slices[index] = reading
    return [slices[i] for i in sorted(slices)]


def draw(canvas: toga.Canvas, width: float, height: float, readings: list[Reading], high_c: float, unit: str) -> None:
    global FONT
    if FONT is None:
        FONT = toga.Font(SANS_SERIF, 10)
    # Canvas.clear() removes child widgets; this erases the drawing.
    canvas.root_state.drawing_actions.clear()
    canvas.redraw()
    if width <= LEFT + RIGHT or height <= TOP + BOTTOM:
        return
    points = thin(sorted(readings, key=lambda r: r.taken))
    if len(points) < 2:
        with canvas.state(fill_style=theme.MUTED):
            canvas.fill_text("Take two or more readings to see a chart.", LEFT, height / 2, font=FONT)
        return

    values = [convert(r.value, r.unit, unit) for r in points]
    high = from_celsius(high_c, unit)
    low_v, high_v = min(*values, high), max(*values, high)
    pad = max(0.5, (high_v - low_v) * 0.15)
    low_v, high_v = low_v - pad, high_v + pad
    t0, t1 = points[0].taken.timestamp(), points[-1].taken.timestamp()
    span = max(t1 - t0, 1.0)
    plot_w, plot_h = width - LEFT - RIGHT, height - TOP - BOTTOM

    def x(reading: Reading) -> float:
        return LEFT + (reading.taken.timestamp() - t0) / span * plot_w

    def y(value: float) -> float:
        return TOP + (high_v - value) / (high_v - low_v) * plot_h

    def gutter(text: str, at: float, color: str) -> None:
        """A value label in the left margin, right-aligned against the plot."""
        text_w, _ = canvas.measure_text(text, FONT)
        with canvas.state(fill_style=color):
            canvas.fill_text(text, LEFT - 6 - text_w, at, font=FONT, baseline=Baseline.MIDDLE)

    # Value gridlines, labelled unless the threshold's label is in the way.
    for i in range(3):
        value = low_v + (high_v - low_v) * (i + 0.5) / 3
        canvas.begin_path()
        canvas.move_to(LEFT, y(value))
        canvas.line_to(width - RIGHT, y(value))
        canvas.stroke(color=theme.GRID, line_width=1)
        if abs(y(value) - y(high)) >= 14:
            gutter(f"{value:.1f}", y(value), theme.MUTED)

    # The high-temperature threshold, labelled in the margin so it can't
    # cover a reading.
    canvas.begin_path()
    canvas.move_to(LEFT, y(high))
    canvas.line_to(width - RIGHT, y(high))
    canvas.stroke(color=theme.HIGH, line_width=1.5, line_dash=[6, 4])
    gutter(f"{high:.1f}", y(high), theme.HIGH)
    with canvas.state(fill_style=theme.MUTED):
        canvas.fill_text(label(unit), 4, TOP - 2, font=FONT)

    # The readings.
    canvas.begin_path()
    canvas.move_to(x(points[0]), y(values[0]))
    for reading, value in zip(points[1:], values[1:]):
        canvas.line_to(x(reading), y(value))
    canvas.stroke(color=theme.PRIMARY, line_width=2)
    for reading, value in zip(points, values):
        canvas.begin_path()
        canvas.arc(x(reading), y(value), 3.5)
        canvas.fill(color=theme.HIGH if is_high(reading, high_c) else theme.PRIMARY)

    # Dates: each end, and the middle when there's room and it's different.
    start, end = day(points[0].taken), day(points[-1].taken)
    start_w, _ = canvas.measure_text(start, FONT)
    end_w, _ = canvas.measure_text(end, FONT)
    with canvas.state(fill_style=theme.INK):
        if start == end:
            canvas.fill_text(start, LEFT + (plot_w - start_w) / 2, height - 8, font=FONT)
            return
        canvas.fill_text(start, LEFT, height - 8, font=FONT)
        canvas.fill_text(end, width - RIGHT - end_w, height - 8, font=FONT)
        middle = day(datetime.fromtimestamp(t0 + span / 2, tz=timezone.utc))
        middle_w, _ = canvas.measure_text(middle, FONT)
        middle_x = LEFT + (plot_w - middle_w) / 2
        if middle not in (start, end) and LEFT + start_w + 12 < middle_x < width - RIGHT - end_w - 12 - middle_w:
            canvas.fill_text(middle, middle_x, height - 8, font=FONT)
