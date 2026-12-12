"""Radar's model lifecycle and map snapshots."""

import sys
from itertools import chain
from time import monotonic

from .capture_history import CaptureHistory, is_progress_event
from .local_text import language, translator
from .puzzle_tracker import Radar


class Plugin:
    packet_routes = Radar.PACKET_ROUTES | {(1, 9199)}
    retain_on_unload = True

    def __init__(self, live, resources, emit, view):
        locale = language()
        self.model = Radar(resources["puzzle-catalog.json"], resources["encounter-locations.json"],
                           translator(resources.get("interface.tsv"), locale), resources["kibo-catalog.json"], locale)
        self.status = "Live capture" if live else "Reading replay"
        self.view = view
        history = CaptureHistory(sys.argv[1:]) if live else None
        self._history = history if history is not None and history.available else None
        self._history_anchor = None
        self._history_updates = []
        self._history_retry_at = 0
        self._next_view = 0
        self.refresh()
        if self._history is not None:
            # A plugin loaded into an already running capture must not wait for
            # another packet to learn the current map, player, books or eggs.
            events = self._history.latest()
            if events:
                for event in events:
                    self.model.consume(event)
                self._history = None
                self._history_updates.clear()
                self.refresh()

    def restore(self, previous):
        if self.model.STATE_VERSION == previous.model.STATE_VERSION:
            self.model.__dict__.update({key: value for key, value in vars(previous.model).items()
                                        if key not in ("_catalog_path", "_encounter_locations", "_text", "_locale", "_species")})
        else:
            self.model._play_completion.update(previous.model._play_completion)
            self.model._started_playables.update(previous.model._started_playables)
            self.model._playable_full_sync = previous.model._playable_full_sync
        self.refresh()

    def dispatch(self, event):
        recovered = self._recover_progress(event)
        changed = self.model.consume(event)
        now = monotonic()
        # Even when consume reports no change, keep the window fed. This recovers
        # from snapshots sent before the plugin window started reading its feed.
        if changed or recovered or now >= self._next_view:
            self._next_view = now + 0.1
            self.refresh()

    def _recover_progress(self, event):
        if self._history is None:
            return False
        now = monotonic()
        if event["kind"] == "packet":
            if self._history_anchor is None:
                self._history_anchor = event
            if now >= self._history_retry_at:
                prefix = self._history.before(self._history_anchor)
                if prefix is not None:
                    self._history = None
                    self._history_anchor = None
                    updates, self._history_updates = self._history_updates, []
                    return self.model.restore_capture_progress(chain(prefix, updates))
                # The diagnostic writer can still have the anchor packet buffered.
                self._history_retry_at = now + 1
        if self._history_anchor is not None and is_progress_event(event):
            self._history_updates.append(event)
            if len(self._history_updates) >= 1024:
                # Keep the newest events; the live model already has the older ones.
                del self._history_updates[:512]
        return False

    def refresh(self):
        self.view(self.model.snapshot(self.status), replace=True)

    def finish(self):
        self.status = "Input complete"
        self.refresh()
