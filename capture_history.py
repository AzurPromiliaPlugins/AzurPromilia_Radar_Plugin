"""Recover progress from the current capture when Radar is opened late."""

import argparse
import json
import os
import re
from pathlib import Path

from google.protobuf.json_format import MessageToDict
from google.protobuf.message import DecodeError
from hook_source import INPUT_LOSS, RECORD, replay_frames
from packet_parser import PacketParser

EVENT_ID = ("sequence", "timestamp_ns", "direction", "message_id")
PROGRESS_ROUTES = {(1, 9100), (2, 9103), (2, 9104), (2, 9133), (2, 9170), (2, 9190),
                   (2, 9853), (2, 11025), (2, 11027), (2, 11052), (1, 11073)}
GAPS = {"capture_gap", "capture_error"}
PROGRESS_IDS = b"|".join(str(number).encode("ascii") for _, number in sorted(PROGRESS_ROUTES))
PROGRESS_RECORD = re.compile(rb'"message_id"\s*:\s*(?:' + PROGRESS_IDS +
                             rb')\s*[,}]|"kind"\s*:\s*"capture_(?:gap|error)"')
LOG_TAIL_BYTES = 8 * 1024 * 1024


def is_progress_event(event):
    kind = event["kind"]
    route = (event.get("direction"), event.get("message_id"))
    return kind in GAPS or route in PROGRESS_ROUTES


class CaptureHistory:
    def __init__(self, arguments):
        cli = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
        cli.add_argument("--packet-log", type=Path)
        cli.add_argument("--packet-log-dir", type=Path)
        cli.add_argument("--diagnostic-capture-dir", type=Path)
        cli.add_argument("--protocol-dir", type=Path)
        options, _ = cli.parse_known_args(arguments)
        self.directory = options.packet_log_dir or options.diagnostic_capture_dir
        self.packet_log = options.packet_log
        self.protocol_dir = options.protocol_dir
        self.diagnostic_first = options.diagnostic_capture_dir is not None
        configured = os.environ.get("AZUR_PACKET_LOG")
        self.current_log = Path(configured) if configured else None
        self.available = (self.directory is not None or self.packet_log is not None
                          or self.current_log is not None)
        self._unmatched_sizes = {}

    def latest(self):
        """Events already written by the parser's current packet log."""
        if self.current_log is None:
            return []
        try:
            if self.current_log.stat().st_size == 0:
                return []
            with self.current_log.open("rb") as capture:
                return read_events(capture)
        except OSError:
            return []

    def before(self, event):
        identity = tuple(event.get(key) for key in EVENT_ID)
        if any(value is None for value in identity):
            return None
        if self.packet_log is not None:
            logs = (self.packet_log,)
        elif self.directory is not None:
            logs = sorted(self.directory.glob("packets-*.jsonl"), reverse=True)
        else:
            return None
        diagnostics = ()
        if self.directory is not None:
            diagnostics = sorted(self.directory.glob("diagnostic-*.capture"), reverse=True)
        sources = ((logs, read_packet_log), (diagnostics, self._read_diagnostic))
        if self.diagnostic_first:
            sources = sources[::-1]
        for paths, read in sources:
            for path in paths:
                result = self._read(path, read, identity)
                if result is not None:
                    return result
        return None

    def _read(self, path, read, identity):
        try:
            size = path.stat().st_size
        except OSError:
            return None
        try:
            if not size or size == self._unmatched_sizes.get(path):
                return None
            with path.open("rb") as capture:
                events = read(capture, identity)
        except (OSError, ValueError, EOFError):
            events = None
        if events is None:
            self._unmatched_sizes[path] = size
        return events

    def _read_diagnostic(self, capture, identity):
        _, timestamp, direction, message_id = identity
        timestamp = int(timestamp)
        # Diagnostic files can renumber the sequence when recording starts mid-session.
        for frame in replay_frames(capture):
            if (frame.timestamp_ns, frame.direction, frame.message_id) == (timestamp, direction, message_id):
                end = capture.tell()
                capture.seek(0)
                return list(diagnostic_progress(capture, end, PacketParser(self.protocol_dir)))
            if frame.timestamp_ns > timestamp:
                break
        return None


def read_packet_log(capture, identity):
    offset = event_offset(capture, identity)
    if offset is None:
        return None
    capture.seek(0)
    events = []
    while capture.tell() < offset:
        line = capture.readline()
        if not PROGRESS_RECORD.search(line):
            continue
        row = json.loads(line)
        if is_progress_event(row):
            events.append(row)
    return events


def read_events(capture):
    events = []
    for line in capture:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("kind") in ("packet", "untyped_packet", "packet_error",
                               "capture_gap", "capture_error"):
            events.append(row)
    return events


def diagnostic_progress(capture, end, parser):
    for frame in replay_frames(capture):
        if capture.tell() >= end:
            return
        if frame.kind == INPUT_LOSS:
            yield {"kind": "capture_error"}
            continue
        if frame.dropped:
            yield {"kind": "capture_gap", "sequence": frame.sequence, "dropped": frame.dropped}
        if frame.kind != RECORD or (frame.direction, frame.message_id) not in PROGRESS_ROUTES:
            continue
        metadata = {"direction": frame.direction, "message_id": frame.message_id,
                    "timestamp_ns": str(frame.timestamp_ns), "sequence": frame.sequence}
        try:
            message = parser.parse(frame)
        except DecodeError:
            yield {"kind": "packet_error", **metadata}
        else:
            if message is not None:
                yield {"kind": "packet", **metadata, "type": message.DESCRIPTOR.full_name,
                       "fields": MessageToDict(message, preserving_proto_field_name=True)}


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
