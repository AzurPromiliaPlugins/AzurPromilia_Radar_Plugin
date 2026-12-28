"""Track Kibos, eggs, and points of interest on the current map."""

import json
from collections import Counter
from functools import lru_cache
from math import hypot

if __package__:
    from .kibo_catalog import KiboCatalog
    from .kibo_tracker import PACKET_IDS, SPECIAL_TYPES, KiboTracker, as_int, coordinate, position
    from .playable_progress import apply_playable_sync
else:
    from kibo_catalog import KiboCatalog
    from kibo_tracker import PACKET_IDS, SPECIAL_TYPES, KiboTracker, as_int, coordinate, position
    from playable_progress import apply_playable_sync


TELEPORT_GATE_PLAY_TYPE = 4
HOME_MAP_ID = 200
# Silver coffer spawners for New Sprout Valley and Fulis.
DAILY_COFFER_SPAWNERS = {50060, 50061, 50062}
APPEAR_ROUTES = {(2, 11063), (2, 11064), (2, 11065), (2, 11066), (2, 11149)}
PLAYABLE_SYNC = (2, 9400)
BOOK_TASK_SYNC = (2, 9853)
BOOK_COLLECTION_SYNC = (2, 11025)
BOOK_READ = (2, 11027)
ECOLOGY_SYNC = (2, 9190)
DYNAMIC_SYNC = {(2, 9198), (2, 9200)}
PUZZLE_ROUTES = {(2, code) for code in (9133, 9139, 9170, 11075)} | DYNAMIC_SYNC | {
    PLAYABLE_SYNC, BOOK_TASK_SYNC, BOOK_COLLECTION_SYNC, BOOK_READ, ECOLOGY_SYNC,
}
TRACKED_ROUTES = PACKET_IDS | PUZZLE_ROUTES
RARE_KIBOS = {500220, 500313}  # 星云伊欧, 绒心布里尼
CHEST_MONSTER = 500602  # 宝箱怪
CHEST_MONSTER_SPAWNER = 50022
KIBO_TRAITS = {
    1: ("Alternate color",),
    2: ("Shiny",),
    3: ("Alternate color", "Shiny"),
    4: ("Star-color",),
    5: ("Star-color", "Shiny"),
}
KIBO_PUZZLE_SUBCATEGORIES = {"creature_puzzle", "spirit_puzzle"}
LABELS = {
    "astraxiom": "Astraxiom",
    "chest": "Treasure chest",
    "daily_coffer": "Daily treasure chest",
    "kibo_egg": "Kibo egg",
    "book": "Book",
    "challenge": "Exploration challenge",
    "mount_challenge": "Mount trial",
    "kibo_puzzle": "Kibo puzzle",
    "wumi": "Wumi puzzle",
    "repair": "Repair puzzle",
    "mechanism": "Puzzle mechanism",
    "puzzle": "World puzzle",
    "encounter": "Puzzle encounter",
    "unknown": "Unsolved object",
}

# Client playable.type values. Names describe the objects or music linked to
# those plays in the pinned client tables. Other values retain the flag icon.
CHALLENGE_MARKERS = {
    1: ("Rune challenge", "mechanism"),
    3: ("Combat challenge", "encounter"),
    5: ("Kibo transformation", "kibo_transform"),
    6: ("Windbell challenge", "windbell"),
    8: ("Ruin mechanism challenge", "mechanism"),
    9: ("Torch challenge", "torch"),
    11: ("Guide plant challenge", "guide_plant"),
    12: ("Combat chest challenge", "combat_coffer"),
    13: ("Push-box puzzle", "push_box"),
    14: ("Dragon altar challenge", "altar"),
    15: ("Ruin brick puzzle", "puzzle"),
    16: ("Tower stacking challenge", "tower_stacking"),
    17: ("Sacred chest timing challenge", "coffer_timing"),
    18: ("Singing spirit challenge", "pneuma_song"),
    19: ("Barrel bowling challenge", "bowling"),
    21: ("Wumi picture puzzle", "wumi_picture"),
    22: ("Photography spot", "photography"),
    23: ("Scarecrow battle", "scarecrow"),
    24: ("Whack-a-mole challenge", "whack_a_mole"),
    26: ("Kibo transformation", "kibo_transform"),
    27: ("Tracking challenge", "tracking"),
    28: ("Kibo rescue challenge", "kibo_rescue"),
    29: ("Stronghold battle", "stronghold"),
    31: ("Wumi challenge", "wumi"),
    39: ("Ruin mechanism challenge", "mechanism"),
    41: ("Sheepuff transformation", "kibo_transform"),
}

CHALLENGE_VARIANTS = {
    "combat": ("Combat challenge", "encounter"),
    "tower_stacking": CHALLENGE_MARKERS[16],
    "sozanka_ladder": ("Sozanka's Ladder", "tower_stacking"),
    "kibo_herding": ("Dulu Run", "kibo_herding"),
    "ruin_combat": ("Ruin combat trial", "encounter"),
    "ruin_push_box": ("Ruin push-box puzzle", "push_box"),
    "ruin_torch": ("Ruin torch puzzle", "torch"),
    "ruin_rotation": ("Ruin rotation puzzle", "ruin_rotation"),
}


@lru_cache(maxsize=4)
def load_catalog(path):
    if isinstance(path, bytes):
        raw = json.loads(path)
    elif path.is_file():
        raw = json.loads(path.read_text(encoding="utf-8"))
    else:
        return {}, frozenset(), {}, {}
    maps = {int(map_id): {int(key): item for key, item in entries.items()}
            for map_id, entries in raw["maps"].items()}
    egg_names = {int(key): names for key, names in raw.get("egg_names", {}).items()}
    ecology_eggs = {int(key): entry for key, entry in raw.get("ecology_eggs", {}).items()}
    return maps, frozenset(raw.get("egg_spawners", ())), egg_names, ecology_eggs


class Radar(KiboTracker):
    STATE_VERSION = 5
    TRACK_PEERS = False
    PACKET_ROUTES = frozenset(TRACKED_ROUTES)

    def __init__(self, catalog_path, encounter_catalog=None, translate=None, kibo_catalog=None, locale="en"):
        self._catalog_path = catalog_path
        self._text = translate if translate is not None else str
        self._locale = locale
        self._species = KiboCatalog(kibo_catalog, locale)
        load_catalog(catalog_path)
        self._encounter_locations = load_catalog(encounter_catalog)[0] if encounter_catalog is not None else {}
        self._play_completion = {}
        self._started_playables = set()
        self._playable_full_sync = False
        self._completed_by_map = {}
        self._encounters_by_map = {}
        self._encounter_worlds = {}
        self._read_books = set()
        self._book_task_states = {}
        self._collected_books_by_map = {}
        self._book_maps_synced = set()
        self._ecology_groups = {}
        self._ecology_egg_steps = {}
        self._capture_second = 0
        super().__init__()

    @property
    def _catalog(self):
        # Each loaded model reads its catalog independently of the restored capture state.
        return load_catalog(self._catalog_path)[0]

    @property
    def _egg_spawners(self):
        return load_catalog(self._catalog_path)[1]

    def _group_anchor(self, obj_id):
        point = self._object_state.get(obj_id, {}).get("position")
        if point is not None:
            return point
        return self._encounter_locations.get(self.map_id, {}).get(obj_id)

    def _unit_position(self, key):
        point = super()._unit_position(key)
        if point is None or key[0] != "object":
            return point
        # A relocated encounter can still send its template position in 11064.
        # Packet coordinates are rounded to whole centimetres.
        spawn = self._object_state.get(key[1], {}).get("position")
        template = self._encounter_locations.get(self.map_id, {}).get(key[1])
        if (spawn is not None and template is not None
                and all(abs(a - b) <= 1 for a, b in zip(point, template))):
            return spawn
        return point

    def _remember_encounters(self):
        fixed_groups = self._encounter_locations.get(self.map_id, {})
        special = {
            key: ((self._unit_position(key)
                  or self._last_seen_kibos.get(key) or self._marks.get((self.map_id, key))
                  or point or self._group_anchor(key[1])), self._kibo_details(key))
            for key, point in self._group_kibos.items()
            if key[0] == "object" and key[1] in fixed_groups and key not in self._retired_keys
        }
        rare = {}
        for obj_id, roster in self._ordinary_rosters.items():
            for index, pet in roster.items():
                key = ("object", obj_id, index)
                if pet in RARE_KIBOS and key not in self._retired_keys and key not in special:
                    state = self._object_state.get(obj_id, {})
                    rare[obj_id, index] = pet, self._group_anchor(obj_id), state.get("next_time")
        self._encounters_by_map[self.map_id, self._active_world] = special, rare

    def _restore_encounters(self):
        self._active_world = self._encounter_worlds.get(self.map_id)
        special, rare = self._encounters_by_map.get((self.map_id, self._active_world), ({}, {}))
        self._restored_kibo_details = {}
        for key, (point, details) in special.items():
            self._group_kibos[key] = None
            self._last_seen_kibos[key] = point
            self._restored_kibo_details[key] = details
        for (obj_id, index), (pet, point, expiry) in rare.items():
            if expiry and expiry <= self._capture_second:
                continue
            self._ordinary_rosters.setdefault(obj_id, {})[index] = pet
            self._object_state.setdefault(obj_id, {}).update(position=point, next_time=expiry, active=True)

    def restore_capture_progress(self, events):
        history = Radar(self._catalog_path)
        for event in events:
            history.consume(event)
        self._read_books.update(history._read_books)
        self._book_task_states.update(history._book_task_states)
        recovered = bool(history._read_books or history._book_task_states)
        for map_id in history._book_maps_synced | history._collected_books_by_map.keys():
            identity = history._encounter_worlds.get(map_id)
            current_identity = self._encounter_worlds.get(map_id)
            if identity is not None and current_identity not in (None, identity):
                continue
            if identity is not None:
                self._encounter_worlds.setdefault(map_id, identity)
            if map_id in history._book_maps_synced:
                self._book_maps_synced.add(map_id)
            self._collected_books_by_map.setdefault(map_id, set()).update(history._collected_books_by_map.get(map_id, ()))
            recovered = True
        if history._ecology_groups or history._ecology_egg_steps:
            self._ecology_groups = history._ecology_groups
            self._ecology_egg_steps = history._ecology_egg_steps
            recovered = True
        pending = self._pending_map
        if (self.player is None and history.player is not None
                and self.map_id in (None, history.map_id)
                and self.player_id in (None, history.player_id)
                and (pending is None or pending == history.map_id)):
            self.map_id = history.map_id
            self.player_id = history.player_id
            self.player = history.player
            self.control = history.control
            self._control_confirmed = history._control_confirmed
            self._player_time = history._player_time
            self._pending_map = history._pending_map
            self._departed_map = history._departed_map
            self._entered = history._entered
            recovered = True
        return recovered

    def _remember_completed_objects(self):
        catalog = self._catalog.get(self.map_id, {})
        linked_objects = {entry["completion_object"] for entry in catalog.values() if "completion_object" in entry}
        completion_objects = catalog.keys() | linked_objects
        self._completed_by_map[self.map_id] = {
            key for key, state in self._object_state.items()
            if key in completion_objects and state.get("complete") is True and not state.get("next_time")
            and not state.get("refresh_category") and catalog.get(key, {}).get("category") != "kibo_egg"
        }

    def _reset_world(self, map_id):
        if map_id is not None and self.map_id is not None:
            self._remember_encounters()
            if self._active_world == self._encounter_worlds.get(self.map_id):
                self._remember_completed_objects()
        super()._reset_world(map_id)
        self._kibo_sightings = {}
        self._ordinary_rosters = {}
        # Carry forward clears. The new visit supplies visibility and positions.
        self._object_state = {key: {"complete": True} for key in self._completed_by_map.get(map_id, ())}
        self._puzzle_agents = {}
        self._egg_search_pending = False
        self._restore_encounters()

    def consume(self, event):
        route = (event.get("direction"), event.get("message_id"))
        kind = event["kind"]
        if kind in ("capture_gap", "capture_error"):
            # The host emits an unsequenced zero-drop gap when an unloaded plugin loses routes.
            subscription_gap = kind == "capture_gap" and event.get("dropped") == 0 and "sequence" not in event
            current_map = self.map_id
            if subscription_gap and current_map is not None:
                self._remember_encounters()
                self._remember_completed_objects()
            self._play_completion.clear()
            self._started_playables.clear()
            self._playable_full_sync = False
            self._ecology_groups.clear()
            self._ecology_egg_steps.clear()
            if not subscription_gap:
                self._completed_by_map.clear()
                self._encounters_by_map.clear()
                self._encounter_worlds.clear()
                self._read_books.clear()
                self._book_task_states.clear()
                self._collected_books_by_map.clear()
                self._book_maps_synced.clear()
            changed = super().consume(event)
            if subscription_gap:
                self.map_id = current_map
                self._object_state = {key: {"complete": True} for key in self._completed_by_map.get(current_map, ())}
                self._restore_encounters()
            return changed
        if route not in TRACKED_ROUTES:
            return False
        if kind in ("packet_error", "untyped_packet"):
            if route == PLAYABLE_SYNC:
                self._play_completion.clear()
                self._started_playables.clear()
                self._playable_full_sync = False
            elif route == ECOLOGY_SYNC:
                self._ecology_groups.clear()
                self._ecology_egg_steps.clear()
            self.incomplete = True
            return True
        if kind != "packet":
            return False

        prior_second = self._capture_second
        timestamp_ns = as_int(event.get("timestamp_ns"))
        if timestamp_ns is not None:
            self._capture_second = max(self._capture_second, timestamp_ns // 1_000_000_000)
        message_type = event["type"].rsplit(".", 1)[-1]
        fields = event["fields"]
        if route == ECOLOGY_SYNC:
            return self._read_ecology_eggs(fields)
        if route == BOOK_READ:
            self._read_books.update(book_id for book_id in fields.get("book_id", ()) if book_id)
            return True
        if route == BOOK_COLLECTION_SYNC:
            # Both unread and read handbook rows represent books already acquired.
            self._read_books.update(book["book_id"] for book in fields.get("infos", ()) if book.get("book_id"))
            return True
        if route == BOOK_TASK_SYNC:
            for task in fields.get("task_records", ()):
                if task.get("task_id"):
                    self._book_task_states[task["task_id"]] = task.get("count", 0) > 0
            for task_id in fields.get("del_task_records", ()):
                self._book_task_states[task_id] = False
            return True
        if message_type == "PlayableSync":
            # Older parsers seed completion without a capture-coverage flag or start history.
            if "playable_full_sync" in event:
                self._playable_full_sync = event["playable_full_sync"]
            elif "timestamp_ns" in event:
                self._playable_full_sync |= bool(fields.get("all_sync"))
            if "playable_full_sync" in event or "timestamp_ns" in event:
                if fields.get("all_sync"):
                    self._started_playables.clear()
                self._started_playables.update(play["play_id"] for play in fields.get("plays", ())
                                              if play.get("play_id") and play.get("status") == 1)
            apply_playable_sync(self._play_completion, fields)
            return True
        if route in PACKET_IDS:
            if route in APPEAR_ROUTES and (self.map_id is None or self._pending_map is not None):
                return False
            changed = super().consume(event)
            if message_type == "CSEnterWorldMap":
                self._egg_search_pending = False
            elif message_type == "CSWorldObjSearchReq":
                self._egg_search_pending = (self.map_id is not None and self._pending_map is None
                                            and fields.get("search_type") in (1, 3))
            elif message_type == "SCWorldObjSearchRsp":
                pending = self._egg_search_pending
                self._egg_search_pending = False
                if pending and self._pending_map is None:
                    changed |= self._read_egg_search(fields)
            return changed or message_type == "CSEnterWorldMap" or (
                prior_second < self._capture_second and any(
                    state.get("refresh_category") and state.get("active") is True
                    and prior_second < (state.get("next_time") or 0) <= self._capture_second
                    for state in self._object_state.values()
                )
            )
        if self.map_id is None or self._pending_map is not None:
            return False
        if route in DYNAMIC_SYNC:
            if as_int(fields.get("map_id")) != self.map_id:
                return False
            mimics = []
            for obj in fields.get("objs", ()):
                dynamic = obj.get("expand_data", {}).get("dynamic_obj", {})
                if (dynamic.get("spawner_id") == CHEST_MONSTER_SPAWNER
                        or self._object_state.get(obj.get("obj_id"), {}).get("dynamic_battle_group")):
                    mimics.append(obj)
                else:
                    self._read_object(obj)
            if mimics:
                # Dynamic sync can precede the world roster. Use the same slot and retirement rules.
                self._world({"objs": mimics}, {})
        elif message_type == "SCWorldMapObjInteract":
            for interaction in fields.get("objs", ()):
                self._read_object(interaction.get("obj", {}))
        elif message_type == "SCWorldMapCommonRepair":
            self._read_object(fields.get("obj", {}))
        elif message_type == "SCClientQueryObjInfo":
            for item in fields.get("data_list", ()):
                key, state = as_int(item.get("obj_id")), item.get("state")
                if key and state in (1, 2, "QueryObjState_UnComplete", "QueryObjState_Complete"):
                    self._read_object({"obj_id": key, "complete": state in (2, "QueryObjState_Complete")})
        elif message_type == "SCFindUnCompletedWorldObj":
            key = as_int(fields.get("obj_id"))
            if key:
                self._object_state.setdefault(key, {}).update(complete=False, active=True, found=True)
        else:
            return False
        return True

    def _world(self, world, notification):
        map_id = as_int(notification.get("map_id")) or as_int(world.get("map_id"))
        entrant = as_int(notification.get("player_id"))
        creator = as_int(notification.get("creator_id")) or as_int(world.get("creator_id"))
        if (notification.get("cmd") == 256 and map_id and creator and entrant
                and self.player_id in (None, entrant) and as_int(world.get("map_id")) in (None, map_id)):
            identity = (creator, as_int(notification.get("area_line")) or 0)
            previous = self._encounter_worlds.get(map_id, identity)
            self._encounter_worlds[map_id] = identity
            if identity != previous:
                self._completed_by_map.pop(map_id, None)
                self._collected_books_by_map.pop(map_id, None)
                self._book_maps_synced.discard(map_id)
                if map_id == self.map_id:
                    self._enter_map(map_id)
                # Only the player's solo world can be revisited with a partial roster.
                if previous != (entrant, 0):
                    self._encounters_by_map.pop((map_id, previous), None)
        if not super()._world(world, notification):
            return False
        self._active_world = self._encounter_worlds.get(self.map_id)
        if notification.get("cmd") == 5 and "objs" in world:
            # The world reset supplies collected books beyond the local area.
            self._book_maps_synced.add(self.map_id)
        for obj in world.get("objs", ()):
            self._read_object(obj)
            self._read_ordinary_roster(obj)
        for removed in world.get("del_objs", ()):
            key = as_int(removed)
            if key:
                state = self._object_state.setdefault(key, {})
                state["active"] = False
                state.pop("random_encounter", None)
                state.pop("dynamic_battle_group", None)
                self._ordinary_rosters.pop(key, None)
        if (self.map_id == HOME_MAP_ID and notification.get("cmd") == 256 and self.player_id
                and as_int(notification.get("player_id")) == self.player_id
                and as_int(notification.get("creator_id")) == self.player_id):
            self._read_home_puzzles(world.get("objs", ()))
        return True

    def _read_ordinary_roster(self, obj):
        obj_id = as_int(obj.get("obj_id"))
        state = self._object_state.get(obj_id, {})
        if (state.get("active") is not True or obj.get("complete") is True
                or (state.get("complete") is True and obj.get("active") is not True)):
            self._ordinary_rosters.pop(obj_id, None)
            return
        expanded = obj.get("expand_data", {})
        fixed_group = expanded.get("battle_group")
        group = fixed_group or expanded.get("random_battle_group", {})
        if "world_indexes" not in group:
            return
        fixed_pets = self._species.fixed_wild_pets(self.map_id, obj_id) if fixed_group else {}
        members = {index: monster for member_object, index, monster in self._battle_group_members(obj_id, group)
                   if member_object == obj_id}
        special_index = group.get("special_index", 0) if group.get("special_type") in SPECIAL_TYPES else None
        roster = {}
        for index in group["world_indexes"]:
            monster = members.get(index, {})
            if index == special_index or monster.get("hp") == 0 or monster.get("special") in SPECIAL_TYPES:
                continue
            enemy, pack = monster.get("id"), monster.get("enemy_pack")
            reported_pet = self._species.species(enemy, pack)
            if pack:
                pet = reported_pet if pack in self._species.wild_packs else None
            else:
                # A fixed template describes the species. The server's active index proves the slot is present.
                pet = fixed_pets.get(index)
                if fixed_group and (encounter := state.get("dynamic_battle_group")):
                    pet = self._species.random_species(encounter[0], index)
                elif not fixed_group and (encounter := state.get("random_encounter")):
                    selected = self._species.random_species(encounter[0], index)
                    if selected in RARE_KIBOS:
                        pet = selected
                if enemy and reported_pet != pet:
                    continue
            if pet:
                roster[index] = pet
        if roster:
            self._ordinary_rosters[obj_id] = roster
        else:
            self._ordinary_rosters.pop(obj_id, None)

    def _read_home_puzzles(self, objects):
        # The owner's home entry lists saved clears. A puzzle at its catalog
        # default is omitted, and a reported sibling proves the shared quest step.
        puzzles = {key: item["home_puzzle_gate"] for key, item in self._catalog.get(HOME_MAP_ID, {}).items()
                   if "home_puzzle_gate" in item}
        unlocked = {puzzles[key] for obj in objects if (key := as_int(obj.get("obj_id"))) in puzzles
                    and (obj.get("active") is True or obj.get("complete") is True)}
        for key, gate in puzzles.items():
            if gate in unlocked:
                self._object_state.setdefault(key, {"active": True})

    def _read_ecology_eggs(self, fields):
        catalog = load_catalog(self._catalog_path)[3]
        previous_groups = self._ecology_groups.copy()
        previous_steps = self._ecology_egg_steps.copy()
        deleted_groups = set(fields.get("del_group", ()))
        if deleted_groups:
            for key in previous_groups:
                if key[1] in deleted_groups:
                    self._ecology_groups.pop(key)
            for key, egg in catalog.items():
                if egg["group_id"] in deleted_groups:
                    self._ecology_egg_steps.pop(key, None)
        for group in fields.get("group_data", ()):
            group_key = group.get("map_id"), group.get("group_id")
            previous_expiry = self._ecology_groups.get(group_key, (0, ()))[0]
            expiry = group.get("next_time", previous_expiry)
            if previous_expiry and expiry != previous_expiry:
                for key, egg in catalog.items():
                    if (egg["map_id"], egg["group_id"]) == group_key:
                        self._ecology_egg_steps.pop(key, None)
            self._ecology_groups[group_key] = expiry, frozenset(group.get("id_list", ()))
        for key in fields.get("del_event", ()):
            if key in catalog:
                self._ecology_egg_steps[key] = None
        for event in fields.get("event_data", ()):
            key = event.get("id")
            egg = catalog.get(key)
            if egg is None:
                continue
            if event.get("template_id", egg["template_id"]) != egg["template_id"] or event.get("status"):
                self._ecology_egg_steps[key] = None
            elif "step" in event or "status" in event or key not in self._ecology_egg_steps:
                self._ecology_egg_steps[key] = event.get("step", 0)
        return previous_groups != self._ecology_groups or previous_steps != self._ecology_egg_steps

    def _ecology_egg_markers(self):
        if self.player is None:
            return
        catalog = load_catalog(self._catalog_path)[3]
        for key, egg in catalog.items():
            if egg["map_id"] != self.map_id:
                continue
            group = self._ecology_groups.get((egg["map_id"], egg["group_id"]))
            if group is not None:
                expiry, active = group
                if key not in active or (expiry and self._capture_second >= expiry):
                    continue
            elif key not in self._ecology_egg_steps:
                continue
            if self._ecology_egg_steps.get(key, 0) is None:
                continue
            names = egg["names"]
            label = names.get(self._locale) or names["zh-CN"]
            point = egg["position"]
            yield dict(coordinate(label, point), category="kibo_egg", markerId=f"ecology-egg:{key}",
                       distance=self._distance(point), unverified=False)

    def _read_egg_search(self, fields):
        changed = False
        for result in fields.get("results", ()):
            if result.get("search_type") != 1:
                continue
            key = as_int(result.get("obj_id"))
            point = position(result.get("pos"))
            if not key or point is None:
                continue
            state = self._object_state.setdefault(key, {})
            refresh = state.get("next_time") or 0
            # A reply to a search made before pickup can arrive after the pickup.
            if (state.get("complete") or state.get("active") is False) and (not refresh or refresh > self._capture_second):
                continue
            if refresh and self._capture_second >= refresh:
                state.pop("next_time", None)
                state.pop("egg_spawner", None)
            state.update(refresh_category="kibo_egg", position=point, active=True, complete=False)
            changed = True
        return changed

    def _read_object(self, obj):
        key = as_int(obj.get("obj_id"))
        if not key:
            return
        state = self._object_state.setdefault(key, {})
        expanded = obj.get("expand_data", {})
        dynamic = expanded.get("dynamic_obj", {})
        selected = expanded.get("random_battle_group", {}).get("random_groups")
        # World-refresh monsters use battle_group even when the roster is
        # selected dynamically. expand_id identifies it before monster IDs arrive.
        if obj.get("active") is False or obj.get("complete") is True or "random_battle_group" in expanded:
            state.pop("dynamic_battle_group", None)
        elif "spawner_id" in dynamic or "expand_id" in dynamic:
            state.pop("dynamic_battle_group", None)
            if dynamic.get("spawner_id") == CHEST_MONSTER_SPAWNER and dynamic.get("expand_id"):
                state["dynamic_battle_group"] = dynamic["expand_id"], obj.get("time")
        elif (previous := state.get("dynamic_battle_group")) and "time" in obj and obj["time"] != previous[1]:
            state.pop("dynamic_battle_group", None)
        if obj.get("active") is False or obj.get("complete") is True:
            state.pop("random_encounter", None)
        elif selected is not None:
            state.pop("random_encounter", None)
            # A single concrete group describes the server's chosen roster.
            if (len(selected) == 1 and selected[0].get("type", 0) == 0
                    and (group_id := selected[0].get("group_id"))):
                state["random_encounter"] = group_id, obj.get("time")
        elif (previous := state.get("random_encounter")) and "time" in obj and obj["time"] != previous[1]:
            state.pop("random_encounter", None)
        if "spawner_id" in dynamic:
            spawner_id = as_int(dynamic["spawner_id"])
            if spawner_id in self._egg_spawners:
                state["refresh_category"] = "kibo_egg"
                state["egg_spawner"] = spawner_id
            elif (dynamic.get("source_type") in (3, "DOST_WORLD_REFRESH")
                  and spawner_id in DAILY_COFFER_SPAWNERS):
                state["refresh_category"] = "daily_coffer"
            else:
                state.pop("refresh_category", None)
            if spawner_id not in self._egg_spawners:
                state.pop("egg_spawner", None)
        placement = self._catalog.get(self.map_id, {}).get(key, {})
        is_egg = state.get("refresh_category") == "kibo_egg" or placement.get("category") == "kibo_egg"
        if is_egg:
            state["refresh_category"] = "kibo_egg"
        point = position(obj.get("pos"))
        if point is not None:
            state["position"] = point
        if "active" in obj:
            state["active"] = obj["active"]
        if "complete" in obj:
            state["complete"] = obj["complete"]
            if book_id := placement.get("book_id"):
                collected = self._collected_books_by_map.setdefault(self.map_id, set())
                if obj["complete"]:
                    collected.add(book_id)
                else:
                    collected.discard(book_id)
        elif state.get("refresh_category") and obj.get("active") is True:
            # Refresh snapshots represent available objects by sending active alone.
            state["complete"] = False
        if "next_time" in obj:
            state["next_time"] = as_int(obj["next_time"])
        elif is_egg and obj.get("active") is True:
            state.pop("next_time", None)

    def _appear(self, fields):
        super()._appear(fields)
        obj = fields.get("obj", {})
        if obj.get("obj_type") in (3, "FO_Monster"):
            for item in obj.get("obj_data", ()):
                battle = item.get("cli_battle_data", {})
                unit = as_int(battle.get("unit_id"))
                key = self._keys_by_unit.get(unit)
                if key is not None and unit not in self._retired_units and key not in self._retired_keys:
                    self._record_sighting(unit, pack=battle.get("mon_base_data", {}).get("enemy_pack"))
        key = as_int(obj.get("obj_id"))
        agent = as_int(fields.get("agent_uid"))
        if not key or not agent:
            return
        category = {6: "puzzle", 7: "encounter", "FO_Puzzle_Obj": "puzzle",
                    "FO_Puzzle_Monster": "encounter"}.get(obj.get("obj_type"))
        if category is None and key not in self._catalog.get(self.map_id, {}):
            return
        point = None
        for item in obj.get("obj_data", ()):
            base = item.get("cli_battle_data", {}).get("fobj_base_data", {})
            if base.get("hp") != 0:
                point = position(base.get("move_info", {}).get("pos"))
                if point is not None:
                    break
        self._puzzle_agents[agent] = (key, point, category)

    def _disappear(self, fields):
        super()._disappear(fields)
        self._puzzle_agents.pop(as_int(fields.get("agent_uid")), None)

    def _monster(self, monster, obj_id, index):
        unit = super()._monster(monster, obj_id, index)
        if unit and monster.get("obj_type") in (None, 3, "FO_Monster"):
            self._record_sighting(unit, monster.get("id"), monster.get("enemy_pack"), monster.get("special"))

    def _record_sighting(self, unit, enemy=None, pack=None, trait=None):
        previous_pet, was_wild, previous_trait = self._kibo_sightings.get(unit, (None, False, None))
        pet = self._species.species(enemy, pack) or previous_pet
        if pet is not None or trait in SPECIAL_TYPES:
            wild = pack in self._species.wild_packs if pack else (
                was_wild if previous_pet is not None else bool(enemy and pet)
            )
            self._kibo_sightings[unit] = (pet, wild, previous_trait if trait is None else trait)

    def _remove_key(self, key, *, retired):
        self._kibo_sightings.pop(self._units_by_key.get(key), None)
        super()._remove_key(key, retired=retired)

    def _tracks_unit(self, unit):
        return self._kibo_sightings.get(unit, (None, False, None))[1]

    @staticmethod
    def _kibo_marker_id(key):
        kind, identifier, index = key
        return f"kibo:{kind}:{identifier}:{index}"

    def _kibo_details(self, key):
        unit = self._units_by_key.get(key)
        live_pet, _, live_type = self._kibo_sightings.get(unit, (None, False, None))
        mark_type, mark_pet = self._mark_kibo_details.get((self.map_id, key), (None, None))
        group_type, enemy, fixed = self._group_kibo_details.get(key, (None, None, False))
        restored_pet, restored_type = self._restored_kibo_details.get(key, (None, None))
        pet = live_pet or self._species.species(enemy, None) or mark_pet
        if not pet and not enemy and fixed:
            pet = self._species.fixed_species(self.map_id, key[1], key[2])
            encounter = self._object_state.get(key[1], {}).get("dynamic_battle_group")
            if not pet and encounter:
                pet = self._species.random_species(encounter[0], key[2])
        elif not pet and not enemy and group_type is not None and key[0] == "object":
            encounter = self._object_state.get(key[1], {}).get("random_encounter")
            if encounter:
                pet = self._species.random_species(encounter[0], key[2])
        if not pet and key[0] == "search":
            pet = self._species.uniform_fixed_species(self.map_id, key[1])
        if group_type is None and key in self._group_kibos:
            pet = pet or restored_pet
            group_type = restored_type
        return pet, live_type or group_type or mark_type

    def _special_marker(self, key, label):
        pet, trait = self._kibo_details(key)
        label = self._species.names.get(pet, label)
        traits = KIBO_TRAITS.get(trait)
        if traits:
            label += " (" + ", ".join(self._text(value) for value in traits) + ")"
        marker = {"label": label, "category": "special_kibo", "markerId": self._kibo_marker_id(key)}
        if pet == CHEST_MONSTER:
            marker["alsoDailyCoffer"] = True
        return marker

    def _regular_kibos(self, targets):
        special_keys = self._group_kibos.keys() | self._kibos | {
            key for map_id, key in self._marks if map_id == self.map_id
        }
        candidates = []
        counts = Counter()
        observed_slots = {}
        nearby_species = set()
        for unit, (pet, wild, _) in self._kibo_sightings.items():
            key = self._keys_by_unit.get(unit)
            if (key is None or self._units_by_key.get(key) != unit
                    or key in special_keys or key in self._retired_keys):
                continue
            observed_slots[key] = pet if wild else 0
            if not wild or pet not in self._species.names:
                continue
            counts[pet] += 1
            point = self._unit_position(key)
            if point is None:
                continue
            if key[0] == "object":
                nearby_species.add((key[1], pet))
            marker = coordinate(self._species.names[pet], point)
            candidates.append(dict(marker, category="tracked_kibo", markerId=self._kibo_marker_id(key), speciesId=pet))

        for obj_id, roster in self._ordinary_rosters.items():
            point = self._group_anchor(obj_id)
            pets = set()
            for index, pet in roster.items():
                key = ("object", obj_id, index)
                if key in self._retired_keys or key in special_keys:
                    continue
                observed_pet = observed_slots.get(key)
                if observed_pet is None:
                    counts[pet] += 1
                elif observed_pet != pet:
                    continue
                if point is not None and (obj_id, pet) not in nearby_species:
                    pets.add(pet)
            for pet in sorted(pets):
                marker = coordinate(self._species.names[pet], point)
                candidates.append(dict(marker, category="tracked_kibo", markerId=f"kibo:group:{obj_id}:{pet}",
                                       speciesId=pet, groupLocation=True))
        tracked = []
        for marker in candidates:
            if marker["speciesId"] == CHEST_MONSTER:
                marker["category"] = "daily_coffer"
                targets.append(marker)
            elif marker["speciesId"] in RARE_KIBOS:
                marker.update(category="special_kibo", normalRareKibo=True)
                targets.append(marker)
            else:
                tracked.append(marker)
        return tracked, [{"speciesId": pet, "count": count} for pet, count in counts.items()
                         if pet not in RARE_KIBOS]

    def snapshot(self, status):
        snapshot = super().snapshot(self._text(status), self._text)
        snapshot.pop("players")
        if self._pending_map is not None or self.map_id is None:
            snapshot.update(targets=[], unplacedTargets=[])
            return snapshot
        snapshot["kiboCandidates"], snapshot["kiboCounts"] = self._regular_kibos(snapshot["targets"])
        egg_names = load_catalog(self._catalog_path)[2]
        catalog = self._catalog.get(self.map_id, {})
        appearances = {key: (point, category) for key, point, category in self._puzzle_agents.values()}
        live_targets = {key for key, state in self._object_state.items() if state.get("found") or state.get("refresh_category")}
        books_synced = self.map_id in self._book_maps_synced
        collected_books = self._collected_books_by_map.get(self.map_id, ())
        # A clear proves that the account reached the shared quest step.
        unlocked_quest_steps = {
            entry["quest_step_gate"] for entry in catalog.values()
            if "quest_step_gate" in entry and self._play_completion.get(entry.get("play_id")) is True
        }
        targets, unplaced = list(self._ecology_egg_markers()), []
        books_pending = False
        for key in catalog.keys() | appearances.keys() | live_targets:
            candidate = catalog.get(key, {})
            play_type = candidate.get("play_type")
            if play_type == TELEPORT_GATE_PLAY_TYPE:
                continue
            live = self._object_state.get(key, {})
            seen_point, seen_category = appearances.get(key, (None, None))
            play_id = candidate.get("play_id")
            category = live.get("refresh_category") or candidate.get("category") or seen_category or "unknown"
            if category == "kibo_egg" and candidate.get("story_only"):
                # The game can report story eggs as active in both world sync and egg searches.
                continue
            book_id = candidate.get("book_id") if category == "book" else None
            if book_id in self._read_books or book_id in collected_books:
                continue
            if category in ("daily_coffer", "kibo_egg"):
                next_time = live.get("next_time")
                if live.get("active") is not True or (next_time and self._capture_second >= next_time):
                    continue
            if category in KIBO_PUZZLE_SUBCATEGORIES:
                category = "kibo_puzzle"
            mount_challenge = category == "mount_challenge"
            available = live.get("active") is True or key in appearances or play_id in self._started_playables
            quest_step_unlocked = candidate.get("quest_step_gate") in unlocked_quest_steps
            book_task_completed = self._book_task_states.get(candidate.get("book_task_gate"), False)
            # An unlinked map anchor supplies a position when the game confirms a challenge there.
            requires_activation = candidate.get("gated") or (category == "challenge" and not play_id)
            locked_unknown = requires_activation and not (available or quest_step_unlocked or book_task_completed)
            if live.get("active") is False or (locked_unknown and not mount_challenge):
                continue
            played = self._play_completion.get(play_id)
            complete = live.get("complete")
            identity = candidate.get("completion_object", key)
            linked = self._object_state.get(identity, {}).get("complete")
            completion = (complete, linked, played)
            if True in completion or (all(value is None for value in completion) and candidate.get("initially_complete")):
                continue
            # Full progress sync covers catalog playables even when the world
            # snapshot has no individual entry for the associated object.
            has_playable_progress = play_id and (mount_challenge or "play_type" in candidate)
            verified = not locked_unknown and (
                False in completion or (has_playable_progress and self._playable_full_sync)
                or (book_id is not None and books_synced)
            )
            if book_id is not None and not verified:
                books_pending = True
                continue
            if not verified and not available:
                # A catalog coordinate can belong to an object cleared outside the current area's sync.
                continue
            name, icon = LABELS[category], category
            unknown_type = None
            if category == "challenge":
                details = (CHALLENGE_VARIANTS.get(candidate.get("challenge_variant"))
                           or CHALLENGE_MARKERS.get(play_type))
                if details:
                    name, icon = details
                else:
                    unknown_type = play_type
            name = self._text(name)
            if unknown_type:
                name = self._text("{0} (type {1})").format(name, unknown_type)
            label = f"{name} {book_id if book_id is not None else key}"
            marker = {"category": icon}
            if category == "kibo_egg":
                spawner = live.get("egg_spawner") or candidate.get("egg_spawner")
                names = egg_names.get(spawner, {})
                label = names.get(self._locale) or names.get("zh-CN") or name
                marker["markerId"] = f"egg:{key}"
                canonical = names.get("zh-CN", "")
                if canonical.startswith("稀有的"):
                    marker["eggRarity"] = "rare"
                elif canonical.startswith(("闪耀的", "奇特的")):
                    marker["eggRarity"] = "higher"
            marker["label"] = label
            point = live.get("position") or seen_point or candidate.get("position")
            if point is None:
                if verified:
                    unplaced.append(marker)
                continue
            if self.player is None:
                continue
            distance = self._distance(point)
            marker.update(coordinate(label, point), distance=distance, unverified=not verified,
                          isChallenge=category == "challenge" or mount_challenge, completionObject=identity)
            targets.append(marker)
        if not catalog:
            snapshot["status"] += "  ·  " + self._text("No catalog for this map")
        if books_pending:
            snapshot["status"] += "  ·  " + self._text("Some book read statuses are unknown")
        # The window takes the first location for each completion object.
        snapshot["targets"] += sorted(targets, key=lambda row: (row["unverified"], row["distance"], row["label"]))
        snapshot["unplacedTargets"] = sorted(snapshot["unplacedTargets"] + unplaced, key=lambda marker: marker["label"])
        return snapshot

    def _distance(self, point):
        return hypot(point[0] - self.player[0], point[2] - self.player[2]) / 100
