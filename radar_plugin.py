"""Radar's model lifecycle and map snapshots."""

import sys

from .book_history import book_history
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
        self._book_history_pending = live
        self.refresh()

    def restore(self, previous):
        if self.model.STATE_VERSION == previous.model.STATE_VERSION:
            self.model.__dict__.update({key: value for key, value in vars(previous.model).items()
                                        if key not in ("_catalog_path", "_encounter_locations", "_text", "_species")})
        else:
            self.model._play_completion.update(previous.model._play_completion)
            self.model._started_playables.update(previous.model._started_playables)
            self.model._playable_full_sync = previous.model._playable_full_sync
        self.refresh()

    def dispatch(self, event):
        recovered = False
        if self._book_history_pending and event.get("kind") == "packet":
            self._book_history_pending = False
            recovered = self.model.restore_book_progress(book_history(event, sys.argv[1:]))
        if self.model.consume(event) or recovered:
            self.refresh()

    def refresh(self):
        self.view(self.model.snapshot(self.status), replace=True)

    def finish(self):
        self.status = "Input complete"
        self.refresh()
