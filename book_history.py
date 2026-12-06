"""Recover book progress from the packet log of the current capture."""

import argparse
import json
import re
from pathlib import Path


EVENT_ID = ("sequence", "timestamp_ns", "direction", "message_id")
BOOK_ROUTES = {(1, 9100), (2, 9103), (2, 9104), (2, 9133), (2, 9170), (2, 9853), (2, 11025), (2, 11027)}
BOOK_RECORD = re.compile(rb'"message_id"\s*:\s*(?:9100|9103|9104|9133|9170|9853|11025|11027)\s*[,}]'
                         rb'|"kind"\s*:\s*"capture_(?:gap|error)"')
LOG_TAIL_BYTES = 8 * 1024 * 1024


def book_history(event, arguments):
    if any(event.get(key) is None for key in EVENT_ID):
        return
    identity = tuple(event[key] for key in EVENT_ID)
    cli = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    cli.add_argument("--packet-log", type=Path)
    cli.add_argument("--packet-log-dir", type=Path)
    options, _ = cli.parse_known_args(arguments)
    if options.packet_log is not None:
        candidates = (options.packet_log,)
    elif options.packet_log_dir is not None:
        candidates = sorted(options.packet_log_dir.glob("packets-*.jsonl"), reverse=True)
    else:
        return

    for path in candidates:
        matched = False
        try:
            with path.open("rb") as capture:
                offset = event_offset(capture, identity)
                if offset is None:
                    continue
                matched = True
                capture.seek(0)
                while capture.tell() < offset:
                    line = capture.readline()
                    if not line:
                        return
                    if not BOOK_RECORD.search(line):
                        continue
                    row = json.loads(line)
                    kind = row.get("kind")
                    route = (row.get("direction"), row.get("message_id"))
                    if kind in ("capture_gap", "capture_error") or (kind == "packet" and route in BOOK_ROUTES):
                        yield row
                return
        except (OSError, ValueError):
            if matched:
                yield {"kind": "capture_error"}
                return


def event_offset(capture, identity):
    size = capture.seek(0, 2)
    if size > LOG_TAIL_BYTES:
        capture.seek(size - LOG_TAIL_BYTES - 1)
        if capture.read(1) != b"\n":
            capture.readline()
    else:
        capture.seek(0)
    sequence = str(identity[0]).encode("ascii")
    while line := capture.readline():
        if sequence not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if tuple(row.get(key) for key in EVENT_ID) == identity:
            return capture.tell() - len(line)
    return None
