"""Replay mainland packet fixtures through the parser and minimap model."""

import os
import sys
import unittest
from io import BytesIO
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PARSER_SOURCE = Path(os.environ.get("AZUR_PARSER_SOURCE") or
                     REPO.parent / "AzurPromilia_PacketParser").resolve()
if not (PARSER_SOURCE / "analyze_capture.py").is_file():
    raise RuntimeError("Set AZUR_PARSER_SOURCE to the parser source directory containing analyze_capture.py.")
sys.path[:0] = [str(REPO), str(REPO / "KiboTracker"), str(PARSER_SOURCE)]

from analyze_capture import packet_events
from google.protobuf.json_format import ParseDict
from hook_source import FRAME_HEADER, RECORD, STREAM_VERSION, replay_frames
from kibo_tracker import KiboTracker, PACKET_IDS
from packet_parser import PacketParser


PLAYER = "18446744073709551592"
KIBO = "18446744073709551001"
OTHER_KIBO = "18446744073709551002"
HERO = str((0x0100 << 48) | 17)
OTHER_HERO = str((0x0100 << 48) | 18)
COMPANION = str((0x0200 << 48) | 19)
MAP = 101
NEXT_MAP = 202


def world_entry(map_id, *objs):
    return {
        "cmd": 256, "map_id": map_id, "player_id": 12,
        "map_info": {"map_id": map_id, "objs": objs, "players": [
            {"player_id": 99, "group": {"control": "123"}, "move": [{"pos": {"x": 900}}]},
            {"player_id": 12, "group": {"control": PLAYER},
             "move": [{"pos": {"x": 1000, "z": -500}, "timestamp": "100"}]},
        ]},
    }


def monster(unit, index, x, z, special):
    return {"uid": unit, "obj_key": {"obj_index": index}, "special": special,
            "move": {"pos": {"x": x, "z": z}}}


def move(unit, x, z, timestamp, *, y=0):
    return {"uuid": unit, "info": {"pos": {"x": x, "y": y, "z": z}, "timestamp": str(timestamp)}}


def outbound_move(map_id, *moves):
    return 1, 11073, {"move_msg": {"map_id": map_id, "move": list(moves)}}


class KiboReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parser = PacketParser()

    def replay(self, records):
        capture = BytesIO()
        for sequence, (direction, message_id, fields) in enumerate(records, 1):
            packet_type = self.parser.message_class(direction, message_id)
            body = ParseDict(fields, packet_type()).SerializeToString()
            capture.write(FRAME_HEADER.pack(
                FRAME_HEADER.size + len(body), STREAM_VERSION, RECORD,
                direction, sequence, sequence * 1000, message_id, 0,
            ))
            capture.write(body)
        capture.seek(0)
        tracker = KiboTracker()
        for packet in packet_events(replay_frames(capture), self.parser):
            tracker.consume(packet)
            yield tracker.snapshot("Replay")

    def offsets(self, snapshot):
        return sorted((target["dx"], target["dz"]) for target in snapshot["targets"])

    def test_center_moves_and_individuals_are_removed(self):
        regular = {"obj_id": 5, "expand_data": {"battle_group": {"monsters": [
            monster(KIBO, 0, 1100, -300, 2),
            monster("910", 1, 1000, -501, 0),
        ]}}}
        random = {"obj_id": 6, "expand_data": {"random_battle_group": {"monsters": [
            monster(OTHER_KIBO, 0, 900, -800, 5),
        ]}}}
        marks = {"special_monsters": [
            {"map_id": MAP, "obj_id": 5, "pos": {"x": 2000}},
            {"map_id": MAP, "obj_id": 8, "pos": {"x": 2000, "z": -500}},
            {"map_id": NEXT_MAP, "obj_id": 9, "pos": {"x": 3500}},
        ]}
        snapshots = list(self.replay([
            (2, 9126, marks),
            (2, 9103, world_entry(MAP, regular, random)),
            (1, 11073, {"move_msg": {"map_id": MAP, "move": [
                move(PLAYER, 1200, -500, 102), move(PLAYER, 1100, -500, 101),
                move("123", 9999, 0, 103),
            ]}}),
            (2, 11074, {"move_msg": {"map_id": MAP, "move": [
                move(PLAYER, 1000, -500, 100), move(KIBO, 1350, -800, 103),
            ]}}),
            (2, 10714, {"tar_id": KIBO, "success": False}),
            (2, 10714, {"tar_id": KIBO, "success": True}),
            (2, 10009, {"infos": [{"uuid": OTHER_KIBO, "alive_state": 1}]}),
            (2, 9126, marks),
        ]))
        self.assertFalse(snapshots[0]["playerKnown"])
        self.assertEqual(self.offsets(snapshots[1]), [(-100, -300), (100, 200), (1000, 0)])
        self.assertEqual(self.offsets(snapshots[2]), [(-300, -300), (-100, 200), (800, 0)])
        for snapshot in snapshots[3:5]:
            self.assertEqual(self.offsets(snapshot), [(-300, -300), (150, -300), (800, 0)])
        self.assertEqual(self.offsets(snapshots[5]), [(-300, -300), (800, 0)])
        self.assertEqual(self.offsets(snapshots[6]), [(800, 0)])
        self.assertEqual(self.offsets(snapshots[7]), [(800, 0)])

    def test_map_entry_replaces_world_and_old_map_packets_are_ignored(self):
        initial = {"special_monsters": [{"map_id": MAP, "obj_id": 8, "pos": {"x": 2200}}]}
        destination = {"special_monsters": [{"map_id": NEXT_MAP, "obj_id": 8, "pos": {"z": 500}}]}
        next_world = world_entry(NEXT_MAP)
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP)),
            (2, 9126, initial),
            (1, 9100, {"map_id": NEXT_MAP}),
            (2, 9126, destination),
            (2, 9103, next_world),
            (2, 9104, world_entry(MAP)["map_info"]),
            (1, 11073, {"move_msg": {"map_id": MAP, "move": [move(PLAYER, 10, 0, 200)]}}),
            (2, 9126, initial),
            (2, 9103, next_world),  # Same map ID, fresh world instance.
        ]))
        self.assertEqual(self.offsets(snapshots[1]), [(1200, 500)])
        self.assertEqual(snapshots[3]["mapId"], MAP)
        for snapshot in snapshots[4:8]:
            self.assertEqual(snapshot["mapId"], NEXT_MAP)
            self.assertEqual(self.offsets(snapshot), [(-1000, 1000)])
        self.assertEqual(self.offsets(snapshots[-1]), [])

    def test_transfer_can_be_confirmed_by_outbound_movement(self):
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP)),
            (2, 9126, {"special_monsters": [{"map_id": MAP, "obj_id": 8, "pos": {"x": 2200}}]}),
            (1, 9100, {"map_id": NEXT_MAP}),
            (2, 11074, {"move_msg": {"map_id": NEXT_MAP, "move": [move(PLAYER, 10, 20, 101)]}}),
            (1, 11073, {"move_msg": {"map_id": NEXT_MAP, "move": [move(PLAYER, 10, 20, 102)]}}),
            (2, 9126, {"special_monsters": [{"map_id": NEXT_MAP, "obj_id": 8, "pos": {"x": 0}}]}),
        ]))
        self.assertEqual(snapshots[3]["mapId"], MAP)
        self.assertEqual(snapshots[4]["mapId"], NEXT_MAP)
        self.assertTrue(snapshots[4]["playerKnown"])
        self.assertEqual(self.offsets(snapshots[4]), [])
        self.assertEqual(self.offsets(snapshots[5]), [(-10, -20)])

    def test_outbound_movement_tracks_the_hero_when_world_info_is_missing(self):
        snapshots = list(self.replay([
            (2, 9103, {}),
            outbound_move(MAP, move(COMPANION, 900, 0, 100)),
            outbound_move(MAP, move(COMPANION, 901, 0, 101), move(HERO, 10, 0, 101)),
            outbound_move(MAP, move(COMPANION, 902, 0, 102)),
            outbound_move(MAP, move(OTHER_HERO, 100, 0, 103), move(HERO, 30, 0, 103)),
            outbound_move(MAP, move(OTHER_HERO, 140, 0, 104), move(COMPANION, 903, 0, 104)),
            outbound_move(MAP, move(HERO, 20, 0, 102)),
        ]))
        self.assertFalse(snapshots[1]["playerKnown"])
        self.assertEqual([row["player"]["x"] for row in snapshots[2:]], [10, 10, 30, 140, 140])

    def test_outbound_hero_can_enter_a_new_map_with_a_new_unit_id(self):
        for request in ([], [(1, 9100, {"map_id": NEXT_MAP})]):
            with self.subTest(enter_request=bool(request)):
                snapshots = list(self.replay([
                    outbound_move(MAP, move(HERO, 10, 20, 100)),
                    (2, 9126, {"special_monsters": [{"map_id": MAP, "obj_id": 8, "pos": {"x": 20}}]}),
                    *request,
                    (2, 9103, {}),
                    outbound_move(NEXT_MAP, move(COMPANION, 901, 0, 101), move(OTHER_HERO, 74, 20, 101)),
                    outbound_move(MAP, move(HERO, 10, 20, 100)),
                    outbound_move(NEXT_MAP, move(OTHER_HERO, 81, 29, 102)),
                ]))
                self.assertEqual(self.offsets(snapshots[1]), [(10, -20)])
                self.assertEqual([row["mapId"] for row in snapshots[-3:]], [NEXT_MAP] * 3)
                self.assertEqual([row["player"]["x"] for row in snapshots[-3:]], [74, 74, 81])
                self.assertEqual(snapshots[-1]["targets"], [])

    def test_explicit_control_takes_precedence_over_outbound_hero_hint(self):
        world = world_entry(MAP)
        world["map_info"]["players"][1]["group"]["control"] = COMPANION
        snapshots = list(self.replay([
            (2, 9103, world),
            outbound_move(MAP, move(HERO, 11, 5, 101), move(COMPANION, 12, 6, 101)),
            outbound_move(MAP, move(HERO, 30, -10, 102)),
        ]))
        self.assertEqual([row["player"]["x"] for row in snapshots[-2:]], [12, 12])

    def test_late_join_resolves_local_player_when_party_control_changes(self):
        switch = {"cmd": 19, "map_id": MAP, "map_info": {"players": [
            {"player_id": 99, "group": {"control": "123"}, "move": [{"pos": {"x": 900}}]},
            {"player_id": 12, "group": {"heros": [HERO, OTHER_HERO], "control": OTHER_HERO},
             "move": [{"pos": {"x": 10}, "timestamp": "100"}]},
        ]}}
        snapshots = list(self.replay([
            outbound_move(MAP, move(HERO, 10, 0, 100)),
            (2, 9103, switch),
            outbound_move(MAP, move(OTHER_HERO, 15, 0, 101)),
        ]))
        for snapshot in snapshots[1:]:
            self.assertEqual([peer["label"] for peer in snapshot["players"]], ["Player 99"])
        self.assertEqual(snapshots[-1]["player"]["x"], 15)

    def test_appearance_links_map_mark_to_death_packet(self):
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP)),
            (2, 9126, {"special_monsters": [
                {"map_id": MAP, "obj_id": 7, "index": 2, "pos": {"x": 1200, "z": -500}},
            ]}),
            (2, 11064, {"obj": [{"agent_uid": "100", "obj": {"obj_id": 7, "obj_data": [
                {"obj_index": 2, "cli_battle_data": {"unit_id": KIBO, "fobj_base_data": {
                    "move_info": {"pos": {"x": 1400, "z": -500}},
                }}},
            ]}}]}),
            (2, 10009, {"infos": [{"uuid": KIBO, "hp": 0}]}),
        ]))
        self.assertEqual(self.offsets(snapshots[1]), [(200, 0)])
        self.assertEqual(self.offsets(snapshots[2]), [(400, 0)])
        self.assertEqual(self.offsets(snapshots[3]), [])

    def test_group_marks_special_member_before_its_unit_and_position_arrive(self):
        special_group = {"obj_id": 7, "active": True, "pos": {"x": 8000}, "expand_data": {
            "battle_group": {"special_type": 5, "special_index": 0, "world_indexes": [0, 1, 2],
                             "monsters": [{"id": 310467}, {"id": 310467}, {"id": 310668}]},
        }}
        appearances = {"obj": [{"agent_uid": "100", "obj": {"obj_id": 7, "obj_data": [
            {"obj_index": 1, "cli_battle_data": {"unit_id": OTHER_KIBO,
                "fobj_base_data": {"move_info": {"pos": {"x": 1900}}}}},
            {"obj_index": 0, "cli_battle_data": {"unit_id": KIBO,
                "fobj_base_data": {"move_info": {"pos": {"x": 1400, "z": -500}}}}},
        ]}}]}
        snapshots = list(self.replay([
            (2, 9126, {"collect_ids": [1]}),
            (2, 9103, world_entry(MAP, special_group)),
            (2, 11064, appearances),
            (2, 11074, {"move_msg": {"map_id": MAP, "move": [move(KIBO, 1500, -500, 101)]}}),
            (2, 11066, {"agent_uid": "100"}),
            (2, 11064, appearances),
            (2, 10009, {"infos": [{"uuid": KIBO, "hp": 0}]}),
        ]))
        self.assertEqual(snapshots[1]["unplacedTargets"], [{"label": "Kibo 7:0"}])
        self.assertEqual(snapshots[1]["targets"], [])
        self.assertEqual(self.offsets(snapshots[2]), [(400, 0)])
        self.assertEqual(self.offsets(snapshots[3]), [(500, 0)])
        self.assertEqual(snapshots[4]["unplacedTargets"], [])
        self.assertEqual(self.offsets(snapshots[4]), [(500, 0)])
        self.assertTrue(snapshots[4]["targets"][0]["lastSeen"])
        self.assertEqual(self.offsets(snapshots[5]), [(400, 0)])
        self.assertNotIn("lastSeen", snapshots[5]["targets"][0])
        self.assertEqual(snapshots[6]["unplacedTargets"], [])
        self.assertEqual(snapshots[6]["targets"], [])

    def test_random_group_uses_special_slot_position_and_removes_deleted_group(self):
        random_group = {"obj_id": 8, "expand_data": {"random_battle_group": {
            "special_type": 3, "special_index": 4, "world_indexes": [2, 4],
            "monsters": [{"move": {"pos": {"x": 9000}}}, {"move": {"pos": {"x": 1800, "z": -500}}}],
        }}}
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP, random_group)),
            (2, 9103, {"map_id": MAP, "map_info": {"objs": [{"obj_id": 8, "active": True}]}}),
            (2, 9103, {"map_id": MAP, "map_info": {"del_objs": [8]}}),
        ]))
        self.assertEqual(self.offsets(snapshots[0]), [(800, 0)])
        self.assertEqual(snapshots[0]["targets"][0]["label"], "Kibo 8:4")
        self.assertEqual(self.offsets(snapshots[1]), [(800, 0)])
        self.assertEqual(snapshots[2]["targets"], [])
        self.assertEqual(snapshots[2]["unplacedTargets"], [])

    def test_map_reentry_ignores_special_flag_for_a_captured_slot(self):
        def group(indexes, *monsters):
            return {"obj_id": 7, "active": True, "expand_data": {"battle_group": {
                "special_type": 2, "special_index": 0, "world_indexes": indexes, "monsters": monsters,
            }}}

        live_group = group([0, 1, 2], monster(KIBO, 0, 1400, -500, 2))
        stale_group = group([1, 2], {}, {}, {})
        respawned_group = group([0, 1, 2], {}, {}, {})
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP, live_group)),
            (2, 10714, {"tar_id": KIBO, "success": True}),
            (2, 9103, world_entry(NEXT_MAP)),
            (2, 9103, world_entry(MAP, stale_group)),
            (2, 9103, {"map_id": MAP, "map_info": {"objs": [respawned_group]}}),
        ]))
        self.assertEqual(self.offsets(snapshots[0]), [(400, 0)])
        for snap in snapshots[1:4]:
            self.assertEqual(snap["targets"], [])
            self.assertEqual(snap["unplacedTargets"], [])
        self.assertEqual(snapshots[4]["unplacedTargets"], [{"label": "Kibo 7:0"}])

    def test_special_search_locates_the_matched_group_on_the_request_map(self):
        group = {"obj_id": 8, "expand_data": {"battle_group": {"special_type": 5, "special_index": 0}}}
        reply = {"results": [
            {"obj_id": 8, "special_type": 5, "search_type": 2, "pos": {"x": 1800, "z": -500}},
            {"obj_id": 9, "search_type": 1, "pos": {"x": 7000}},
        ]}
        search = (1, 11077, {"search_type": 2})
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP, group)),
            (2, 11077, reply),
            search,
            (2, 11077, reply),
            search,
            (1, 9100, {"map_id": NEXT_MAP}),
            (2, 9103, world_entry(NEXT_MAP, group)),
            (2, 11077, reply),
        ]))
        self.assertEqual(snapshots[1]["targets"], [])
        self.assertEqual(self.offsets(snapshots[3]), [(800, 0)])
        self.assertEqual(snapshots[-1]["targets"], [])
        self.assertEqual(snapshots[-1]["unplacedTargets"], [{"label": "Kibo 8:0"}])

    def test_restored_tracker_preserves_world_state_and_late_appearances(self):
        group = {"obj_id": 9, "expand_data": {"battle_group": {"special_type": 5}}}
        original, updated = KiboTracker(), KiboTracker()
        original.consume({"kind": "packet", "direction": 2, "message_id": 9103,
                          "type": "WorldMapNotify", "fields": world_entry(MAP, group)})
        original.consume({"kind": "packet", "direction": 2, "message_id": 11063,
                          "type": "SCObjAppear", "fields": {"obj": {"obj_id": 9, "obj_data": [
                              {"obj_index": 0, "cli_battle_data": {"unit_id": KIBO,
                                  "fobj_base_data": {"move_info": {"pos": {"x": 1600, "z": -500}}}}},
                          ]}}})
        updated.__dict__.update(original.__dict__)
        self.assertEqual(self.offsets(updated.snapshot("Reloaded")), [(600, 0)])

    def test_special_mark_without_coordinates_uses_position_received_before_mark(self):
        mark = {"special_monsters": [{"map_id": MAP, "obj_id": 7, "index": 2}]}
        appearance = {"agent_uid": "100", "obj": {"obj_id": 7, "obj_data": [
            {"obj_index": 2, "cli_battle_data": {"unit_id": KIBO, "fobj_base_data": {
                "move_info": {"pos": {"x": 1400, "y": 20, "z": -500}},
            }}},
        ]}}
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP)),
            (2, 11063, appearance),
            (2, 11074, {"move_msg": {"map_id": MAP, "move": [move(KIBO, 1500, -600, 101, y=35)]}}),
            (2, 9126, mark),
            (2, 10714, {"success": True, "tar_id": KIBO}),
            (2, 9126, mark),
        ]))
        self.assertEqual(snapshots[2]["targets"], [])
        self.assertEqual(snapshots[3]["targets"], [
            {"label": "Kibo 7:2", "x": 1500, "y": 35, "z": -600, "dx": 500, "dz": -100},
        ])
        self.assertEqual(snapshots[-1]["targets"], [])
        self.assertEqual(snapshots[-1]["unplacedTargets"], [])

    def test_positions_pending_and_unreadable_map_marks_are_distinguished(self):
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP)),
            (2, 9126, {}),
            (2, 9126, {"special_monsters": [{"map_id": MAP, "obj_id": 7}]}),
            (2, 9126, {"special_monsters": [
                {"map_id": MAP, "obj_id": 7, "pos": {"x": 1200, "y": 15, "z": -500}},
            ]}),
        ]))
        self.assertTrue(snapshots[1]["markDataMissing"])
        self.assertEqual(snapshots[1]["unplacedTargets"], [])
        self.assertFalse(snapshots[2]["markDataMissing"])
        self.assertEqual(snapshots[2]["unplacedTargets"], [{"label": "Kibo 7:0"}])
        self.assertEqual(snapshots[2]["targets"], [])
        self.assertEqual(snapshots[3]["unplacedTargets"], [])
        self.assertEqual(self.offsets(snapshots[3]), [(200, 0)])

    def test_destination_kibo_marks_can_arrive_before_map_transition(self):
        snapshots = list(self.replay([
            (2, 9103, world_entry(MAP)),
            (2, 9126, {"special_monsters": [{"map_id": NEXT_MAP, "obj_id": 7, "pos": {"x": 1200, "z": -500}}]}),
            (2, 9103, world_entry(NEXT_MAP)),
        ]))
        self.assertEqual(snapshots[1]["targets"], [])
        self.assertEqual(self.offsets(snapshots[2]), [(200, 0)])

    def test_absolute_coordinates_follow_movement_and_clear_on_map_change(self):
        world = world_entry(MAP)
        world["map_info"]["players"][0]["move"][0]["pos"].update(y=25, z=-530)
        world["map_info"]["players"][1]["move"][0]["pos"]["y"] = -17
        appearance = {"agent_uid": "456", "player": {"player_id": 98, "player_info": {
            "group": {"control": "124"}, "move": [{"pos": {"x": -400, "y": 12, "z": -670}}],
        }}}
        next_world = world_entry(NEXT_MAP)
        del next_world["map_info"]["players"][0]
        snapshots = list(self.replay([
            (2, 9103, world),
            (2, 9126, {"special_monsters": [{"map_id": MAP, "obj_id": 8,
                "pos": {"x": -200, "y": 67, "z": -1400}}]}),
            (2, 11063, appearance),
            (2, 11074, {"move_msg": {"map_id": MAP, "move": [
                move(PLAYER, 1000, -500, 101, y=-21), move("123", 850, -550, 101, y=35),
            ]}}),
            (2, 11074, {"move_msg": {"map_id": MAP, "move": [
                move("123", 860, -540, 100, y=33),
            ]}}),
            (2, 11066, {"agent_uid": "456"}),
            (2, 9103, next_world),
        ]))
        self.assertEqual(snapshots[0]["player"], {"label": "You", "x": 1000, "y": -17, "z": -500})
        self.assertEqual(snapshots[0]["players"], [{"label": "Player 99", "x": 900, "y": 25, "z": -530}])
        self.assertEqual(snapshots[1]["targets"], [
            {"label": "Kibo 8:0", "x": -200, "y": 67, "z": -1400, "dx": -1200, "dz": -900},
        ])
        self.assertEqual(snapshots[2]["players"][0], {"label": "Player 98", "x": -400, "y": 12, "z": -670})
        self.assertEqual(snapshots[3]["player"]["y"], -21)
        self.assertEqual(snapshots[3]["players"][1], {"label": "Player 99", "x": 850, "y": 35, "z": -550})
        self.assertEqual(snapshots[4]["players"], snapshots[3]["players"])
        self.assertEqual(snapshots[5]["players"], [snapshots[3]["players"][1]])
        self.assertEqual(snapshots[6]["players"], [])
        self.assertEqual(snapshots[6]["targets"], [])

    def test_special_mark_with_coordinates_triggers_snapshot(self):
        tracker = KiboTracker()
        tracker.map_id = MAP
        changed = tracker.consume({"kind": "packet", "direction": 2, "message_id": 9126,
            "type": "CSWorldMapMark", "fields": {"special_monsters": [
                {"map_id": MAP, "obj_id": 8, "pos": {"x": 0, "y": 67, "z": 0}},
            ]}})
        self.assertTrue(changed)
        self.assertEqual(tracker.snapshot("Replay")["targets"], [
            {"label": "Kibo 8:0", "x": 0, "y": 67, "z": 0},
        ])

    def test_tracker_declares_its_consumed_packet_pairs(self):
        self.assertEqual(KiboTracker.PACKET_ROUTES, PACKET_IDS)


if __name__ == "__main__":
    unittest.main()
