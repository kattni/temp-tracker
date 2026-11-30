"""Export people and readings from ThermoWorks Health's local cache.

The official app (a Flutter app using Firebase) keeps an offline copy of your
Firestore data in a LevelDB database. This tool reads that copy from the Mac
version of the app and writes a Temp Tracker import file. It only reads local
files; it never contacts ThermoWorks or Google.

Before running it: open ThermoWorks Health on this Mac, sign in, open each
person and scroll through their history so everything is cached, then quit it.

    python3 -I tools/export_thermoworks.py --summary          # what's cached
    python3 -I tools/export_thermoworks.py -o thermoworks.json

Standard library only.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import struct
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

PROJECT = "thermoworks-cloud-production"
DOC_PREFIX = f"projects/{PROJECT}/databases/(default)/documents/"

# --- Snappy -----------------------------------------------------------------


def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7


def snappy_decompress(buf: bytes) -> bytes:
    length, pos = _varint(buf, 0)
    out = bytearray()
    while pos < len(buf):
        tag = buf[pos]
        pos += 1
        kind = tag & 3
        if kind == 0:  # Literal.
            n = tag >> 2
            if n >= 60:
                extra = n - 59
                n = int.from_bytes(buf[pos:pos + extra], "little")
                pos += extra
            n += 1
            out += buf[pos:pos + n]
            pos += n
            continue
        if kind == 1:
            n = ((tag >> 2) & 7) + 4
            offset = ((tag >> 5) << 8) | buf[pos]
            pos += 1
        elif kind == 2:
            n = (tag >> 2) + 1
            offset = int.from_bytes(buf[pos:pos + 2], "little")
            pos += 2
        else:
            n = (tag >> 2) + 1
            offset = int.from_bytes(buf[pos:pos + 4], "little")
            pos += 4
        if offset == 0 or offset > len(out):
            raise ValueError("bad snappy copy offset")
        start = len(out) - offset
        for i in range(n):  # Copies may overlap what they produce.
            out.append(out[start + i])
    if len(out) != length:
        raise ValueError(f"snappy length mismatch: {len(out)} != {length}")
    return bytes(out)


# --- LevelDB ----------------------------------------------------------------
# Records are (user_key, sequence, is_value, value).

BLOCK = 32768


def read_log(path: str):
    data = open(path, "rb").read()
    pos, pending = 0, b""
    while pos + 7 <= len(data):
        block_left = BLOCK - (pos % BLOCK)
        if block_left < 7:
            pos += block_left
            continue
        length = int.from_bytes(data[pos + 4:pos + 6], "little")
        kind = data[pos + 6]
        chunk = data[pos + 7:pos + 7 + length]
        pos += 7 + length
        if kind == 0:  # Zero-filled padding.
            continue
        if kind == 1:
            yield from _write_batch(chunk)
        elif kind == 2:
            pending = chunk
        elif kind == 3:
            pending += chunk
        elif kind == 4:
            yield from _write_batch(pending + chunk)
            pending = b""


def _write_batch(batch: bytes):
    if len(batch) < 12:
        return
    seq = int.from_bytes(batch[:8], "little")
    count = int.from_bytes(batch[8:12], "little")
    pos = 12
    for i in range(count):
        tag = batch[pos]
        pos += 1
        klen, pos = _varint(batch, pos)
        key = batch[pos:pos + klen]
        pos += klen
        if tag == 1:
            vlen, pos = _varint(batch, pos)
            yield key, seq + i, True, batch[pos:pos + vlen]
            pos += vlen
        else:
            yield key, seq + i, False, b""


def _block(data: bytes, offset: int, size: int) -> bytes:
    raw = data[offset:offset + size]
    compression = data[offset + size]
    return snappy_decompress(raw) if compression == 1 else raw


def _block_entries(block: bytes):
    restarts = int.from_bytes(block[-4:], "little")
    end = len(block) - 4 * (restarts + 1)
    pos, key = 0, b""
    while pos < end:
        shared, pos = _varint(block, pos)
        unshared, pos = _varint(block, pos)
        vlen, pos = _varint(block, pos)
        key = key[:shared] + block[pos:pos + unshared]
        pos += unshared
        yield key, block[pos:pos + vlen]
        pos += vlen


def read_table(path: str):
    data = open(path, "rb").read()
    footer = data[-48:]
    if footer[-8:] != struct.pack("<Q", 0xDB4775248B80FB57):
        raise ValueError(f"{path} isn't a LevelDB table")
    _, pos = _varint(footer, 0)  # Metaindex offset.
    _, pos = _varint(footer, pos)  # Metaindex size.
    index_offset, pos = _varint(footer, pos)
    index_size, pos = _varint(footer, pos)
    for _, handle in _block_entries(_block(data, index_offset, index_size)):
        offset, p = _varint(handle, 0)
        size, _ = _varint(handle, p)
        for internal_key, value in _block_entries(_block(data, offset, size)):
            trailer = int.from_bytes(internal_key[-8:], "little")
            yield internal_key[:-8], trailer >> 8, (trailer & 0xFF) == 1, value


def read_leveldb(directory: str) -> dict[bytes, bytes]:
    """The live key/value pairs: newest version of each key, deletions applied."""
    latest: dict[bytes, tuple[int, bool, bytes]] = {}
    files = sorted(glob.glob(os.path.join(directory, "*.ldb")) + glob.glob(os.path.join(directory, "*.sst")))
    logs = sorted(glob.glob(os.path.join(directory, "*.log")))
    for path in files + logs:
        reader = read_log if path.endswith(".log") else read_table
        try:
            for key, seq, is_value, value in reader(path):
                if key not in latest or seq > latest[key][0]:
                    latest[key] = (seq, is_value, value)
        except Exception as exc:  # A damaged or half-written file shouldn't stop the export.
            print(f"warning: skipped {os.path.basename(path)}: {exc}", file=sys.stderr)
    return {k: v for k, (_, alive, v) in latest.items() if alive}


# --- Protocol buffers ---------------------------------------------------------


def fields(buf: bytes):
    """Yield (field number, wire type, value) from a protobuf message."""
    pos = 0
    while pos < len(buf):
        tag, pos = _varint(buf, pos)
        number, wire = tag >> 3, tag & 7
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 1:
            value, pos = buf[pos:pos + 8], pos + 8
        elif wire == 2:
            n, pos = _varint(buf, pos)
            value, pos = buf[pos:pos + n], pos + n
        elif wire == 5:
            value, pos = buf[pos:pos + 4], pos + 4
        else:
            raise ValueError(f"unsupported wire type {wire}")
        if pos > len(buf):
            raise ValueError("truncated message")
        yield number, wire, value


def _signed(n: int) -> int:
    return n - (1 << 64) if n >= 1 << 63 else n


def timestamp(buf: bytes) -> datetime:
    seconds = nanos = 0
    for number, _, value in fields(buf):
        if number == 1:
            seconds = _signed(value)
        elif number == 2:
            nanos = value
    return datetime.fromtimestamp(seconds + nanos / 1e9, timezone.utc)


def firestore_value(buf: bytes):
    """Decode a google.firestore.v1.Value."""
    for number, _, value in fields(buf):
        if number == 1:
            return bool(value)
        if number == 2:
            return _signed(value)
        if number == 3:
            return struct.unpack("<d", value)[0]
        if number == 5:
            return {"reference": value.decode()}
        if number == 6:
            return firestore_map(value, 1)
        if number == 8:
            return {"geopoint": [struct.unpack("<d", v)[0] for _, _, v in fields(value)]}
        if number == 9:
            return [firestore_value(v) for n, _, v in fields(value) if n == 1]
        if number == 10:
            return timestamp(value)
        if number == 11:
            return None
        if number == 17:
            return value.decode()
        if number == 18:
            return {"bytes": value.hex()}
    return None


def firestore_map(buf: bytes, field_number: int) -> dict:
    result = {}
    for number, _, entry in fields(buf):
        if number != field_number:
            continue
        key = val = None
        for n, _, v in fields(entry):
            if n == 1:
                key = v.decode()
            elif n == 2:
                val = firestore_value(v)
        if key is not None:
            result[key] = val
    return result


def cached_document(value: bytes):
    """Decode a firestore.client.MaybeDocument holding a document, or None."""
    try:
        for number, wire, payload in fields(value):
            if number == 2 and wire == 2:
                name, data, updated = None, {}, None
                for n, w, v in fields(payload):
                    if n == 1 and w == 2:
                        name = v.decode()
                    elif n == 4 and w == 2:
                        updated = timestamp(v)
                if name and name.startswith(DOC_PREFIX):
                    data = firestore_map(payload, 2)
                    return name[len(DOC_PREFIX):], data, updated
    except (ValueError, IndexError, UnicodeDecodeError, struct.error):
        pass
    return None


# --- Finding and exporting -------------------------------------------------------


def find_caches() -> list[str]:
    pattern = os.path.expanduser(
        f"~/Library/Containers/*/Data/Library/Application Support/firestore/*/{PROJECT}/main"
    )
    return [p for p in glob.glob(pattern) if os.path.exists(os.path.join(p, "CURRENT"))]


def load_documents(cache: str) -> dict[str, dict]:
    """Document path -> fields, keeping the most recently updated copy."""
    documents: dict[str, tuple[datetime | None, dict]] = {}
    for value in read_leveldb(cache).values():
        found = cached_document(value)
        if found is None:
            continue
        path, data, updated = found
        previous = documents.get(path)
        if previous is None or (updated and (previous[0] is None or updated > previous[0])):
            documents[path] = (updated, data)
    return {path: data for path, (_, data) in documents.items()}


def collection_of(path: str) -> str:
    """'users/U/members/M/readings/R' -> 'users/*/members/*/readings'."""
    parts = path.split("/")
    return "/".join(p if i % 2 == 0 else "*" for i, p in enumerate(parts[:-1]))


def summary(documents: dict[str, dict]) -> None:
    """Describe what's cached without printing anyone's data."""
    by_collection: dict[str, list[dict]] = defaultdict(list)
    for path, data in documents.items():
        by_collection[collection_of(path)].append(data)
    for collection, docs in sorted(by_collection.items()):
        print(f"{collection}: {len(docs)} document(s)")
        kinds: dict[str, Counter] = defaultdict(Counter)
        for data in docs:
            for key, value in data.items():
                kinds[key][type(value).__name__] += 1
        for key in sorted(kinds):
            print(f"    {key}: {', '.join(f'{t} x{n}' for t, n in kinds[key].items())}")


def to_import_file(documents: dict[str, dict]) -> dict:
    raise SystemExit("The mapping to Temp Tracker's format isn't written yet: it depends on the "
                     "layout --summary reports.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cache", help="the Firestore LevelDB directory (found automatically)")
    parser.add_argument("--summary", action="store_true", help="describe the cached data and stop")
    parser.add_argument("-o", "--output", help="write a Temp Tracker import file here")
    args = parser.parse_args()

    caches = [args.cache] if args.cache else find_caches()
    if not caches:
        sys.exit("No ThermoWorks Health cache found. Open the app on this Mac, sign in, open each "
                 "person, quit it, and try again.")
    if len(caches) > 1:
        sys.exit("Several caches found; pick one with --cache:\n  " + "\n  ".join(caches))
    documents = load_documents(caches[0])
    print(f"Read {len(documents)} cached document(s) from {caches[0]}", file=sys.stderr)
    if args.summary or not args.output:
        summary(documents)
        return
    result = to_import_file(documents)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, default=str)
    print(f"Wrote {len(result['people'])} people and {len(result['readings'])} readings to {args.output}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
