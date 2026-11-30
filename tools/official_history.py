"""Turn the official app's History screen into a Temp Tracker import file.

Input: Android accessibility dumps (`uiautomator dump`) taken while scrolling
one person's History tab in ThermoWorks Health. Each reading appears as:

    100.1°F
     Thu, Nov 19 at 5:34:37 PM
    WAND Blue
    Forehead

The dates have no year. History is newest first, so the year is worked out
backwards from `--latest-year`: each reading gets the most recent year in
which its date fell on the weekday shown, without coming after the reading
listed above it.

    python3 -I tools/official_history.py --person "Kattni" -o kattni.json dumps/*.xml
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime

LINE = re.compile(
    r"^\s*(?P<value>-?\d+(?:\.\d+)?)\s*°(?P<unit>[FC])\s*\n"
    r"\s*(?P<weekday>Mon|Tue|Wed|Thu|Fri|Sat|Sun), (?P<month>[A-Z][a-z]{2}) (?P<day>\d{1,2}) at "
    r"(?P<time>\d{1,2}:\d{2}:\d{2} [AP]M)\s*\n"
    r"\s*(?P<source>[^\n]+?)\s*\n"
    r"\s*(?P<location>[^\n]+?)\s*"
    r"(?:\n(?P<extra>[\s\S]*))?$"
)
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
LOCATIONS = {"forehead": "forehead", "armpit": "armpit", "oral": "oral", "rectal": "rectal"}


def _natural(path: str) -> list:
    """Sort 'history-100.xml' after 'history-99.xml'."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", path)]


def labels(paths: list[str]) -> list[str]:
    """Reading labels in screen order, each once."""
    seen: dict[str, None] = {}
    for path in sorted(paths, key=_natural):
        for node in ET.parse(path).getroot().iter("node"):
            label = node.get("content-desc") or ""
            if " at " in label and "°" in label:
                seen.setdefault(label, None)
    return list(seen)


def with_year(match: re.Match, before: datetime | None, latest_year: int) -> datetime:
    start = before.year if before else latest_year
    for year in range(start, start - 12, -1):
        try:
            moment = datetime.strptime(
                f"{year} {match['month']} {match['day']} {match['time']}", "%Y %b %d %I:%M:%S %p"
            )
        except ValueError:  # Feb 29 in a non-leap year.
            continue
        if WEEKDAYS[moment.weekday()] == match["weekday"] and (before is None or moment <= before):
            return moment
    raise ValueError(f"No year fits {match['weekday']}, {match['month']} {match['day']} before {before}")


def convert(paths: list[str], person: str, latest_year: int) -> tuple[dict, list[str]]:
    readings, problems = [], []
    before = None
    for label in labels(paths):
        match = LINE.match(label)
        if not match:
            problems.append(f"unrecognised: {label!r}")
            continue
        moment = with_year(match, before, latest_year)
        before = moment
        source = match["source"].lower()
        location = match["location"].strip().lower()
        local = moment.astimezone()  # The phone and this Mac share a time zone.
        readings.append({
            "id": f"{person}:{local.isoformat()}:{match['value']}{match['unit']}",
            "person": person,
            "taken": local.isoformat(),
            "value": float(match["value"]),
            "unit": match["unit"],
            "location": LOCATIONS.get(location, "other"),
            "source": "wand" if "wand" in source else "manual" if "manual" in source else "import",
            "note": (match["extra"] or "").strip(),
        })
        if location not in LOCATIONS:
            problems.append(f"location {match['location']!r} imported as Other")
    data = {
        "format": "temptracker-import",
        "version": 1,
        "people": [{"id": person, "name": person}],
        "readings": readings,
    }
    return data, problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dumps", nargs="+", help="uiautomator dumps, in the order they were taken")
    parser.add_argument("--person", required=True, help="the person's name, as shown in the app")
    parser.add_argument("--latest-year", type=int, default=datetime.now().year)
    parser.add_argument("-o", "--output", required=True)
    args = parser.parse_args()
    data, problems = convert(args.dumps, args.person, args.latest_year)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    readings = data["readings"]
    print(f"{len(readings)} readings for {args.person}", file=sys.stderr)
    if readings:
        print(f"  newest {readings[0]['taken']}, oldest {readings[-1]['taken']}", file=sys.stderr)
    for problem in problems:
        print(f"  {problem}", file=sys.stderr)


if __name__ == "__main__":
    main()
