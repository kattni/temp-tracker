# WAND Blue Bluetooth protocol

What the replacement app needs to know to talk to a ThermoWorks WAND Blue.
This is written from observing one WAND Blue over Bluetooth from macOS
(2026-11-19), not from the official app's code. Each statement says whether it
was observed or is still unconfirmed.

## Finding the Wand

- **Observed:** it advertises with the local name `TW_WANDBLUE` and nothing
  else: no service UUIDs, manufacturer data or service data. Find it by name.
- **Observed:** it only advertises while awake, after a button press.
- **Observed:** it goes to sleep about a minute after its last activity. The
  connection then ends with "connection timed out": the Wand switches its radio
  off instead of disconnecting cleanly. In one session the last reading was at
  18:26:30 and the link dropped at 18:27:33. A connection made late in an awake
  period, with no reading taken, dropped after 9 seconds.

## GATT table

One service, the Nordic UART Service. Its ATT MTU is 23.

| Characteristic | UUID | Properties | Use |
|---|---|---|---|
| TX | `6e400003-b5a3-f393-e0a9-e50e24dcca9e` | notify | Readings (observed) |
| RX | `6e400002-b5a3-f393-e0a9-e50e24dcca9e` | write, write without response | Unknown. Nothing needed to be written to get readings. |

The service is `6e400001-b5a3-f393-e0a9-e50e24dcca9e`. macOS hides the
standard Generic Access and Generic Attribute services, so they may also exist.

## Readings

- **Observed:** one notification per reading on TX, as ASCII text:

  ```
  <value>*<unit>\r\n
  ```

  `*` stands in for a degree sign. Captured examples:

  | Bytes | Text |
  |---|---|
  | `31 30 30 2e 37 2a 46 0d 0a` | `100.7*F\r\n` |
  | `39 39 2e 35 2a 46 0d 0a` | `99.5*F\r\n` |

- **Observed:** the value sent is exactly what the Wand's display shows. Both
  captured readings matched the display, unit included.
- **Observed:** subscribing to TX is enough. Readings arrive without writing anything.
- **Observed:** when a central reconnects while the Wand is still awake, the
  Wand immediately replays its last reading, 40–90 ms after notifications are
  enabled. A real measurement arrives seconds after connecting. After the Wand
  has slept and been woken by its button, there was no replay. So an early
  reading is either a duplicate of one already received, or a reading taken
  while nothing was connected. Temp Tracker skips it only if it matches the last
  saved Wand reading from the past 10 minutes.
- **Observed once (2026-11-24):** the Wand sent `00.0*F\r\n`
  (`30 30 2e 30 2a 46 0d 0a`). It arrived 3.9 s after subscribing, so it
  wasn't a replay. A real `99.7*F` followed 5 s later, and only one reading
  was taken. The cause is unknown. None of the official app's 1,251 readings
  is below 90 °F or 32 °C, so it probably drops such values too. Temp Tracker
  doesn't save Wand readings outside 20–50 °C.
- **Unconfirmed:** Celsius readings over Bluetooth. The Wand does report in °C:
  the official app's history has a 38.9 °C Wand reading. The app contains the
  string `*C`, so they are probably `<value>*C\r\n`, but that hasn't been captured.
- **Unconfirmed:** out-of-range and error messages. The official app contains
  the strings `HI` and `LO` and the states `ERROR_HIGH` and `ERROR_LOW`, which
  suggests the Wand sends a word instead of a number when out of range.
- **Unknown:** whether readings taken while not connected are stored and sent later, and
  whether one reading can be split across two notifications. It hasn't been seen
  yet, but a parser should buffer until `\r\n` to be safe.

Raw captures are in `captures/`.
