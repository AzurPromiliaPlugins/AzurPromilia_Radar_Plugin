"""Project AzurPromilia_PacketParser events into the current world's minimap."""

from math import isfinite

SPECIAL_TYPES = {1, 2, 3, 4, 5}
WORLD_MAP_TIMER = 38
# Observed in mainland outbound movement when world-info packets omit player data.
HERO_UUID_PREFIX = 0x0100
COMPANION_UUID_PREFIX = 0x0200
PACKET_IDS = {(1, 9100), (1, 11073), (1, 11077)} | {
    (2, number) for number in (
        9103, 9104, 9126, 10009, 10714, 11052, 11063, 11064, 11065, 11066,
        11074, 11077, 11078, 11149,
    )
}


def position(fields):
    if fields is None:
        return None
    try:
        point = tuple(float(fields.get(axis, 0)) for axis in ("x", "y", "z"))
    except (OverflowError, TypeError, ValueError):
        return None
    return point if all(isfinite(axis) for axis in point) else None


def coordinate(label, point):
    x, y, z = point
    return {"label": label, "x": x, "y": y, "z": z}


def as_int(value):
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def latest_move(moves):
    entry = max(
        ((index, move) for index, move in enumerate(moves) if "pos" in move),
        key=lambda entry: (int(entry[1].get("timestamp", -1)), entry[0]),
        default=None,
    )
    return entry[1] if entry is not None else None


class KiboTracker:
    STATE_VERSION = 1
    TRACK_PEERS = True
    PACKET_ROUTES = frozenset(PACKET_IDS)

    def __init__(self):
        self.player_id = None
        self.incomplete = False
        self._mark_data_missing = False
        self._reset_world(None)

    def _reset_world(self, map_id):
        self.map_id = map_id
        self._pending_map = None
        self._departed_map = None
        self._special_search_pending = False
        self._search_invalidated = set()
        self._entered = False
        self.control = None
        self._control_confirmed = False
        self.player = None
        self._player_time = None
        self._players_by_control = {}
        self._controls_by_player = {}
        self._peer_positions = {}
        self._players_by_agent = {}
        self._marks = {}
        self._mark_kibo_details = {}
        self._kibos = set()
        self._group_kibos = {}
        self._group_kibo_details = {}
        self._last_seen_kibos = {}
        self._positions_by_unit = {}
        self._keys_by_unit = {}
        self._units_by_key = {}
        self._units_by_agent = {}
        self._retired_units = set()
        self._retired_keys = set()
        self._battle_group_times = {}
        self._retired_slot_times = {}

    def consume(self, event):
        """Return whether the event can affect the minimap."""
        route = event.get("direction"), event.get("message_id")
        kind = event["kind"]
        if kind in ("capture_gap", "capture_error") or (
            kind in ("packet_error", "untyped_packet") and route in PACKET_IDS
        ):
            self._reset_world(None)
            self.incomplete = True
            return True
        if kind != "packet" or route not in PACKET_IDS:
            return False

        fields = event["fields"]
        message_type = event["type"].rsplit(".", 1)[-1]
        if message_type == "CSEnterWorldMap":
            self._pending_map = as_int(fields.get("map_id")) or None
            self._special_search_pending = False
            return False
        if message_type == "CSWorldObjSearchReq":
            self._search_invalidated.clear()
            self._special_search_pending = (self.map_id is not None and self._pending_map is None and
                                            fields.get("search_type") in (2, 3))
            return False
        if message_type == "SCWorldObjSearchRsp":
            pending = self._special_search_pending
            self._special_search_pending = False
            return self._read_special_search(fields) if pending else False
        if message_type == "WorldMapNotify":
            return self._world(fields.get("map_info", {}), fields)
        if message_type == "WorldMap":
            return self._world(fields, {})
        if message_type == "StateUpdate":
            return self._move(fields.get("move_msg", {}), route[0] == 1)

        if message_type == "CSWorldMapMark":
            self._mark_data_missing = not fields
            self._read_marks(fields)
        elif message_type == "SwitchGroupControlBC":
            enter = int(fields.get("enter_uuid", 0))
            leave = int(fields.get("leave_uuid", 0))
            player_id = as_int(fields.get("player_info", {}).get("player_id"))
            player_id = player_id or self._players_by_control.get(leave)
            # The first control notification can arrive before a WorldMapNotify
            # has established the player. Bootstrap the controlled unit from it.
            if (self.TRACK_PEERS and enter and player_id is not None
                    and leave != self.control and player_id != self.player_id):
                self._bind_player(player_id, enter)
                self._update_peer(player_id, fields)
            elif enter and (leave == self.control or self.control is None and (
                    self.TRACK_PEERS or player_id is not None and player_id == self.player_id)):
                self._change_control(enter, confirmed=leave == self.control)
                if "pos" in fields:
                    self.player = position(fields["pos"])
        elif message_type == "SCObjAppear":
            self._appear(fields)
        elif message_type == "SCBatchObjAppear":
            for item in fields.get("obj", ()):
                self._appear(item)
        elif message_type == "SCObjDisappear":
            self._disappear(fields)
        elif message_type == "SCBatchObjDisappear":
            for item in fields.get("obj", ()):
                self._disappear(item)
        elif message_type == "SCCatchPet":
            if fields.get("success"):
                self._remove_target(int(fields.get("tar_id", 0)), retired=True)
        elif message_type == "SCObjBattleInfoSync":
            for item in fields.get("infos", ()):
                # Explicit dead/overhurt or an explicitly transmitted zero HP.
                if item.get("alive_state") in (1, 2) or item.get("hp") == 0:
                    self._remove_target(int(item.get("uuid", 0)), retired=True)
        else:
            return False
        return True

    def snapshot(self, status, translate=str):
        player = coordinate(translate("You"), self.player) if self.player is not None else None
        local_id = self.player_id or self._players_by_control.get(self.control)
        players = [
            coordinate(f"Player {player_id}", move[0])
            for player_id, move in sorted(self._peer_positions.items())
            if player_id != local_id
        ]
        points = {key: mark for (map_id, key), mark in self._marks.items()
                  if map_id == self.map_id and key not in self._retired_keys}
        for key, point in self._group_kibos.items():
            if key not in self._retired_keys and points.get(key) is None:
                points[key] = point if point is not None else self._group_anchor(key[1])
        for key in self._kibos:
            points.setdefault(key, None)
        targets = []
        unplaced = []
        for key, mark in sorted(points.items()):
            kind, identifier, index = key
            marker_id = str(identifier) if kind == "search" else f"#{identifier}"
            if kind == "object":
                marker_id = f"{identifier}:{index}"
            label = translate("Kibo {0}").format(marker_id)
            marker = self._special_marker(key, label)
            point = self._unit_position(key)
            last_seen = point is None and key in self._last_seen_kibos
            if point is None:
                point = self._last_seen_kibos.get(key, mark)
            if point is None:
                unplaced.append(marker)
                continue
            marker.update(zip(("x", "y", "z"), point))
            if last_seen:
                marker["lastSeen"] = True
            if self.player is not None:
                marker["dx"] = int(round(point[0] - self.player[0]))
                marker["dz"] = int(round(point[2] - self.player[2]))
            targets.append(marker)
        return {
            "status": status,
            "mapId": int(self.map_id) if self.map_id is not None else None,
            "playerKnown": player is not None,
            "player": player,
            "players": players,
            "incomplete": self.incomplete,
            "markDataMissing": self._mark_data_missing,
            "targets": targets,
            "unplacedTargets": unplaced,
        }

    def _special_marker(self, key, label):
        return {"label": label}

    def _unit_position(self, key):
        return self._positions_by_unit.get(self._units_by_key.get(key))

    def _group_anchor(self, obj_id):
        return None

    def _world(self, world, notification):
        inner_id, outer_id = as_int(world.get("map_id")), as_int(notification.get("map_id"))
        if inner_id and outer_id and inner_id != outer_id:
            return False
        map_id = inner_id or outer_id or self.map_id
        if not map_id:
            return False
        entrant = as_int(notification.get("player_id"))
        command = as_int(notification.get("cmd"))
        entering = (command == 256 and entrant
                    and self.player_id in (None, entrant))
        changing_maps = self.map_id is not None and map_id != self.map_id
        if changing_maps and not (entering or map_id == self._pending_map):
            return False
        if self.map_id is None:
            self.map_id = map_id
        elif changing_maps or (entering and self._entered):
            self._enter_map(map_id)
        if entering:
            self.player_id = entrant
            self._pending_map = None
            self._entered = True
        elif entrant and self.player_id is None and command != 6:
            # A late-joined capture can miss the cmd=256 transition but still
            # see a world snapshot carrying the local player's ID.
            self.player_id = entrant

        for player in world.get("players", ()):
            self._read_player(player, as_int(player.get("player_id")))
        if command == 6 and entrant != self.player_id:
            self._remove_peer(entrant)

        deleted = set(world.get("del_objs", ()))
        for obj in world.get("objs", ()):
            obj_id = obj.get("obj_id")
            if not obj_id:
                continue
            if obj.get("active") is False or obj.get("complete") is True:
                deleted.add(obj_id)
            self._read_battle_group_time(obj_id, obj, command == WORLD_MAP_TIMER and obj_id not in deleted)
            if obj_id in deleted:
                continue
            self._read_battle_groups(obj_id, obj.get("expand_data", {}))
        if deleted:
            if self._special_search_pending:
                self._search_invalidated.update(deleted)
            keys = (self._units_by_key.keys() | self._group_kibos.keys() |
                    {key for (mark_map, key) in self._marks if mark_map == map_id})
            for key in keys:
                if key[0] in ("object", "search") and key[1] in deleted:
                    self._remove_key(key, retired=True)
        return True

    def _read_battle_group_time(self, obj_id, obj, timer_refresh):
        expanded = obj.get("expand_data", {})
        groups = [expanded[name] for name in ("battle_group", "random_battle_group") if name in expanded]
        updated = as_int(obj.get("time"))
        if not groups or not updated or updated < self._battle_group_times.get(obj_id, 0):
            return
        self._battle_group_times[obj_id] = updated
        if not timer_refresh or obj.get("active") is not True:
            return
        # Fixed encounters can reuse their unit IDs. A newer timer update restores
        # the slots that the server reports active once the encounter respawns.
        for group in groups:
            for index in group.get("world_indexes", ()):
                key = ("object", obj_id, index)
                if key not in self._retired_keys or self._retired_slot_times.get(key, 0) >= updated:
                    continue
                unit = self._units_by_key.get(key)
                if self._keys_by_unit.get(unit) == key:
                    self._retired_units.discard(unit)
                self._retired_keys.remove(key)
                self._retired_slot_times.pop(key, None)

    def _enter_map(self, map_id):
        # Keep marks delivered for the destination before its entry notification.
        marks = {item: mark for item, mark in self._marks.items()
                 if item[0] == map_id and map_id != self.map_id}
        details = {item: self._mark_kibo_details[item] for item in marks if item in self._mark_kibo_details}
        departed = self.map_id if map_id != self.map_id else self._departed_map
        self._reset_world(map_id)
        self._departed_map = departed
        self._marks = marks
        self._mark_kibo_details.update(details)

    def _change_control(self, control, *, confirmed=False):
        if control != self.control:
            self.control = control
            self.player = None
            self._player_time = None
        self._control_confirmed = confirmed and control is not None

    def _bind_player(self, player_id, control):
        previous = self._controls_by_player.get(player_id)
        if previous == control:
            return
        if self._players_by_control.get(previous) == player_id:
            self._players_by_control.pop(previous)
        if previous is not None and player_id in self._peer_positions:
            self._peer_positions[player_id] = (self._peer_positions[player_id][0], None)
        self._controls_by_player[player_id] = control
        self._players_by_control[control] = player_id

    def _read_player(self, player, player_id):
        if not player_id:
            return
        group = player.get("group", {})
        control = as_int(group.get("control"))
        if self.player_id is None and self.control is not None:
            members = {as_int(unit) for field in ("heros", "pets") for unit in group.get(field, ())}
            if self.control == control or self.control in members:
                self.player_id = player_id
                self._peer_positions.pop(player_id, None)
        if not self.TRACK_PEERS and player_id != self.player_id:
            return
        if control:
            self._bind_player(player_id, control)
        move = latest_move(player.get("move", ()))
        if player_id == self.player_id:
            if control is not None:
                self._change_control(control or None, confirmed=True)
            self._update_player(move)
        else:
            self._update_peer(player_id, move)

    def _update_peer(self, player_id, move):
        point = position(move.get("pos")) if move is not None else None
        if point is None:
            return False
        previous, previous_time = self._peer_positions.get(player_id, (None, None))
        stamp = as_int(move.get("timestamp"))
        if stamp is not None and previous_time is not None and stamp < previous_time:
            return False
        self._peer_positions[player_id] = (point, stamp if stamp is not None else previous_time)
        return point != previous

    def _remove_peer(self, player_id):
        control = self._controls_by_player.pop(player_id, None)
        if control is not None and self._players_by_control.get(control) == player_id:
            self._players_by_control.pop(control)
        self._peer_positions.pop(player_id, None)

    def _update_player(self, move):
        if move is None:
            return
        stamp = int(move["timestamp"]) if "timestamp" in move else None
        if stamp is None or self._player_time is None or stamp >= self._player_time:
            self.player = position(move["pos"])
            if stamp is not None:
                self._player_time = stamp

    def _outbound_hero(self, by_unit):
        heroes = [unit for unit in by_unit if unit >> 48 == HERO_UUID_PREFIX]
        if self.control in heroes:
            return self.control
        return heroes[0] if len(heroes) == 1 else None

    def _is_newer_player_move(self, moves):
        move = latest_move(moves)
        stamp = as_int(move.get("timestamp")) if move is not None else None
        return self._player_time is None or (stamp is not None and stamp > self._player_time)

    def _update_outbound_control(self, by_unit, hero):
        if self._control_confirmed:
            return
        if self.control is None:
            matching = [unit for unit in by_unit if unit in self._players_by_control
                        and self.player_id in (None, self._players_by_control[unit])]
            if len(matching) == 1:
                unit = matching[0]
                self.player_id = self._players_by_control[unit]
                self._change_control(unit, confirmed=True)
                return
        if hero is not None and hero != self.control:
            if self._is_newer_player_move(by_unit[hero]):
                self._change_control(hero)
        elif self.control is None and len(by_unit) == 1:
            unit = next(iter(by_unit))
            if unit >> 48 != COMPANION_UUID_PREFIX:
                self._change_control(unit)

    def _move(self, moves, outbound):
        map_id = as_int(moves.get("map_id"))
        if not map_id:
            return False
        by_unit = {}
        for item in moves.get("move", ()):
            if item.get("uuid") and "pos" in item.get("info", {}):
                by_unit.setdefault(int(item["uuid"]), []).append(item["info"])

        hero = self._outbound_hero(by_unit) if outbound else None
        changed_map = map_id != self.map_id
        if changed_map:
            if self.map_id is None:
                self.map_id = map_id
            else:
                if not outbound or not by_unit:
                    return False
                if self._pending_map is not None:
                    if map_id != self._pending_map:
                        return False
                elif map_id == self._departed_map:
                    # A queued move from the old map can have a newer timestamp
                    # than the destination's entry snapshot. Wait for local movement
                    # on the destination or an explicit return transfer.
                    return False
                elif hero is None or not self._is_newer_player_move(by_unit[hero]):
                    return False
                # A transfer can assign another UUID before a world snapshot arrives.
                carried = self.control if self.control in by_unit else None
                confirmed = self._control_confirmed
                self._enter_map(map_id)
                self._change_control(carried, confirmed=confirmed)

        previous_player = self.player
        if outbound:
            if hero is not None or self.control in by_unit:
                self._departed_map = None
            if map_id == self._pending_map:
                self._pending_map = None
            self._update_outbound_control(by_unit, hero)

        self._update_player(latest_move(by_unit.get(self.control, ())))
        changed = changed_map or self.player != previous_player
        if not outbound:
            for unit, entries in by_unit.items():
                move = latest_move(entries)
                peer_id = self._players_by_control.get(unit)
                if peer_id is not None and unit != self.control and peer_id != self.player_id:
                    changed |= self._update_peer(peer_id, move)
                key = self._keys_by_unit.get(unit)
                if key is not None and key not in self._retired_keys and self._units_by_key.get(key) == unit:
                    point = position(move["pos"])
                    if point is not None and point != self._positions_by_unit.get(unit):
                        self._positions_by_unit[unit] = point
                        changed |= (key in self._kibos or key in self._group_kibos or
                                    (self.map_id, key) in self._marks or self._tracks_unit(unit))
        return changed

    def _tracks_unit(self, unit):
        return False

    def _read_marks(self, fields):
        searched_objects = set()
        for mark in fields.get("special_monsters", ()):
            obj_id = mark.get("obj_id")
            map_id = as_int(mark.get("map_id"))
            if obj_id and map_id:
                key = ("object", obj_id, mark.get("index", 0))
                if map_id == self.map_id and key in self._retired_keys:
                    continue
                self._update_kibo_details(map_id, key, mark)
                if "pos" in mark:
                    self._marks[map_id, key] = position(mark["pos"])
                    if map_id == self.map_id and self._marks[map_id, key] is not None:
                        self._last_seen_kibos.pop(key, None)
                else:
                    self._marks.setdefault((map_id, key), None)
                if map_id == self.map_id and ("search", obj_id, 0) in self._group_kibos:
                    searched_objects.add(obj_id)
        for obj_id in searched_objects:
            self._reconcile_special_search(obj_id, self._special_slots(obj_id))

    def _read_special_search(self, fields):
        changed = False
        for result in fields.get("results", ()):
            if result.get("special_type") not in SPECIAL_TYPES or result.get("search_type") not in (None, 2):
                continue
            point = position(result.get("pos"))
            obj_id = result.get("obj_id")
            if not obj_id or obj_id in self._search_invalidated:
                continue
            slots = self._special_slots(obj_id)
            if len(slots) > 1 or (not slots and point is None):
                continue
            # A search can report the group before Radar receives its slot roster.
            key = next(iter(slots)) if slots else ("search", obj_id, 0)
            if key in self._retired_keys:
                continue
            changed |= self._update_kibo_details(self.map_id, key, result)
            if point is not None:
                changed |= self._group_kibos.get(key) != point or key in self._last_seen_kibos
                self._group_kibos[key] = point
                self._last_seen_kibos.pop(key, None)
        return changed

    def _special_slots(self, obj_id):
        marks = {key for map_id, key in self._marks if map_id == self.map_id}
        return {key for key in (self._group_kibos.keys() | self._kibos | marks) - self._retired_keys
                if key[:2] == ("object", obj_id)}

    def _reconcile_special_search(self, obj_id, slots):
        search = ("search", obj_id, 0)
        point = self._group_kibos.pop(search, None)
        if point is None:
            return
        trait, pet = self._mark_kibo_details.pop((self.map_id, search))
        if len(slots) != 1:
            return
        key = next(iter(slots))
        group_trait = self._group_kibo_details.get(key, (None,))[0]
        mark_trait, mark_pet = self._mark_kibo_details.get((self.map_id, key), (None, None))
        if (group_trait or mark_trait) in (None, trait):
            self._update_kibo_details(self.map_id, key, {"special_type": trait, "pet_id": mark_pet or pet})
            if self._group_kibos.get(key) is None:
                self._group_kibos[key] = point

    def _update_kibo_details(self, map_id, key, fields):
        identity = map_id, key
        old_type, old_pet = self._mark_kibo_details.get(identity, (None, None))
        special_type = fields.get("special_type")
        details = (special_type if special_type in SPECIAL_TYPES else old_type,
                   fields.get("pet_id") or old_pet)
        if details == (old_type, old_pet):
            return False
        self._mark_kibo_details[identity] = details
        return True

    @staticmethod
    def _battle_group_members(obj_id, group):
        monsters, indexes = group.get("monsters", ()), group.get("world_indexes", ())
        for number, monster in enumerate(monsters):
            obj_key = monster.get("obj_key", {})
            member_object = obj_key.get("obj_id") or obj_id
            index = obj_key.get("obj_index", 0) if "obj_key" in monster else None
            if index is None and len(indexes) == len(monsters):
                index = indexes[number]
            yield member_object, index, monster

    def _read_battle_groups(self, obj_id, expanded):
        reported = {}
        has_classification = False
        removed_special_slot = False
        for name in ("battle_group", "random_battle_group"):
            group = expanded.get(name, {})
            monsters, indexes = group.get("monsters", ()), group.get("world_indexes", ())
            special_index = group.get("special_index", 0) if group.get("special_type") in SPECIAL_TYPES else None
            # A complete slot roster can omit the default (ordinary) special type.
            has_classification |= "special_type" in group or bool(indexes and len(monsters) == len(indexes))
            # A captured member can disappear from the slot list before the group's special flag clears.
            if indexes and special_index not in indexes:
                removed_special_slot |= special_index is not None
                special_index = None
            special_member = {}
            for member_object, index, monster in self._battle_group_members(obj_id, group):
                self._monster(monster, member_object, index)
                if special_index is not None and member_object == obj_id and index == special_index:
                    key = ("object", obj_id, index)
                    if monster.get("hp") == 0:
                        self._remove_key(key, retired=True)
                    else:
                        special_member = monster
            if special_index is not None:
                reported["object", obj_id, special_index] = (
                    position(special_member.get("move", {}).get("pos")),
                    (group["special_type"], special_member.get("id"), name == "battle_group"),
                )

        # The world sync can identify a special slot before it sends a unit ID.
        # Updates to unrelated fields carry no new classification for the slot.
        if has_classification:
            active_slots = reported.keys() - self._retired_keys
            search = ("search", obj_id, 0)
            if not active_slots and (removed_special_slot or search in self._group_kibos):
                self._search_invalidated.add(obj_id)
            for key in self._group_kibos.keys() - reported.keys():
                if key[:2] == ("object", obj_id):
                    if not active_slots:
                        self._search_invalidated.add(obj_id)
                    del self._group_kibos[key]
                    self._group_kibo_details.pop(key, None)
                    if (self.map_id, key) not in self._marks:
                        self._mark_kibo_details.pop((self.map_id, key), None)
                    self._last_seen_kibos.pop(key, None)
            for key, (point, details) in reported.items():
                if key not in self._retired_keys:
                    previous = self._group_kibo_details.get(key)
                    if previous is not None and previous[0] != details[0] and (self.map_id, key) not in self._marks:
                        self._mark_kibo_details.pop((self.map_id, key), None)
                    if previous is not None and previous[0] == details[0] and not details[1]:
                        details = details[0], previous[1], details[2]
                    self._group_kibo_details[key] = details
                    if point is not None or key not in self._group_kibos:
                        self._group_kibos[key] = point
                        if point is not None:
                            self._last_seen_kibos.pop(key, None)
            self._reconcile_special_search(obj_id, active_slots)
        elif ("search", obj_id, 0) in self._group_kibos:
            slots = self._special_slots(obj_id)
            if slots:
                self._reconcile_special_search(obj_id, slots)

    def _monster(self, monster, obj_id, index):
        unit = int(monster.get("uid", 0))
        if not unit:
            return
        key = self._link_unit(unit, obj_id, index)
        if key is None:
            return
        if monster.get("hp") == 0:
            self._remove_target(unit, retired=True)
        elif key not in self._retired_keys:
            point = position(monster.get("move", {}).get("pos"))
            if point is not None:
                self._positions_by_unit[unit] = point
            if monster.get("special") in SPECIAL_TYPES:
                self._kibos.add(key)
            return unit

    def _link_unit(self, unit, obj_id, index):
        previous = self._keys_by_unit.get(unit)
        key = ("object", obj_id, index) if obj_id and index is not None else previous
        if key is None:
            key = ("unit", unit, 0)
        owner = self._units_by_key.get(key)
        if unit in self._retired_units:
            if owner in (None, unit):
                self._remove_key(key, retired=True)
            return None
        if owner is not None and owner != unit:
            # A new UUID at this object index represents a different spawn.
            self._retired_units.add(owner)
            self._remove_key(key, retired=False)
            self._last_seen_kibos.pop(key, None)
            self._retired_keys.discard(key)
            self._retired_slot_times.pop(key, None)
        if previous != key and self._units_by_key.get(previous) == unit:
            self._units_by_key.pop(previous)
            if previous in self._kibos:
                self._kibos.remove(previous)
                self._kibos.add(key)
        self._keys_by_unit[unit] = key
        self._units_by_key[key] = unit
        return key

    def _appear(self, fields):
        if self.map_id is None:
            return
        agent = int(fields.get("agent_uid", 0))
        player_view = fields.get("player", {})
        player = player_view.get("player_info", {})
        player_id = as_int(player_view.get("player_id") or player.get("player_id"))
        if player_id:
            self._read_player(player, player_id)
            if self.TRACK_PEERS and agent and player_id != self.player_id:
                self._players_by_agent[agent] = player_id
        obj = fields.get("obj", {})
        obj_id = obj.get("obj_id")
        for item in obj.get("obj_data", ()):
            data = item.get("cli_battle_data", {})
            unit = int(data.get("unit_id", 0))
            if not unit:
                continue
            key = self._link_unit(unit, obj_id, item.get("obj_index", 0))
            if key is None:
                continue
            if agent:
                self._units_by_agent.setdefault(agent, set()).add(unit)
            if key in self._retired_keys:
                continue
            base = data.get("fobj_base_data", {})
            if base.get("hp") == 0:
                self._remove_target(unit, retired=True)
                continue
            point = position(base.get("move_info", {}).get("pos"))
            if point is not None:
                self._positions_by_unit[unit] = point

    def _disappear(self, fields):
        agent = int(fields.get("agent_uid", 0))
        peer_id = self._players_by_agent.pop(agent, None)
        if peer_id is not None and peer_id != self.player_id:
            self._remove_peer(peer_id)
        for unit in self._units_by_agent.pop(agent, (agent,)):
            self._remove_target(unit, retired=False)

    def _remove_target(self, target, *, retired):
        if self.map_id is None or not target:
            return
        # Capture and battle-info packets identify the individual, even inside a group.
        key = self._keys_by_unit.get(target)
        if key is None:
            units = self._units_by_agent.get(target, ())
            if len(units) == 1:
                target = next(iter(units))
                key = self._keys_by_unit.get(target)
        if retired:
            self._retired_units.add(target)
        if key is not None and self._units_by_key.get(key) == target:
            if not retired and key in self._group_kibos:
                point = self._unit_position(key)
                if point is not None:
                    self._last_seen_kibos[key] = point
            self._remove_key(key, retired=retired)

    def _remove_key(self, key, *, retired):
        if retired and (key in self._group_kibos or key in self._kibos or (self.map_id, key) in self._marks):
            self._search_invalidated.add(key[1])
        self._kibos.discard(key)
        self._positions_by_unit.pop(self._units_by_key.get(key), None)
        self._marks.pop((self.map_id, key), None)
        if retired or key not in self._group_kibos:
            self._mark_kibo_details.pop((self.map_id, key), None)
        if retired:
            self._group_kibos.pop(key, None)
            self._group_kibo_details.pop(key, None)
            self._last_seen_kibos.pop(key, None)
            self._retired_keys.add(key)
            if key[0] == "object":
                self._retired_slot_times.setdefault(key, self._battle_group_times.get(key[1], 0))

