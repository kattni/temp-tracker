# Temp Tracker

A temperature diary for the ThermoWorks WAND Blue, Beurer FT 95, and Kinsa Smart
Ear thermometers. Temp Tracker receives readings from the thermometer over
Bluetooth and keeps them for each person, with a summary and a chart for each
one. It was written to replace the official ThermoWorks Health app.

It should also work with other thermometers that use Bluetooth's standard Health
Thermometer service, but only the FT 95 has been tested.

If a Kinsa shows "APP" instead of taking a reading, quickly double-click its
button.

It's an Android app written in Python with [Toga](https://github.com/beeware/toga)
and built with [Briefcase](https://github.com/beeware/briefcase).

Temp Tracker isn't made by or affiliated with ThermoWorks, Beurer, or Kinsa.

## Status

Early and personal: version 0.0.1, Android only, installed by building it from
source. One of its dependencies comes from GitHub rather than PyPI:
[caerulea](https://github.com/kattni/caerulea), the Bluetooth Low Energy library
it uses to talk to the thermometer, pinned to a commit on `main`.

## What it does

- **Now** connects to the thermometer when you press its button and shows each
  reading as it arrives. Choose who the reading is for and where it was taken
  (forehead, ear, armpit, oral, rectal, or other). You can add a note to the latest
  reading, undo it, or add a reading by hand.
- **People** shows each person's highest and average temperature, how many
  readings they have, a chart, and their readings. Readings and people can be
  edited or removed.
- **Settings** chooses °F or °C, the high temperature (readings at or above it
  are flagged, and it's drawn on charts), and the period the summaries cover.
  It also imports people and readings from a file.

## Building

You need Python 3.11 or newer. Briefcase downloads the Android SDK and a JDK
the first time it builds.

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
python -m pip install briefcase
```

```bash
cd temptracker
```

```bash
briefcase run android
```

`pyproject.toml` also has a macOS configuration, used only for development
with `briefcase dev`.

## Running the tests

From `temptracker/`, with caerulea and pytest installed:

```bash
python -m pip install pytest "caerulea @ git+https://github.com/kattni/caerulea.git"
```

```bash
PYTHONPATH=src python -m pytest
```

That installs caerulea from `main`. `pyproject.toml` pins the exact commit the
app is built with.

## Importing readings

**Settings → Import from a file…** reads a JSON import file. The format is
described at the top of [`importer.py`](temptracker/src/temptracker/importer.py).
Importing the same file again adds nothing twice.

Two tools in `tools/` make import files from the official app's data. Both
only read local files.

- [`official_history.py`](tools/official_history.py) works from Android
  accessibility dumps (`uiautomator dump`) taken while scrolling one person's
  History tab in ThermoWorks Health.
- [`export_thermoworks.py`](tools/export_thermoworks.py) reads the offline
  data cache of the official app's Mac version. So far it only describes what's
  cached (`--summary`). Writing an import file isn't done yet.

## What's here

- [`temptracker/`](temptracker): the app, a Briefcase project.
- [`tools/`](tools): the import tools above, and `make_icons.py`, which draws
  the app icon and tab icons.
- [`docs/wand-protocol.md`](docs/wand-protocol.md): what the WAND Blue sends
  over Bluetooth, from observing one.
- [`notes/`](notes): briefs for Toga changes the app needed.

## License

No license has been chosen yet.
