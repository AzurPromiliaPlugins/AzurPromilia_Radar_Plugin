"""Exercise Radar with the registered mainland packet types."""

import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
PARSER_SOURCE = Path(os.environ.get("AZUR_PARSER_SOURCE") or
                     REPO.parent / "AzurPromilia_PacketParser").resolve()
if not (PARSER_SOURCE / "analyze_capture.py").is_file():
    raise RuntimeError("Set AZUR_PARSER_SOURCE to the parser source directory containing analyze_capture.py.")
sys.path[:0] = [str(REPO), str(REPO / "KiboTracker"), str(PARSER_SOURCE)]


from analyze_capture import packet_events
from google.protobuf.json_format import ParseDict
from hook_source import Frame, RECORD, write_capture_frame
from managed_plugin import EmbeddedModules
from packet_parser import PacketParser
from puzzle_tracker import Radar


HERO = str((0x0100 << 48) | 41)


class PuzzlePacketTests(unittest.TestCase):
    def load_radar_plugin(self):
        puzzle = REPO
        resources = {name: (puzzle / name).read_bytes()
                     for name in ("radar_plugin.py", "puzzle_tracker.py", "playable_progress.py", "capture_history.py",
                                  "encounter-locations.json", "kibo_catalog.py", "kibo-catalog.json", "interface.tsv")}
        resources["local_text.py"] = (REPO / "Localization" / "local_text.py").read_bytes()
        resources["kibo_tracker.py"] = (REPO / "KiboTracker" / "kibo_tracker.py").read_bytes()
        resources["puzzle-catalog.json"] = self.catalog.read_bytes()
        modules = EmbeddedModules(resources)
        self.addCleanup(modules.close)
        return modules.load("radar_plugin")(True, resources, lambda _: None, lambda *args, **kwargs: None)

    def test_localized_labels_preserve_marker_identity_and_unknown_type(self):
        with patch.dict("os.environ", {"AZUR_PROMILIA_LANGUAGE": "ja-JP"}):
            localized = self.load_radar_plugin().model
        snapshots = []
        for self.tracker in (self.tracker, localized):
            self.enter()
            self.packet(9400, {"all_sync": True})
            self.packet(9170, {"data_list": [{"obj_id": 11, "state": "QueryObjState_UnComplete"}]})
            snapshots.append(self.tracker.snapshot("Live capture"))
        baseline, translated = snapshots
        self.assertEqual(translated["player"]["label"], "自分")
        self.assertIn("ライブキャプチャ", translated["status"])
        current = {row["completionObject"]: row for row in translated["targets"]}
        self.assertEqual(current[20]["label"], "探索チャレンジ（タイプ 99） 20")
        for row in baseline["targets"]:
            marker = current[row["completionObject"]]
            self.assertEqual({key: value for key, value in marker.items() if key != "label"},
                             {key: value for key, value in row.items() if key != "label"})
    @classmethod
    def setUpClass(cls):
        cls.parser = PacketParser()

    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.catalog = Path(workspace.name) / "puzzle-catalog.json"
        self.catalog.write_text(json.dumps({"maps": {"101": {
            "11": {"category": "chest", "position": [1200, 0, 0]},
            "12": {"category": "kibo_puzzle", "position": [3000, 0, 0]},
            "13": {"category": "challenge", "position": [7000, 0, 0], "play_id": 201},
            "14": {"category": "wumi", "position": [17000, 0, 0]},
            "15": {"category": "chest", "position": [1000, 0, 0], "gated": True},
            "16": {"category": "repair", "position": [5000, 0, 0], "gated": True, "completion_object": 90},
            "17": {"category": "repair", "position": [6000, 0, 0], "gated": True, "completion_object": 90},
            "18": {"category": "challenge", "position": [18000, 0, 0], "play_id": 301, "play_type": 9},
            "19": {"category": "challenge", "position": [19000, 0, 0], "play_id": 302, "play_type": 28},
            "20": {"category": "challenge", "position": [20000, 0, 0], "play_id": 303, "play_type": 99},
        }}}), encoding="utf-8")
        self.tracker = Radar(self.catalog)
        self.sequence = 0

    def packet(self, message_id, fields, direction=2, timestamp_ns=None):
        message = self.parser.message_class(direction, message_id)()
        body = ParseDict(fields, message).SerializeToString()
        self.sequence += 1
        frame = Frame(RECORD, self.sequence, 0, direction, message_id,
                      self.sequence if timestamp_ns is None else timestamp_ns, body)
        return self.tracker.consume(next(packet_events([frame], self.parser)))

    def enter(self, *objects, map_id=101, creator_id=None):
        fields = {"cmd": 256, "map_id": map_id, "player_id": 1, "map_info": {
            "map_id": map_id, "objs": objects, "players": [
                {"player_id": 1, "group": {"control": HERO}, "move": [{"pos": {"x": 0}}]},
            ],
        }}
        if creator_id is not None:
            fields["creator_id"] = creator_id
        self.packet(9103, fields)

    def markers(self):
        markers = {}
        completion_objects = set()
        for target in self.tracker.snapshot("Replay")["targets"]:
            identity = target["completionObject"]
            if target["distance"] <= 150 and identity not in completion_objects:
                markers[target["label"]] = target
                completion_objects.add(identity)
        return markers

    def test_minimap_feed_covers_the_current_map_and_keeps_linked_locations(self):
        self.enter(
            {"obj_id": 14, "complete": False, "pos": {"x": 30000, "y": 20000, "z": 40000}},
            {"obj_id": 16, "active": True, "pos": {"x": 15000}},
            {"obj_id": 17, "active": True, "complete": False, "pos": {"x": 30000}},
            {"obj_id": 20, "complete": False, "pos": {"x": 125000}},
        )
        targets = self.tracker.snapshot("Replay")["targets"]
        by_label = {target["label"]: target for target in targets}
        self.assertEqual(by_label["Wumi puzzle 14"]["distance"], 500)
        self.assertEqual(by_label["Exploration challenge (type 99) 20"]["distance"], 1250)
        locations = [target["label"] for target in targets if target["completionObject"] == 90]
        self.assertEqual(locations, ["Repair puzzle 17", "Repair puzzle 16"])

    def test_completion_and_nearby_status_follow_server_updates(self):
        self.enter({"obj_id": 12, "complete": True, "state_data": {"complete": False}})
        self.assertFalse(self.markers())

        self.packet(9170, {"data_list": [{"obj_id": 11, "state": "QueryObjState_UnComplete"}]})
        self.assertFalse(self.markers()["Treasure chest 11"]["unverified"])
        self.assertFalse(self.markers()["Treasure chest 11"]["isChallenge"])
        self.assertEqual(self.markers()["Treasure chest 11"]["category"], "chest")
        self.assertEqual(self.markers()["Treasure chest 11"]["distance"], 12)
        self.packet(9133, {"objs": [{"obj": {"obj_id": 11, "complete": True}}]})
        self.assertNotIn("Treasure chest 11", self.markers())

        self.packet(9103, {"cmd": 2, "map_id": 101, "map_info": {"objs": [
            {"obj_id": 12, "active": True, "complete": False, "pos": {"x": 2000}},
            {"obj_id": 15, "active": True, "complete": False},
        ]}})
        self.assertFalse(self.markers()["Kibo puzzle 12"]["unverified"])
        self.assertEqual(self.markers()["Kibo puzzle 12"]["distance"], 20)
        self.assertIn("Treasure chest 15", self.markers())
        self.packet(9400, {"all_sync": True, "finish_plays": [201]})
        self.assertNotIn("Exploration challenge 13", self.markers())
        self.packet(9400, {"del_finish_plays": [201]})
        self.assertFalse(self.markers()["Exploration challenge 13"]["unverified"])

    def test_compass_and_appearances_cover_objects_outside_the_catalog(self):
        self.enter()
        self.packet(11075, {"obj_id": 80})
        self.assertEqual(self.tracker.snapshot("Replay")["unplacedTargets"],
                         [{"label": "Unsolved object 80", "category": "unknown"}])
        self.packet(11064, {"obj": [{"agent_uid": "80", "obj": {
            "obj_id": 80, "obj_type": "FO_Puzzle_Obj", "obj_data": [{
                "cli_battle_data": {"fobj_base_data": {"move_info": {"pos": {"z": 4000}}}},
            }],
        }}]})
        self.assertFalse(self.markers()["World puzzle 80"]["unverified"])
        self.assertEqual(self.markers()["World puzzle 80"]["category"], "puzzle")
        self.packet(11066, {"agent_uid": "80"})
        self.assertNotIn("World puzzle 80", self.markers())

    def test_challenge_subtypes_use_the_catalog_even_before_a_start_packet(self):
        self.enter(
            {"obj_id": 18, "complete": False, "pos": {"x": 1800}},
            {"obj_id": 19, "complete": False, "pos": {"x": 1900}},
            {"obj_id": 20, "complete": False, "pos": {"x": 2000}},
        )
        markers = self.markers()
        self.assertEqual(markers["Torch challenge 18"]["category"], "torch")
        self.assertTrue(markers["Torch challenge 18"]["isChallenge"])
        self.assertEqual(markers["Kibo rescue challenge 19"]["category"], "kibo_rescue")
        self.assertEqual(markers["Exploration challenge (type 99) 20"]["category"], "challenge")

        self.packet(9400, {"finish": [{"play_id": 301}]})
        self.assertNotIn("Torch challenge 18", self.markers())
        self.assertIn("Kibo rescue challenge 19", self.markers())

    def test_teleport_gate_challenges_are_excluded_on_every_map(self):
        settings = json.loads(self.catalog.read_text(encoding="utf-8"))
        gate = {"category": "challenge", "position": [2000, 0, 0], "play_id": 11030, "play_type": 4}
        settings["maps"]["100"] = {
            "1300798": gate,
            "1300800": dict(gate, play_id=11032, position=[3000, 0, 0]),
            "1300801": dict(gate, play_id=11033, play_type=9),
        }
        settings["maps"]["101"]["1300798"] = dict(gate, play_id=20380)
        catalog = self.catalog.with_name("teleport-gates.json")
        catalog.write_text(json.dumps(settings), encoding="utf-8")
        self.tracker = Radar(catalog)

        self.enter(map_id=100)
        self.packet(9400, {"all_sync": True})
        self.packet(11075, {"obj_id": 1300798})
        self.assertEqual(set(self.markers()), {"Torch challenge 1300801"})
        self.assertFalse(self.tracker.snapshot("Replay")["unplacedTargets"])

        self.enter(map_id=101)
        self.packet(11075, {"obj_id": 1300798})
        self.assertNotIn(1300798, {target["completionObject"] for target in self.tracker.snapshot("Replay")["targets"]})

    def test_daily_coffer_follows_world_position_and_opening_packet(self):
        coffer = {"obj_id": 10000177, "active": True, "next_time": 1796414402,
                  "pos": {"x": 1800, "y": 200, "z": 1000}, "expand_data": {"dynamic_obj": {
                      "spawner_id": 50060, "refresh_pos_id": 101008, "source_type": "DOST_WORLD_REFRESH",
                  }}}
        mimic = dict(coffer, obj_id=10000178, expand_data={"dynamic_obj": {
            "spawner_id": 50022, "source_type": "DOST_WORLD_REFRESH",
        }})
        unplaced = {key: value for key, value in coffer.items() if key != "pos"}
        self.enter(coffer, mimic, dict(unplaced, obj_id=10000179))
        label = "Daily treasure chest 10000177"
        marker = self.markers()[label]
        self.assertEqual(marker["category"], "daily_coffer")
        self.assertFalse(marker["unverified"])
        self.assertEqual((marker["x"], marker["y"], marker["z"]), (1800, 200, 1000))
        self.assertNotIn("Daily treasure chest 10000178", self.markers())
        self.assertEqual(self.tracker.snapshot("Replay")["unplacedTargets"],
                         [{"label": "Daily treasure chest 10000179", "category": "daily_coffer"}])

        self.packet(9133, {"objs": [{"obj": {"obj_id": 10000177, "active": False, "complete": True}}]})
        self.assertNotIn(label, self.markers())
        self.packet(9103, {"cmd": 47, "map_id": 101, "map_info": {
            "objs": [dict(coffer, active=True, next_time=1796500802, pos={"x": 4400})],
        }}, timestamp_ns=1796414402 * 1_000_000_000)
        self.assertEqual(self.markers()[label]["x"], 4400)
        self.assertTrue(self.packet(11074, {}, timestamp_ns=1796500802 * 1_000_000_000))
        self.assertNotIn(label, self.markers())
        self.enter(map_id=100)
        self.assertNotIn(label, self.markers())

    def test_radar_tracks_world_and_search_eggs_with_special_kibos(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        egg_id = 10000186
        egg = {"obj_id": egg_id, "active": True, "next_time": 1800000000, "pos": {"x": 1400},
               "expand_data": {"dynamic_obj": {"spawner_id": 550001, "source_type": "DOST_WORLD_REFRESH"}}}
        self.enter(egg, {"obj_id": 2100014, "active": True}, map_id=100)
        self.packet(9126, {"special_monsters": [{"map_id": 100, "obj_id": 57, "pos": {"z": 1200}}]})
        self.packet(9103, {"cmd": 19, "map_id": 100, "map_info": {"players": [
            {"player_id": 2, "group": {"control": str((0x0100 << 48) | 42)}, "move": [{"pos": {"x": 900}}]},
        ]}})
        snap = self.tracker.snapshot("Replay")
        self.assertNotIn("players", snap)
        self.assertFalse(self.tracker._peer_positions)
        self.assertEqual(snap["player"]["x"], 0)
        by_label = {target["label"]: target for target in snap["targets"]}
        self.assertEqual(by_label["Kibo 57:0"]["category"], "special_kibo")
        eggs = {target["completionObject"]: target for target in snap["targets"] if target["category"] == "kibo_egg"}
        self.assertEqual(eggs[egg_id]["x"], 1400)
        self.assertEqual(eggs[2100014]["x"], 11878)
        self.assertEqual(eggs[egg_id]["label"], "普通的恩赞奇波蛋")
        self.assertEqual(eggs[egg_id]["label"], eggs[2100014]["label"])
        self.assertNotEqual(eggs[egg_id]["markerId"], eggs[2100014]["markerId"])
        self.assertNotIn(2100020, eggs)

        self.packet(11077, {"search_type": 3}, direction=1)
        self.packet(9133, {"objs": [{"obj": {"obj_id": egg_id, "active": False, "complete": True}}]})
        self.packet(11077, {"results": [
            {"obj_id": egg_id, "search_type": 1, "pos": {"x": 1400}},
            {"obj_id": 10000200, "search_type": 1, "pos": {"z": 6400}},
        ]})
        targets = {target["completionObject"]: target for target in self.tracker.snapshot("Replay")["targets"]
                   if target["category"] == "kibo_egg"}
        self.assertNotIn(egg_id, targets)
        self.assertEqual(targets[10000200]["label"], "Kibo egg")

        self.packet(11077, {"search_type": 1}, direction=1)
        self.packet(9100, {"map_id": 101}, direction=1)
        self.assertFalse(self.tracker.snapshot("Replay")["targets"])
        self.enter(map_id=101)
        self.packet(11077, {"results": [{"obj_id": 10000200, "search_type": 1, "pos": {"z": 6400}}]})
        self.assertFalse(any(target.get("markerId") == "egg:10000200"
                             for target in self.tracker.snapshot("Replay")["targets"]))

    def test_egg_name_follows_spawner_changes_and_does_not_leak_across_respawn(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        egg_id = 10000223
        self.enter(map_id=101)

        def set_spawner(spawner, next_time):
            self.packet(9200, {"map_id": 101, "objs": [{"obj_id": egg_id, "active": True,
                "next_time": next_time, "pos": {"x": 1400}, "expand_data": {"dynamic_obj": {"spawner_id": spawner}}}]})

        def search(at):
            self.packet(11077, {"search_type": 1}, direction=1, timestamp_ns=at)
            self.packet(11077, {"results": [{"obj_id": egg_id, "search_type": 1, "pos": {"x": 1400}}]}, timestamp_ns=at)

        search(1_000_000_000)
        original = self.markers()["Kibo egg"]["markerId"]
        set_spawner(550023, 10)
        search(2_000_000_000)
        self.assertEqual(self.markers()["普通奇波蛋·风"]["markerId"], original)
        search(11_000_000_000)
        self.assertEqual(self.markers()["Kibo egg"]["markerId"], original)
        set_spawner(550019, 20)
        self.assertEqual(self.markers()["稀有的丰壤奇波蛋"]["markerId"], original)
        self.assertEqual(self.markers()["稀有的丰壤奇波蛋"]["eggRarity"], "rare")
        set_spawner(550012, 20)
        self.assertEqual(self.markers()["闪耀的奇波蛋·火"]["eggRarity"], "higher")
        set_spawner(550030, 20)
        self.assertEqual(self.markers()["奇特的奇波蛋·火"]["markerId"], original)
        self.assertEqual(self.markers()["奇特的奇波蛋·火"]["eggRarity"], "higher")
        set_spawner(550018, 20)
        self.assertEqual(self.markers()["普通的丰壤奇波蛋"]["markerId"], original)
        self.assertNotIn("eggRarity", self.markers()["普通的丰壤奇波蛋"])

    def test_story_egg_stays_hidden_in_world_sync_and_egg_search(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        self.enter({"obj_id": 600540, "active": True}, map_id=100)

        def eggs():
            return {row["completionObject"]: row["label"] for row in self.tracker.snapshot("Replay")["targets"]
                    if row["category"] == "kibo_egg"}

        self.assertNotIn(600540, eggs())
        self.packet(11077, {"search_type": 1}, direction=1)
        self.packet(11077, {"results": [
            {"obj_id": 600540, "search_type": 1, "pos": {"x": 100}},
            {"obj_id": 2100026, "search_type": 1, "pos": {"x": 200}},
        ]})
        self.assertEqual(eggs(), {2100026: "火花雀蛋"})

    def test_ecology_nests_are_visible_before_spawn_and_use_completion_from_login(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        key = 100013
        gadoli = 100027
        marker_id = f"ecology-egg:{key}"
        gadoli_id = f"ecology-egg:{gadoli}"

        def markers():
            return {row.get("markerId"): row for row in self.tracker.snapshot("Replay")["targets"]}

        def group(expiry):
            return {"map_id": 100, "group_id": 10001, "id_list": [key, gadoli], "next_time": expiry}

        def sync(step, **fields):
            event = {"id": key, "template_id": 1003, "step": step, **fields}
            self.packet(9190, {"event_data": [event]})

        self.packet(9190, {"group_data": [group(60)], "event_data": [
            {"id": gadoli, "template_id": 1022, "status": 1},
        ]})
        self.enter(map_id=100)
        self.assertEqual(markers()[marker_id]["label"], "小浮蝶蛋")
        self.assertNotIn(gadoli_id, markers())
        self.assertNotIn("ecology-egg:100002", markers())
        sync(4)
        self.assertEqual(markers()[marker_id]["label"], "小浮蝶蛋")
        sync(5, template_id=2004)
        self.assertNotIn(marker_id, markers())
        sync(5)
        egg = markers()[marker_id]
        self.assertEqual((egg["label"], egg["category"], egg["x"]),
                         ("小浮蝶蛋", "kibo_egg", -64249.6))
        self.enter(map_id=101)
        self.assertNotIn(marker_id, markers())
        self.enter(map_id=100)
        self.assertIn(marker_id, markers())
        self.packet(9190, {"group_data": [group(60)], "event_data": [{"id": gadoli, "template_id": 1022}]})
        self.assertNotIn(gadoli_id, markers())
        sync(5, status=1)
        self.assertNotIn(marker_id, markers())
        self.packet(9190, {"group_data": [group(120)]})
        self.assertEqual(markers()[gadoli_id]["label"], "加多利蛋")
        self.assertEqual(markers()[marker_id]["label"], "小浮蝶蛋")
        self.packet(9190, {"del_event": [key]})
        self.assertNotIn(marker_id, markers())
        self.packet(9190, {}, timestamp_ns=120_000_000_000)
        self.assertNotIn(gadoli_id, markers())

    def test_plugin_loaded_during_capture_restores_world_immediately(self):
        message = self.parser.message_class(2, 9103)()
        body = ParseDict({"cmd": 256, "map_id": 101, "player_id": 1, "map_info": {
            "map_id": 101, "players": [
                {"player_id": 1, "group": {"control": HERO}, "move": [{"pos": {"x": 0}}]},
            ],
        }}, message).SerializeToString()
        event = next(packet_events([Frame(RECORD, 1, 0, 2, 9103, 1, body)], self.parser))
        log = self.catalog.with_name("packets-20261209-current.jsonl")
        log.write_text(json.dumps(event, separators=(",", ":")) + "\n", encoding="utf-8")
        with patch.dict(os.environ, {"AZUR_PACKET_LOG": str(log)}), \
                patch.object(sys, "argv", ["parser"]):
            plugin = self.load_radar_plugin()
        self.assertEqual(plugin.model.map_id, 101)
        self.assertEqual(plugin.model.player_id, 1)
        self.assertIsNone(plugin._history)

    def test_late_reload_recovers_ecology_and_keeps_completions_during_diagnostic_buffering(self):
        self.catalog = REPO / "puzzle-catalog.json"

        def record(sequence, code, fields):
            body = ParseDict(fields, self.parser.message_class(2, code)()).SerializeToString()
            frame = Frame(RECORD, sequence, 0, 2, code, sequence * 1_000_000_000, body)
            event = next(packet_events([frame], self.parser))
            return frame, dict(event, sequence=event["sequence"] + 200)

        group, _ = record(1, 9190, {
            "group_data": [{"map_id": 100, "group_id": 10001, "next_time": 60,
                            "id_list": [100002, 100013, 100027]}],
            "event_data": [{"id": 100027, "template_id": 1022, "status": 1}],
        })
        entered, _ = record(2, 9103, {"cmd": 256, "map_id": 100, "player_id": 1, "map_info": {
            "map_id": 100, "players": [{"player_id": 1, "group": {"control": HERO},
                                       "move": [{"pos": {"x": 0}}]}],
        }})
        anchor, anchor_event = record(3, 9103, {"cmd": 1, "map_id": 100})
        _, completion = record(4, 9190, {"event_data": [{"id": 100013, "template_id": 1003, "status": 1}]})
        _, later = record(5, 9103, {"cmd": 1, "map_id": 100})
        with TemporaryDirectory() as directory, patch.object(sys, "argv", ["parser", "--diagnostic-capture-dir", directory]):
            path = Path(directory) / "diagnostic-20261208-210515-example.capture"
            with path.open("wb") as stream:
                for frame in (group, entered):
                    write_capture_frame(stream, frame)
            plugin = self.load_radar_plugin()
            plugin.dispatch(anchor_event)
            plugin.dispatch(completion)
            self.assertIsNotNone(plugin._history)
            with path.open("ab") as stream:
                write_capture_frame(stream, anchor)
            plugin._history_retry_at = 0
            plugin.dispatch(later)

        targets = plugin.model.snapshot("Live capture")["targets"]
        self.assertEqual(plugin.model.map_id, 100)
        self.assertEqual([row["markerId"] for row in targets if row.get("markerId", "").startswith("ecology-egg:")],
                         ["ecology-egg:100002"])

    def test_dynamic_chest_monster_name_before_appearance(self):
        self.tracker = self.load_radar_plugin().model
        group = {"monsters": [{}], "world_indexes": [0]}
        dynamic = {"spawner_id": 50022, "expand_id": 3861, "source_type": "DOST_WORLD_REFRESH"}
        obj = {"obj_id": 10000560, "active": True, "time": 100, "pos": {"x": -41858},
               "expand_data": {"battle_group": group, "dynamic_obj": dynamic}}
        self.enter(obj, map_id=100)
        snap = self.tracker.snapshot("Replay")
        marker, = [row for row in snap["targets"] if row["category"] == "daily_coffer"]
        self.assertFalse(snap["kiboCandidates"])
        self.assertIn({"speciesId": 500602, "count": 1}, snap["kiboCounts"])
        self.assertEqual(marker["label"], "宝箱怪")
        group.update(special_type=2, special_index=0)
        for time, expected in [(100, "宝箱怪 (Shiny)"), (100, "宝箱怪 (Shiny)"),
                               (200, "Kibo 10000560:0 (Shiny)")]:
            self.packet(9103, {"map_id": 100, "map_info": {"objs": [dict(obj, time=time)]}})
            snap = self.tracker.snapshot("Replay")
            self.assertFalse(snap["kiboCandidates"])
            marker, = [row for row in snap["targets"] if row["category"] == "special_kibo"]
            self.assertEqual(marker["label"], expected)
            self.assertEqual(bool(marker.get("alsoDailyCoffer")), expected.startswith("宝箱怪"))
            self.assertFalse(any(row["category"] == "daily_coffer" for row in snap["targets"]))
            obj["expand_data"].pop("dynamic_obj", None)

    def test_daily_chest_monster_dynamic_sync_and_removal(self):
        self.tracker = self.load_radar_plugin().model
        self.enter(map_id=101)
        obj = {"obj_id": 10000560, "active": True, "pos": {"x": 1500}, "expand_data": {
            "battle_group": {"world_indexes": [0], "monsters": [{}]},
            "dynamic_obj": {"spawner_id": 50022, "expand_id": 3863, "source_type": "DOST_WORLD_REFRESH"}}}
        def categories():
            return [row["category"] for row in self.tracker.snapshot("Replay")["targets"]
                    if row["label"] == "宝箱怪"]

        self.packet(9200, {"map_id": 101, "objs": [obj]})
        self.assertEqual(categories(), ["daily_coffer"])
        self.packet(9103, {"map_id": 101, "map_info": {"objs": [obj]}})
        self.assertEqual(categories(), ["daily_coffer"])
        self.packet(9200, {"map_id": 101, "objs": [{"obj_id": 10000560, "active": False, "complete": True}]})
        self.assertFalse(categories())

    def test_special_kibo_name_uses_the_selected_random_group_before_appearance(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json", REPO / "encounter-locations.json",
                             kibo_catalog=(REPO / "kibo-catalog.json").read_bytes())
        self.enter(map_id=101)
        obj_id = 6500461
        marker_id = f"kibo:object:{obj_id}:1"
        chosen_group = {"type": 0, "group_id": 6142}

        def report(time, **group):
            self.packet(9103, {"cmd": 1, "map_id": 101, "map_info": {"objs": [{
                "obj_id": obj_id, "active": True, "time": time, "expand_data": {"random_battle_group": {
                    "world_indexes": [0, 1, 2], "special_index": 1, "special_type": 4, **group,
                }},
            }]}})

        def name():
            targets = self.tracker.snapshot("Replay")["targets"]
            return next(target["label"] for target in targets if target.get("markerId") == marker_id)

        report(100, random_groups=[chosen_group])
        self.assertEqual(name(), "幽幽稻草人 (Star-color)")
        report(100)
        self.assertEqual(name(), "幽幽稻草人 (Star-color)")
        report(200)
        self.assertEqual(name(), f"Kibo {obj_id}:1 (Star-color)")
        report(200, random_groups=[chosen_group, {"type": 0, "group_id": 99999}])
        self.assertEqual(name(), f"Kibo {obj_id}:1 (Star-color)")

    def test_books_use_world_progress_and_disappear_on_pickup_or_read(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")

        def books():
            return {row["label"]: row for row in self.tracker.snapshot("Replay")["targets"]
                    if row["category"] == "book"}

        self.enter(map_id=100, creator_id=1)
        self.assertFalse(books())
        self.assertIn("Some book read statuses are unknown", self.tracker.snapshot("Replay")["status"])
        self.packet(9103, {"map_id": 100, "map_info": {"objs": [{"obj_id": 903211, "active": True}]}})
        self.assertNotIn("Book 10004", books())
        self.packet(9170, {"data_list": [{"obj_id": 903211, "state": "QueryObjState_UnComplete"}]})
        self.assertIn("Book 10004", books())
        self.packet(9103, {"cmd": 5, "map_id": 100, "map_info": {"objs": [
            {"obj_id": 903455, "active": False, "complete": True},
        ]}})
        self.assertIn("Book 10004", books())
        self.assertFalse(books()["Book 10004"]["unverified"])
        self.assertNotIn("Book 10005", books())
        self.assertNotIn("Book 10032", books())
        self.assertFalse({"Book 10029", "Book 10030", "Book 10031"} & books().keys())
        self.packet(9133, {"objs": [{"obj": {"obj_id": 903211, "active": False, "complete": True}}]})
        self.assertNotIn("Book 10004", books())

        self.assertIn("Book 10008", books())
        self.packet(11027, {"book_id": [10008]}, direction=1)
        self.assertIn("Book 10008", books())
        self.packet(11027, {"book_id": [10008]})
        self.assertNotIn("Book 10008", books())
        self.enter(map_id=101, creator_id=1)
        self.assertFalse(books())
        self.enter(map_id=100, creator_id=1)
        self.assertNotIn("Book 10004", books())
        self.assertNotIn("Book 10005", books())
        self.assertNotIn("Book 10008", books())
        self.assertIn("Book 10019", books())

        self.tracker.consume({"kind": "capture_gap", "dropped": 0})
        self.enter(map_id=100, creator_id=1)
        self.assertNotIn("Book 10004", books())
        self.assertNotIn("Book 10005", books())
        self.assertNotIn("Book 10008", books())
        self.assertIn("Book 10019", books())
        self.tracker.consume({"kind": "capture_gap", "dropped": 2, "sequence": 30})
        self.enter(map_id=100, creator_id=1)
        self.assertFalse(books())

    def test_story_book_appears_after_its_task_and_disappears_when_acquired(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")

        def letter():
            return [row for row in self.tracker.snapshot("Replay")["targets"] if row["label"] == "Book 10032"]

        self.enter(map_id=100)
        self.packet(9103, {"cmd": 5, "map_id": 100, "map_info": {"objs": [
            {"obj_id": 903455, "complete": True},
        ]}})
        self.assertFalse(letter())
        self.packet(9853, {"task_records": [{"task_id": 106019, "count": 1}]})
        marker, = letter()
        self.assertEqual(marker["x"], -64732.5)
        self.assertFalse(marker["unverified"])

        self.packet(9853, {"del_task_records": [106019]})
        self.assertFalse(letter())
        self.packet(9853, {"task_records": [{"task_id": 106019, "count": 1}]})
        self.assertTrue(letter())
        self.packet(11025, {"infos": [{"book_id": 10032, "book_state": 0}]})
        self.assertFalse(letter())
        self.enter(map_id=101)
        self.enter(map_id=100)
        self.assertFalse(letter())

    def test_books_load_progress_from_the_log_matching_the_current_capture(self):
        self.catalog.write_bytes((REPO / "puzzle-catalog.json").read_bytes())

        def packet(sequence, timestamp, code, message_type, fields):
            return {"kind": "packet", "direction": 2, "message_id": code, "type": message_type,
                    "sequence": sequence, "timestamp_ns": timestamp, "fields": fields}

        current = packet(6, 60, 9103, "WorldMapNotify", {"cmd": 256, "map_id": 100, "player_id": 1,
            "creator_id": 1, "map_info": {"players": [
                {"player_id": 1, "group": {"control": HERO}, "move": [{"pos": {"x": 0}}]},
            ]}})
        progress = packet(2, 40, 9103, "WorldMapNotify", {"cmd": 5, "map_id": 100, "map_info": {"objs": [
            {"obj_id": 903455, "active": False, "complete": True},
        ]}})
        pickup = packet(3, 50, 9133, "SCWorldMapObjInteract", {"objs": [
            {"obj": {"obj_id": 903211, "active": False, "complete": True}},
        ]})
        task = packet(4, 52, 9853, "SCTaskSync", {"task_records": [{"task_id": 106019, "count": 1}]})
        collected = packet(5, 55, 11025, "SCReadHandbookInfoSync", {"infos": [{"book_id": 10019}]})
        later = packet(7, 70, 11027, "ReadHandbookId", {"book_id": [10008]})
        log = self.catalog.with_name("packets-20261205-current.jsonl")
        earlier = current | {"sequence": 1}
        log.write_text("\n".join(map(json.dumps, (earlier, progress, pickup, task, collected, current, later))) + "\n",
                       encoding="utf-8")
        unrelated = self.catalog.with_name("packets-20261206-other.jsonl")
        unrelated.write_text(json.dumps(current | {"timestamp_ns": 75}) + "\n", encoding="utf-8")

        with patch.object(sys, "argv", ["analyze_capture", "--packet-log-dir", str(self.catalog.parent)]):
            plugin = self.load_radar_plugin()
            plugin.dispatch(current)
        books = {row["label"]: row for row in plugin.model.snapshot("Live")["targets"] if row["category"] == "book"}
        self.assertNotIn("Book 10004", books)
        self.assertNotIn("Book 10005", books)
        self.assertNotIn("Book 10019", books)
        self.assertFalse(books["Book 10032"]["unverified"])
        self.assertFalse(books["Book 10008"]["unverified"])

    def test_world_group_uses_the_bundled_anchor_until_live_positions_arrive(self):
        self.tracker = self.load_radar_plugin().model
        slot = {"special_type": 2, "special_index": 1, "world_indexes": [0, 1, 2]}
        group = {"obj_id": 4500080, "expand_data": {"battle_group": slot}}
        dynamic = {"obj_id": 10000100, "pos": {"x": 4500}, "expand_data": {"random_battle_group": slot}}
        label = "兔耳鳐 (Shiny)"

        def kibos():
            return {row["label"]: (row["x"], row["y"], row["z"])
                    for row in self.tracker.snapshot("Replay")["targets"] if row["category"] == "special_kibo"}

        self.enter(group, dynamic, {"obj_id": 4500081, "active": True}, map_id=100)
        self.assertEqual(kibos(), {label: (-33343, 12659, -50990), "Kibo 10000100:1 (Shiny)": (4500, 0, 0)})
        self.packet(11077, {"search_type": 2}, direction=1)
        self.packet(11077, {"results": [
            {"obj_id": 4500080, "special_type": 2, "search_type": 2, "pos": {"x": 5000}},
        ]})
        self.assertEqual(kibos()[label], (5000, 0, 0))
        self.packet(11063, {"obj": {"obj_id": 4500080, "obj_data": [
            {"obj_index": 1, "cli_battle_data": {"unit_id": "3001", "fobj_base_data": {
                "move_info": {"pos": {"x": 5100}},
            }}},
        ]}})
        self.assertEqual(kibos()[label], (5100, 0, 0))
        self.packet(9103, {"map_id": 100, "map_info": {"objs": [
            {"obj_id": 4500080, "expand_data": {"battle_group": dict(slot, world_indexes=[0, 2])}},
        ], "del_objs": [10000100]}})
        self.assertFalse(kibos())

        self.enter(group, map_id=101)
        self.assertFalse(kibos())
        self.assertIn({"label": "Kibo 4500080:1 (Shiny)", "category": "special_kibo", "markerId": "kibo:object:4500080:1"},
                      self.tracker.snapshot("Replay")["unplacedTargets"])

    def test_fixed_special_kibos_survive_reload_and_map_visits_until_the_group_updates(self):
        previous = self.load_radar_plugin()
        self.tracker = previous.model
        slot = {"special_type": 2, "world_indexes": [0], "monsters": [{}]}
        group = {"obj_id": 4500080, "expand_data": {"battle_group": slot}}
        label = "兔耳鳐 (Shiny)"

        def kibos():
            return {row["label"]: row for row in self.tracker.snapshot("Replay")["targets"]
                    if row["category"] == "special_kibo"}

        self.enter(group, map_id=100, creator_id=1)
        self.assertNotIn("lastSeen", kibos()[label])
        previous.dispatch({"kind": "capture_gap", "dropped": 0})
        updated = self.load_radar_plugin()
        updated.restore(previous)
        self.tracker = updated.model
        self.assertTrue(kibos()[label]["lastSeen"])

        self.enter(map_id=101, creator_id=1)
        self.assertFalse(kibos())
        self.enter(map_id=100, creator_id=1)
        self.assertTrue(kibos()[label]["lastSeen"])
        self.packet(9103, {"map_id": 100, "map_info": {"objs": [
            {"obj_id": 4500080, "expand_data": {"battle_group": {"monsters": [{}], "world_indexes": [0]}}},
        ]}})
        self.assertFalse(kibos())
        self.enter(map_id=101, creator_id=1)
        self.enter(map_id=100, creator_id=1)
        self.assertFalse(kibos())

        self.enter(group, map_id=100, creator_id=1)
        self.assertIn(label, kibos())
        self.packet(9103, {"map_id": 100, "map_info": {"objs": [dict(group, complete=True)]}})
        self.assertFalse(kibos())

    def test_wild_kibo_candidates_follow_live_appearance_movement_and_removal(self):
        self.tracker = self.load_radar_plugin().model
        self.enter(map_id=100)

        def appearance(index, pack):
            return {
                "obj_index": index, "cli_battle_data": {
                    "unit_id": str(3001 + index), "mon_base_data": {"enemy_pack": pack},
                    "fobj_base_data": {"hp": 120, "move_info": {"pos": {"x": 1200 + index}}},
                },
            }

        self.packet(11064, {"obj": [{"agent_uid": "51", "obj": {
            "obj_type": "FO_Monster", "obj_id": 910, "obj_data": [
                appearance(0, 310016), appearance(1, 310016), appearance(2, 10310016),
                appearance(3, 99999999),
            ],
        }}]})

        def candidates():
            return {row["markerId"]: row for row in self.tracker.snapshot("Replay").get("kiboCandidates", ())}

        first, second = "kibo:object:910:0", "kibo:object:910:1"
        self.assertEqual(set(candidates()), {first, second})
        self.assertEqual(candidates()[first]["speciesId"], 500045)
        self.assertEqual(candidates()[first]["label"], "幻蝶")
        self.assertTrue(self.packet(11074, {"move_msg": {"map_id": 100, "move": [
            {"uuid": "3001", "info": {"pos": {"x": 1475}, "timestamp": "100"}},
        ]}}))
        self.assertEqual(candidates()[first]["x"], 1475)
        self.packet(10714, {"success": True, "tar_id": "3001"})
        self.assertEqual(set(candidates()), {second})
        self.packet(11066, {"agent_uid": "51"})
        self.assertFalse(candidates())
        self.packet(11074, {"move_msg": {"map_id": 100, "move": [
            {"uuid": "3002", "info": {"pos": {"x": 1500}, "timestamp": "101"}},
        ]}})
        self.assertFalse(candidates())
        self.enter(map_id=101)
        self.assertFalse(candidates())

    def test_kibo_labels_use_reported_special_traits_and_keep_one_marker_per_slot(self):
        with patch.dict("os.environ", {"AZUR_PROMILIA_LANGUAGE": "zh-CN"}):
            self.tracker = self.load_radar_plugin().model
        self.enter({"obj_id": 911, "expand_data": {"battle_group": {
            "special_type": 3, "special_index": 1, "world_indexes": [0, 1],
            "monsters": [{"id": 310016, "uid": "3010", "move": {"pos": {"x": 1300}}},
                         {"id": 310016, "uid": "3011", "move": {"pos": {"x": 1400}}}],
        }}}, {"obj_id": 912, "expand_data": {"random_battle_group": {"special_type": 5}}}, map_id=100)
        self.packet(11077, {"search_type": 2}, direction=1)
        self.packet(11077, {"results": [
            {"obj_id": 912, "search_type": 2, "special_type": 5, "pet_id": 500045, "pos": {"x": 2100}},
        ]})
        self.packet(9126, {"special_monsters": [
            {"obj_id": 913, "map_id": 100, "special_type": 1, "pet_id": 500045},
        ]})
        snap = self.tracker.snapshot("Replay")
        special = {row["markerId"]: row["label"] for row in snap["targets"] + snap["unplacedTargets"]
                   if row["category"] == "special_kibo"}
        self.assertEqual(special, {"kibo:object:911:1": "幻蝶 (异色, 闪光)",
                                   "kibo:object:912:0": "幻蝶 (星彩, 闪光)",
                                   "kibo:object:913:0": "幻蝶 (异色)"})
        self.assertEqual([row["markerId"] for row in snap["kiboCandidates"]], ["kibo:object:911:0"])

    def test_relocated_rare_kibo_ignores_template_position_but_accepts_live_movement(self):
        for trait in (0, 2):
            self.tracker = self.load_radar_plugin().model
            group = {"world_indexes": [0], "monsters": [{}], "special_type": trait}
            self.enter({"obj_id": 200281, "active": True, "expand_data": {"battle_group": group},
                        "pos": {"x": -6595, "y": 25231, "z": 24750}}, map_id=101)

            def location():
                marker, = [row for row in self.tracker.snapshot("Replay")["targets"]
                           if row["label"].startswith("绒心布里尼")]
                return marker["x"], marker["y"], marker["z"]

            spawn = (-6595, 25231, 24750)
            self.assertEqual(location(), spawn)
            for point in ((37207, 23318, 59388), (-6500, 25231, 24800)):
                battle = {"unit_id": "3001", "mon_base_data": {"enemy_pack": 310385},
                          "fobj_base_data": {"hp": 120, "move_info": {"pos": dict(zip("xyz", point))}}}
                self.packet(11064, {"obj": [{"agent_uid": "80", "obj": {
                    "obj_type": "FO_Monster", "obj_id": 200281,
                    "obj_data": [{"obj_index": 0, "cli_battle_data": battle}],
                }}]})
                self.assertEqual(location(), spawn if point[0] == 37207 else point)
            self.packet(10714, {"success": True, "tar_id": "3001"})
            self.assertFalse(any(row["label"].startswith("绒心布里尼")
                                 for row in self.tracker.snapshot("Replay")["targets"]))

    def test_rare_species_are_automatic_and_special_traits_take_precedence(self):
        for map_id, obj_id, group_id, name in (
            (100, 200940, 3230, "星云伊欧"), (101, 200281, 3231, "绒心布里尼")
        ):
            self.tracker = self.load_radar_plugin().model
            self.enter(map_id=map_id)
            for trait in (None, 1, 2, 3, 4, 5):
                group = {"world_indexes": [0]}
                if trait:
                    group.update(special_type=trait, special_index=0)
                obj = {"obj_id": obj_id, "active": True, "pos": {"x": 1200},
                       "expand_data": {"battle_group": group}}
                self.packet(9103, {"map_id": map_id, "map_info": {"objs": [obj]}})
                snap = self.tracker.snapshot("Replay")
                marker, = [row for row in snap["targets"] if row["category"] == "special_kibo"]
                self.assertEqual(marker["label"].split(" (")[0], name)
                self.assertEqual(" (" in marker["label"], bool(trait))
                self.assertEqual(marker.get("normalRareKibo", False), not trait)
                self.assertFalse(snap["kiboCandidates"])
                self.assertFalse(snap["kiboCounts"])
            random = {"obj_id": 234, "active": True, "pos": {"x": 2500},
                      "expand_data": {"random_battle_group": {"world_indexes": [0],
                          "random_groups": [{"type": 0, "group_id": group_id}]}}}
            self.packet(9103, {"map_id": map_id, "map_info": {"del_objs": [obj_id], "objs": [random]}})
            marker, = [row for row in self.tracker.snapshot("Replay")["targets"]
                       if row["category"] == "special_kibo"]
            self.assertEqual(marker["label"], name)
            self.assertTrue(marker["normalRareKibo"])

    def test_tracked_kibo_uses_a_fixed_roster_before_appearance_and_refines_its_position(self):
        self.tracker = self.load_radar_plugin().model
        obj_id = 4500038

        def candidates():
            return self.tracker.snapshot("Replay").get("kiboCandidates", [])

        def counts():
            return self.tracker.snapshot("Replay").get("kiboCounts", [])

        self.enter({"obj_id": obj_id, "active": True}, map_id=100)
        self.assertFalse(candidates())
        self.assertFalse(counts())
        group = {"obj_id": obj_id, "active": True, "expand_data": {"battle_group": {
            "world_indexes": [0, 1], "monsters": [{}, {}],
        }}}
        self.packet(9103, {"map_id": 100, "map_info": {"objs": [group]}})
        marker, = candidates()
        self.assertEqual((marker["label"], marker["speciesId"]), ("嘟噜", 500132))
        self.assertTrue(marker["groupLocation"])
        self.assertEqual((marker["x"], marker["z"]), (-21997.5, -59808.5))
        self.assertEqual(counts(), [{"speciesId": 500132, "count": 2}])

        self.packet(11064, {"obj": [{"agent_uid": "80", "obj": {
            "obj_type": "FO_Monster", "obj_id": obj_id, "obj_data": [{
                "obj_index": 1, "cli_battle_data": {
                    "unit_id": "3001", "mon_base_data": {"enemy_pack": 310103},
                    "fobj_base_data": {"hp": 120, "move_info": {"pos": {"x": 2700}}},
                },
            }],
        }}]})
        marker, = candidates()
        self.assertNotIn("groupLocation", marker)
        self.assertEqual(marker["x"], 2700)
        self.assertEqual(counts(), [{"speciesId": 500132, "count": 2}])
        self.packet(10714, {"success": True, "tar_id": "3001"})
        marker, = candidates()
        self.assertTrue(marker["groupLocation"])
        self.assertEqual(counts(), [{"speciesId": 500132, "count": 1}])
        self.packet(9103, {"map_id": 100, "map_info": {"del_objs": [obj_id]}})
        self.assertFalse(candidates())
        self.assertFalse(counts())
        self.enter(map_id=101)
        self.assertFalse(candidates())
        self.assertFalse(counts())

    def test_timed_respawn_restores_wild_kibos_with_the_same_unit_ids(self):
        self.tracker = self.load_radar_plugin().model
        obj_id, unit = 6101174, "216172782119884982"
        group = {"obj_id": obj_id, "active": True, "time": 100, "expand_data": {"battle_group": {
            "world_indexes": [0], "monsters": [{"id": 310016}],
        }}}
        appearance = {"obj": [{"agent_uid": "80", "obj": {
            "obj_type": "FO_Monster", "obj_id": obj_id, "obj_data": [{
                "obj_index": 0, "cli_battle_data": {
                    "unit_id": unit, "mon_base_data": {"enemy_pack": 310016},
                    "fobj_base_data": {"hp": 5749, "move_info": {"pos": {"x": 1300}}},
                },
            }],
        }}]}

        def reply(command, obj):
            self.packet(9103, {"cmd": command, "map_id": 100, "map_info": {"objs": [obj]}})

        def candidates():
            return self.tracker.snapshot("Replay")["kiboCandidates"]

        self.enter(group, map_id=100)
        self.packet(11064, appearance)
        self.assertEqual(candidates()[0]["markerId"], "kibo:object:6101174:0")
        self.packet(10009, {"infos": [{"uuid": unit, "hp": 0, "alive_state": 1}]})
        reply(4, dict(group, active=False, time=120, next_time=720))
        reply(38, group)
        self.packet(11064, appearance)
        self.assertFalse(candidates())

        refresh = dict(group, time=720, next_time=1320)
        reply(38, refresh)
        self.assertTrue(candidates()[0]["groupLocation"])
        self.packet(11064, appearance)
        marker, = candidates()
        self.assertEqual((marker["label"], marker["x"]), ("幻蝶", 1300))
        self.assertNotIn("groupLocation", marker)

        self.packet(10714, {"success": True, "tar_id": unit})
        reply(38, refresh)
        self.packet(11064, appearance)
        self.assertFalse(candidates())

    def test_world_roster_excludes_the_special_slot_and_inactive_or_nonwild_members(self):
        self.tracker = self.load_radar_plugin().model
        group = {"obj_id": 6600005, "active": True, "expand_data": {"battle_group": {
            "world_indexes": [0, 1], "special_index": 1, "special_type": 4,
        }}}
        dynamic = {"obj_id": 234, "active": True, "pos": {"x": 12500}, "expand_data": {"random_battle_group": {
            "world_indexes": [0, 1, 2], "monsters": [
                {"id": 310016, "enemy_pack": 310016}, {"id": 310016, "enemy_pack": 10310016},
                {"id": 310016, "enemy_pack": 310016, "hp": 0},
            ],
        }}}
        self.enter(group, dynamic, dict(dynamic, obj_id=235, pos=None),
                   {"obj_id": 6600178, "active": False, "expand_data": group["expand_data"]}, map_id=101)
        snap = self.tracker.snapshot("Replay")
        species = {(row["speciesId"], row["markerId"]) for row in snap["kiboCandidates"]}
        self.assertEqual(species, {(500187, "kibo:group:6600005:500187"), (500045, "kibo:group:234:500045")})
        self.assertEqual({row["speciesId"]: row["count"] for row in snap["kiboCounts"]}, {500187: 1, 500045: 2})
        self.assertTrue(any(row["category"] == "special_kibo" for row in snap["targets"]))

    def test_search_places_a_special_group_before_the_slot_roster_arrives(self):
        self.tracker = self.load_radar_plugin().model
        self.enter(map_id=101)
        result = {"obj_id": 6600005, "search_type": 2, "special_type": 4, "pet_id": 0, "pos": {"x": 9750}}
        reply = {"search_type": 3, "results": [result]}
        request = {"search_type": 3, "search_range": 100, "search_count": 3}

        def special():
            return [row for row in self.tracker.snapshot("Replay")["targets"] if row["category"] == "special_kibo"]

        self.packet(11077, reply)
        self.assertFalse(special())
        self.packet(11077, request, direction=1)
        self.assertTrue(self.packet(11077, reply))
        self.assertEqual([(row["label"], row["x"]) for row in special()], [("Kibo 6600005 (Star-color)", 9750)])

        group = {"special_type": 4, "special_index": 1, "world_indexes": [0, 1, 2]}
        self.packet(9103, {"map_id": 101, "map_info": {"objs": [
            {"obj_id": 6600005, "expand_data": {"battle_group": group}},
        ]}})
        self.assertEqual([(row["label"], row["x"]) for row in special()], [("布鲁达 (Star-color)", 9750)])

        self.packet(11077, request, direction=1)
        self.packet(9103, {"map_id": 101, "map_info": {"objs": [
            {"obj_id": 6600005, "expand_data": {"battle_group": dict(group, world_indexes=[0, 2])}},
        ]}})
        self.assertFalse(special())
        self.packet(11077, reply)
        self.assertFalse(special())

    def test_search_only_groups_clear_on_world_removal_or_map_switch(self):
        self.tracker = self.load_radar_plugin().model
        self.enter(map_id=100)
        result = {"obj_id": 4500080, "search_type": 2, "special_type": 2, "pet_id": 500066, "pos": {"x": 6500}}

        def search():
            self.packet(11077, {"search_type": 3}, direction=1)
            self.packet(11077, {"results": [result]})
            return [row["label"] for row in self.tracker.snapshot("Replay")["targets"] if row["category"] == "special_kibo"]

        self.assertEqual(search(), ["兔耳鳐 (Shiny)"])
        self.packet(9103, {"map_id": 100, "map_info": {"del_objs": [4500080]}})
        self.assertFalse(self.tracker.snapshot("Replay")["targets"])
        self.assertFalse(search())

        self.enter(map_id=101)
        self.enter(map_id=100)
        self.assertEqual(search(), ["兔耳鳐 (Shiny)"])
        self.enter(map_id=101)
        self.enter(map_id=100)
        self.assertFalse(self.tracker.snapshot("Replay")["targets"])

    def test_solo_encounters_survive_multiplayer_without_crossing_lines(self):
        self.tracker = self.load_radar_plugin().model

        def visit(line, *objects):
            self.packet(9103, {"cmd": 256, "map_id": 101, "player_id": 1, "creator_id": 1,
                               "area_line": line, "map_info": {"objs": list(objects)}})
            return {row["markerId"]: (row["label"], row["x"])
                    for row in self.tracker.snapshot("Replay")["targets"]
                    if row["category"] == "special_kibo"}

        special = {"obj_id": 6500446, "active": True, "expand_data": {"battle_group": {
            "world_indexes": [0, 1], "special_index": 1, "special_type": 4}}}
        rare = {"obj_id": 200281, "active": True, "pos": {"x": -6595},
                "expand_data": {"battle_group": {"world_indexes": [0], "monsters": [{}]}}}
        solo = visit(0, special, rare)
        self.assertEqual(len(solo), 2)
        self.assertEqual(solo["kibo:group:200281:500313"][1], -6595)
        self.assertEqual(set(visit(6, dict(special, obj_id=6500485))), {"kibo:object:6500485:1"})
        self.assertEqual(visit(0), solo)
        self.assertFalse(visit(6))
        self.assertFalse(visit(0, dict(special, active=False), dict(rare, complete=True)))
        self.assertFalse(visit(6))
        self.assertFalse(visit(0))

    def test_special_kibo_history_resets_on_world_change_or_capture_loss(self):
        self.tracker = self.load_radar_plugin().model
        group = {"obj_id": 4500080, "expand_data": {"battle_group": {"special_type": 2}}}
        self.enter(group, map_id=100, creator_id=1)
        self.enter(map_id=101, creator_id=1)
        self.enter(map_id=100, creator_id=2)
        self.assertFalse(self.tracker.snapshot("Replay")["targets"])
        self.enter(group, map_id=100, creator_id=2)
        self.tracker.consume({"kind": "capture_gap", "dropped": 2, "sequence": 20})
        self.enter(map_id=100, creator_id=2)
        self.assertFalse(self.tracker.snapshot("Replay")["targets"])

    def test_herding_and_photography_use_distinct_markers(self):
        settings = json.loads(self.catalog.read_text(encoding="utf-8"))
        locations = {
            "81": (26, "kibo_herding"),
            "82": (26, None),
            "83": (22, None),
            "84": (21, None),
        }
        for key, (play_type, variant) in locations.items():
            settings["maps"]["101"][key] = {
                "category": "challenge", "position": [1000, 0, 0], "play_id": int(key),
                "play_type": play_type, "challenge_variant": variant,
            }
        catalog = self.catalog.with_name("challenge-variants.json")
        catalog.write_text(json.dumps(settings), encoding="utf-8")
        self.tracker = Radar(catalog)
        self.enter()
        self.packet(9400, {"all_sync": True})

        markers = self.markers()
        self.assertEqual(markers["Dulu Run 81"]["category"], "kibo_herding")
        self.assertEqual(markers["Kibo transformation 82"]["category"], "kibo_transform")
        self.assertEqual(markers["Photography spot 83"]["category"], "photography")
        self.assertEqual(markers["Wumi picture puzzle 84"]["category"], "wumi_picture")
        self.packet(9400, {"finish": [{"play_id": 81}, {"play_id": 83}]})
        self.assertNotIn("Dulu Run 81", self.markers())
        self.assertNotIn("Photography spot 83", self.markers())

    def test_catalog_distinguishes_activities_that_share_a_challenge_type(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        self.enter(map_id=100)
        self.packet(9400, {"all_sync": True})

        def markers_by_object():
            return {marker["completionObject"]: (marker["label"], marker["category"])
                    for marker in self.tracker.snapshot("Replay")["targets"]}

        markers = markers_by_object()
        expected = {
            1500087: ("Sozanka's Ladder 1500087", "tower_stacking"),
            1500129: ("Sacred chest timing challenge 1500129", "coffer_timing"),
            3400001: ("Singing spirit challenge 3400001", "pneuma_song"),
            1200232: ("Ruin push-box puzzle 1200232", "push_box"),
            1200242: ("Ruin torch puzzle 1200242", "torch"),
            1200245: ("Ruin rotation puzzle 1200245", "ruin_rotation"),
            1200246: ("Ruin combat trial 1200246", "encounter"),
            1200247: ("Ruin mechanism challenge 1200247", "mechanism"),
        }
        self.assertEqual({key: markers[key] for key in expected}, expected)

        self.packet(9400, {"finish": [{"play_id": 10211}]})
        markers = markers_by_object()
        self.assertNotIn(1200246, markers)
        self.assertIn(1200245, markers)

        self.enter({"obj_id": 3500126, "active": True}, {"obj_id": 4100192, "active": True}, map_id=101)
        markers = markers_by_object()
        self.assertEqual(markers[3500126], ("Combat challenge 3500126", "encounter"))
        self.assertEqual(markers[4100192], ("Tower stacking challenge 4100192", "tower_stacking"))
        self.assertEqual(markers[4300055], ("Whack-a-mole challenge 4300055", "whack_a_mole"))
        self.assertEqual(markers[4300004], ("Barrel bowling challenge 4300004", "bowling"))
        self.packet(9400, {"finish": [{"play_id": 20268, "score": 3}, {"play_id": 20203, "score": 6}]})
        remaining = markers_by_object()
        self.assertNotIn(4300055, remaining)
        self.assertNotIn(4300004, remaining)

    def test_catalog_absence_and_object_substeps_do_not_confirm_unsolved(self):
        self.enter({"obj_id": 12, "state_data": {"step": 2, "complete": False}})
        self.packet(9400, {"all_sync": True, "finish": [{"play_id": 999}]})
        self.assertNotIn("Kibo puzzle 12", self.markers())
        self.assertNotIn("Exploration challenge 13", self.markers())

        self.packet(9133, {"objs": [{"obj": {"obj_id": 12, "complete": True}}]})
        self.packet(9103, {"cmd": 2, "map_id": 101, "map_info": {"objs": [
            {"obj_id": 12, "state_data": {"step": 1, "complete": False}},
        ]}})
        self.assertNotIn("Kibo puzzle 12", self.markers())

    def test_all_kibo_puzzle_subcategories_share_the_label_and_icon(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        self.enter(map_id=100)
        puzzle_ids = {300408, 400240, 300067}
        self.packet(9170, {"data_list": [{"obj_id": key, "state": "QueryObjState_UnComplete"} for key in puzzle_ids]})
        markers = {target["completionObject"]: target for target in self.tracker.snapshot("Replay")["targets"]
                   if target["completionObject"] in puzzle_ids}
        self.assertEqual(set(markers), puzzle_ids)
        for key, marker in markers.items():
            self.assertEqual(marker["label"], f"Kibo puzzle {key}")
            self.assertEqual(marker["category"], "kibo_puzzle")

        self.packet(9170, {"data_list": [{"obj_id": 400240, "state": "QueryObjState_Complete"}]})
        remaining = {target["completionObject"] for target in self.tracker.snapshot("Replay")["targets"]}
        self.assertEqual(remaining & puzzle_ids, {300408, 300067})

    def test_home_entry_shows_untouched_puzzles_on_unlocked_quest_step(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        saved = {"obj_id": 400007, "active": False, "complete": True}

        def home_markers():
            return {label: marker for label, marker in self.markers().items() if marker["category"] != "book"}

        self.enter(map_id=200, creator_id=1)
        self.assertFalse(home_markers())
        self.enter(saved, map_id=200, creator_id=2)
        self.assertFalse(home_markers())
        self.enter(saved, map_id=200, creator_id=1)
        markers = home_markers()
        self.assertEqual(markers["Kibo puzzle 400003"]["category"], "kibo_puzzle")
        self.assertIn("Kibo puzzle 400018", markers)
        self.assertNotIn("Kibo puzzle 400007", markers)
        self.assertTrue(all(marker["category"] == "kibo_puzzle" for marker in markers.values()))

        self.packet(9133, {"objs": [{"obj": {"obj_id": 400003, "active": False, "complete": True}}]})
        self.assertNotIn("Kibo puzzle 400003", self.markers())
        self.enter(map_id=101)
        self.enter(saved, map_id=200, creator_id=1)
        self.assertNotIn("Kibo puzzle 400003", self.markers())

    def test_challenge_anchors_without_playable_ids_need_live_evidence(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        self.enter()

        def visible(ids):
            return ids & {marker["completionObject"] for marker in self.tracker.snapshot("Replay")["targets"]}

        anchors = {1301241, 3000161, 3000162}
        self.assertFalse(visible(anchors))
        self.assertFalse(visible({4300004}))
        self.packet(9400, {"all_sync": True})
        self.assertEqual(visible({4300004}), {4300004})

        self.packet(9103, {"cmd": 2, "map_id": 101, "map_info": {
            "objs": [{"obj_id": 3000161, "active": True, "complete": False}],
        }})
        self.assertEqual(visible(anchors), {3000161})
        self.packet(11075, {"obj_id": 3000162})
        self.assertEqual(visible(anchors), {3000161, 3000162})

        self.packet(9133, {"objs": [{"obj": {"obj_id": 3000161, "complete": True}}]})
        self.assertEqual(visible(anchors), {3000162})

    def test_shared_quest_step_unlocks_rescue_from_account_progress(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        self.enter({"obj_id": 400356, "active": False}, map_id=100)

        def targets():
            return {target["completionObject"]: target for target in self.tracker.snapshot("Replay")["targets"]}

        # Play 10095 requires the preceding quest step.
        self.packet(9400, {"all_sync": True, "finish": [{"play_id": 10095}]})
        self.assertNotIn(400355, targets())

        self.packet(9400, {"finish": [{"play_id": 11010}]})
        markers = targets()
        self.assertEqual(markers[400355]["label"], "Kibo rescue challenge 400355")
        self.assertFalse(markers[400355]["unverified"])
        self.assertNotIn(400354, markers)
        self.assertNotIn(400356, markers)

        self.packet(9400, {"del_finish_plays": [11010]})
        self.assertNotIn(400355, targets())
        self.packet(9400, {"all_sync": True, "finish": [{"play_id": 11010}, {"play_id": 11011}]})
        self.assertNotIn(400355, targets())

    def test_restarting_a_completed_challenge_preserves_previous_clear(self):
        self.enter()
        self.packet(9400, {"plays": [{"play_id": 201, "status": 1}]})
        self.assertTrue(self.markers()["Exploration challenge 13"]["unverified"])
        self.packet(9400, {"all_sync": True, "finish": [{"play_id": 201}]})
        self.packet(9400, {"plays": [{"play_id": 201, "status": 1}]})
        self.assertNotIn("Exploration challenge 13", self.markers())
        self.packet(9400, {"del_finish_plays": [201]})
        self.assertFalse(self.markers()["Exploration challenge 13"]["unverified"])

    def test_repair_locations_share_target_completion(self):
        self.enter({"obj_id": 16, "active": True}, {"obj_id": 17, "active": True},
                   {"obj_id": 90, "complete": True})
        self.assertNotIn("Repair puzzle 16", self.markers())
        self.assertNotIn("Repair puzzle 17", self.markers())

        self.packet(9170, {"data_list": [{"obj_id": 90, "state": "QueryObjState_UnComplete"}]})
        self.assertFalse(self.markers()["Repair puzzle 16"]["unverified"])
        self.assertNotIn("Repair puzzle 17", self.markers())

        self.packet(9139, {"obj": {"obj_id": 90, "complete": True}})
        self.assertNotIn("Repair puzzle 16", self.markers())
        self.assertNotIn("Repair puzzle 17", self.markers())

    def test_astraxiom_pickup_removes_the_catalog_marker(self):
        settings = json.loads(self.catalog.read_text(encoding="utf-8"))
        settings["maps"]["101"]["60"] = {"category": "astraxiom", "position": [1800, 0, 0]}
        path = self.catalog.with_name("astraxioms.json")
        path.write_text(json.dumps(settings), encoding="utf-8")
        self.tracker = Radar(path)
        self.enter()
        self.assertNotIn("Astraxiom 60", self.markers())
        self.packet(9170, {"data_list": [{"obj_id": 60, "state": "QueryObjState_UnComplete"}]})
        self.assertFalse(self.markers()["Astraxiom 60"]["unverified"])
        self.packet(9133, {"objs": [{"obj": {"obj_id": 60, "active": False, "complete": True},
                                     "pos": {"x": 1800}}]})
        self.assertNotIn("Astraxiom 60", self.markers())

    def test_updated_catalog_loads_with_legacy_state_after_a_reload(self):
        self.enter({"obj_id": 60, "active": False, "complete": True},
                   {"obj_id": 61, "active": True, "complete": False})
        previous = dict(self.tracker.__dict__)
        # The previous release stored its catalog in the instance state.
        previous["_catalog"] = self.tracker._catalog
        del previous["_catalog_path"]

        settings = json.loads(self.catalog.read_text(encoding="utf-8"))
        settings["maps"]["101"].update({
            "60": {"category": "astraxiom", "position": [1800, 0, 0]},
            "61": {"category": "astraxiom", "position": [2000, 0, 0]},
        })
        self.catalog.write_text(json.dumps(settings), encoding="utf-8")
        self.tracker = self.load_radar_plugin().model
        self.tracker.__dict__.update(previous)
        self.assertNotIn("Astraxiom 60", self.markers())
        self.assertIn("Astraxiom 61", self.markers())

    def add_mount_challenge(self):
        settings = json.loads(self.catalog.read_text(encoding="utf-8"))
        settings["maps"]["101"]["70"] = {"category": "mount_challenge", "position": [2500, 0, 0],
                                           "gated": True, "play_id": 202}
        self.catalog = self.catalog.with_name("mount-catalog.json")
        self.catalog.write_text(json.dumps(settings), encoding="utf-8")
        self.tracker = Radar(self.catalog)

    def test_gated_mount_becomes_confirmed_on_start_and_disappears_on_finish(self):
        self.add_mount_challenge()
        self.packet(9400, {"all_sync": True, "finish_plays": [201]})
        self.enter()
        self.assertNotIn("Mount trial 70", self.markers())

        self.packet(9400, {"plays": [{"play_id": 202, "status": 1}]})
        self.assertFalse(self.markers()["Mount trial 70"]["unverified"])
        self.packet(9400, {})
        self.assertFalse(self.markers()["Mount trial 70"]["unverified"])
        self.packet(9400, {"finish": [{"play_id": 202, "score": 0}]})
        self.assertNotIn("Mount trial 70", self.markers())
        self.packet(9400, {"plays": [{"play_id": 202, "status": 1}]})
        self.assertNotIn("Mount trial 70", self.markers())

    def test_gated_mount_without_full_progress_has_unknown_completion(self):
        self.add_mount_challenge()
        self.enter()
        self.packet(9400, {"plays": [{"play_id": 202, "status": 1}]})
        self.assertTrue(self.markers()["Mount trial 70"]["unverified"])

    def test_session_progress_survives_incompatible_model_reload(self):
        self.add_mount_challenge()
        old = self.load_radar_plugin()
        self.tracker = old.model
        self.tracker.STATE_VERSION = 1
        self.packet(9400, {"all_sync": True, "finish": [{"play_id": 201, "score": 0}],
                           "plays": [{"play_id": 202, "status": 1}]})
        self.enter()
        self.assertFalse(self.markers()["Mount trial 70"]["unverified"])

        updated = self.load_radar_plugin()
        updated.restore(old)
        self.tracker = updated.model
        self.enter()
        self.assertNotIn("Exploration challenge 13", self.markers())
        self.assertFalse(self.markers()["Mount trial 70"]["unverified"])
        self.packet(9400, {"all_sync": True})
        self.assertNotIn("Mount trial 70", self.markers())

    def test_delayed_departure_move_does_not_discard_destination_refresh(self):
        self.enter(map_id=200)
        self.packet(9100, {"map_id": 100}, direction=1)
        self.enter(map_id=100)

        def move(map_id, timestamp):
            self.packet(11073, {"move_msg": {"map_id": map_id, "move": [
                {"uuid": HERO, "info": {"pos": {"x": 200}, "timestamp": str(timestamp)}}
            ]}}, direction=1)

        move(200, 101)
        self.assertEqual(self.tracker.map_id, 100)
        coffer = {"obj_id": 10001012, "active": True, "pos": {"x": 1800}, "expand_data": {
            "dynamic_obj": {"spawner_id": 50060, "source_type": "DOST_WORLD_REFRESH"}}}
        self.packet(9103, {"cmd": 5, "map_id": 100, "map_info": {"objs": [coffer]}})
        move(100, 102)
        self.assertIn("Daily treasure chest 10001012", self.markers())
        self.packet(9100, {"map_id": 200}, direction=1)
        move(200, 103)
        self.assertEqual(self.tracker.map_id, 200)

    def test_map_transition_and_capture_loss_do_not_show_stale_markers(self):
        self.enter({"obj_id": 11, "active": True, "complete": False})
        self.packet(9400, {"all_sync": True, "finish_plays": [201]})
        self.packet(9100, {"map_id": 200}, direction=1)
        self.assertFalse(self.markers())
        self.packet(9170, {"data_list": [{"obj_id": 12, "state": "QueryObjState_Complete"}]})
        self.enter(map_id=200)
        self.assertFalse(self.markers())
        self.enter()
        self.assertNotIn("Kibo puzzle 12", self.markers())
        self.assertNotIn("Exploration challenge 13", self.markers())
        self.tracker.consume({"kind": "capture_gap"})
        self.assertFalse(self.markers())
        self.assertTrue(self.tracker.snapshot("Replay")["incomplete"])

    def test_return_to_map_preserves_only_confirmed_durable_clears(self):
        settings = json.loads(self.catalog.read_text(encoding="utf-8"))
        settings["maps"]["101"]["22"] = {"category": "chest", "position": [1800, 0, 0]}
        settings["maps"]["200"] = {"11": {"category": "chest", "position": [1200, 0, 0]}}
        path = self.catalog.with_name("map-return.json")
        path.write_text(json.dumps(settings), encoding="utf-8")
        self.tracker = Radar(path)
        self.enter(
            {"obj_id": 11, "complete": True},
            {"obj_id": 12, "active": False},
            {"obj_id": 16, "active": True, "pos": {"x": 5000}},
            {"obj_id": 22, "complete": True, "next_time": 1796414400},
            {"obj_id": 90, "complete": True},
        )
        self.assertNotIn("Repair puzzle 16", self.markers())
        self.assertNotIn("Treasure chest 22", self.markers())
        coffer_active = {"obj_id": 11, "active": True}
        self.enter(coffer_active, map_id=200)
        self.assertIn("Treasure chest 11", self.markers())
        self.enter(coffer_active, {"obj_id": 12, "active": True}, {"obj_id": 16, "active": True},
                   {"obj_id": 22, "active": True})
        markers = self.markers()
        self.assertNotIn("Treasure chest 11", markers)
        self.assertNotIn("Repair puzzle 16", markers)
        self.assertIn("Kibo puzzle 12", markers)
        self.assertIn("Treasure chest 22", markers)

        self.packet(9170, {"data_list": [{"obj_id": 11, "state": "QueryObjState_UnComplete"}]})
        self.enter(map_id=200)
        self.enter(coffer_active)
        self.assertIn("Treasure chest 11", self.markers())

        self.packet(9170, {"data_list": [{"obj_id": 11, "state": "QueryObjState_Complete"}]})
        self.enter(map_id=200)
        self.tracker.consume({"kind": "capture_gap"})
        self.enter(coffer_active)
        self.assertIn("Treasure chest 11", self.markers())

    def test_same_map_world_change_discards_the_old_owners_clears(self):
        self.enter({"obj_id": 11, "complete": True}, creator_id=1)
        self.assertNotIn("Treasure chest 11", self.markers())
        self.enter({"obj_id": 11, "active": True}, creator_id=2)
        self.assertIn("Treasure chest 11", self.markers())

    def test_dynamic_completions_are_applied_only_to_the_current_map(self):
        self.tracker = Radar(REPO / "puzzle-catalog.json")
        egg = {"obj_id": 10000100, "active": True, "pos": {"x": 1000},
               "expand_data": {"dynamic_obj": {"spawner_id": 550001}}}
        coffer = {"obj_id": 10000101, "active": True, "pos": {"x": 1400},
                  "expand_data": {"dynamic_obj": {"spawner_id": 50060, "source_type": "DOST_WORLD_REFRESH"}}}
        self.enter(map_id=100)
        self.packet(9198, {"map_id": 100, "objs": [egg, coffer]})
        labels = {"普通的恩赞奇波蛋", "Daily treasure chest 10000101"}
        self.assertTrue(labels <= self.markers().keys())
        completions = [{"obj_id": obj["obj_id"], "complete": True} for obj in (egg, coffer)]
        self.packet(9200, {"map_id": 101, "objs": completions})
        self.assertTrue(labels <= self.markers().keys())
        self.packet(9200, {"map_id": 100, "objs": completions})
        self.assertFalse(labels & self.markers().keys())
        self.enter(map_id=101)
        self.enter(map_id=100)
        self.assertFalse(labels & self.markers().keys())
        self.packet(9198, {"map_id": 100, "objs": [egg, coffer]})
        self.assertTrue(labels <= self.markers().keys())


if __name__ == "__main__":
    unittest.main()



