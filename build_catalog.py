"""Refresh the compact, local puzzle catalog from a pinned CN table export."""

import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen


REVISION = "33c71b4ba89bba5be3de0723489f2b0fc0ae3e29"
SOURCE = f"https://raw.githubusercontent.com/X-Zero-L/AzurPromiliaData/{REVISION}/"
HOME_MAP_ID = 200
KIBO_PUZZLES = {"kibo_puzzle", "creature_puzzle", "spirit_puzzle"}
CATEGORIES = {
    "astraxiom", "chest", "challenge", "kibo_egg", "wumi", "repair", "readable",
} | KIBO_PUZZLES
# Types can share a play controller or a map marker. Classify by the actors
# in each play when the actors distinguish the activity.
VARIANTS_BY_SPAWNER = {
    7: {99010: "combat", 6044001: "tower_stacking"},
    16: {6040970: "sozanka_ladder"},  # Totem used by puzzle_jenga_common_back
    26: {6040808: "kibo_herding"},  # Dulu herding sign
    39: {
        99010: "ruin_combat",
        6021480: "ruin_push_box",
        6021490: "ruin_push_box",
        6021500: "ruin_push_box",
        6021523: "ruin_torch",
        6021530: "ruin_rotation",
        6040900: "ruin_rotation",
    },
}


def read_table(path):
    with urlopen(SOURCE + path, timeout=30) as response:
        return json.load(response)


def repair_target(config, repair_objects):
    # Repair interaction parameter 9 carries the target object's world-map ID.
    for value in config["interactOverrideParams"].split("|"):
        parameter, _, target = value.partition("#")
        if parameter == "9" and target.isdecimal():
            object_id = int(target)
            if (config["cityId"], object_id) in repair_objects:
                return object_id
    return None


def challenge_variant(playable, object_spawners):
    variants_by_spawner = VARIANTS_BY_SPAWNER.get(playable["type"])
    if not variants_by_spawner:
        return None
    actor_fields = (actor.split("#", 2) for actor in playable["objectAoiRanges"].split("|"))
    aoi_spawners = {int(fields[1]) for fields in actor_fields if len(fields) > 1 and fields[1].isdecimal()}
    variants = {variants_by_spawner[actor] for actor in aoi_spawners | object_spawners
                if actor in variants_by_spawner}
    if len(variants) == 1:
        return variants.pop()
    return None


def sole_quest_step(config):
    # Condition 12045 is CompleteTaskStep.
    appear = config["appearCond"]
    if (re.fullmatch(r"12045#[0-9]+#[0-9]+", appear)
            and not (config["disappearCond"] or config["isstory"] or config["initialCompleteState"])):
        return appear
    return None


def book_id(config):
    # Handbook collection uses action 4150 with the ID in parameter 30.
    if "4150" not in config["interactOptions"].split("|"):
        return None
    for value in config["interactOverrideParams"].split("|"):
        if value.startswith("30#") and value[3:].isdecimal():
            return int(value[3:])
    raise ValueError(f"No handbook ID on collectible object {config['id']}")


def main():
    maps = read_table("apc/world_objects.json")
    worldmap_files = [f"CN/tables/{scene['source']['table']}.json" for scene in maps]
    with ThreadPoolExecutor() as pool:
        version, plays, objects, repairs, spawners, *tables = pool.map(read_table, [
            "CN/version.json", "CN/tables/playable.json", "CN/tables/playable_object.json",
            "CN/tables/common_world_repair.json", "CN/tables/world_spawner.json", *worldmap_files,
        ])

    playables = {row["id"]: row for row in plays["rows"]}
    object_spawners = defaultdict(set)
    for row in objects["rows"]:
        object_spawners[row["playableId"]].add(row["spawnerId"])
    repair_objects = {(row["cityId"], row["worldmapId"]) for row in repairs["rows"]}
    result = {}
    for scene, table in zip(maps, tables):
        metadata = {row["id"]: row for row in table["rows"]}
        entries = {}
        for raw in scene["rows"]:
            row = dict(zip(scene["columns"], raw))
            object_id, category = row["id"], row["category"]
            config = metadata[object_id]
            if category not in CATEGORIES and (category != "mechanism" or not config["statusReward"]):
                continue
            play_id = config["expandId"]
            playable = playables.get(play_id)
            if category == "challenge" and playable and playable["type"] == 2:
                category = "mount_challenge"
            if category == "readable":
                handbook_id = book_id(config)
                if handbook_id is None:
                    continue
                category = "book"
            entries[object_id] = {
                "category": category,
                "position": [round(row[axis] * 100, 1) for axis in "xyz"],
                "gated": bool(config["appearCond"] or config["disappearCond"] or config["isstory"]),
                "initially_complete": bool(config["initialCompleteState"]),
            }
            if category == "book":
                entries[object_id]["book_id"] = handbook_id
                gate = re.fullmatch(r"2007#([0-9]+)", config["appearCond"])  # CompleteTask
                if gate and not (config["disappearCond"] or config["isstory"] or config["initialCompleteState"]):
                    entries[object_id]["book_task_gate"] = int(gate[1])
            if category == "kibo_egg" and config["isstory"]:
                entries[object_id]["story_only"] = True
            if category in ("challenge", "mount_challenge") and playable:
                entries[object_id]["play_id"] = play_id
                entries[object_id]["play_type"] = playable["type"]
                if gate := sole_quest_step(config):
                    entries[object_id]["quest_step_gate"] = gate
                variant = challenge_variant(playable, object_spawners[play_id])
                if variant:
                    entries[object_id]["challenge_variant"] = variant
            if scene["scene"] == HOME_MAP_ID and category in KIBO_PUZZLES and config["keepOnComplete"]:
                if gate := sole_quest_step(config):
                    entries[object_id]["home_puzzle_gate"] = gate
            if category == "repair":
                target_id = repair_target(config, repair_objects)
                if target_id is not None and target_id != object_id:
                    entries[object_id]["completion_object"] = target_id
        if entries:
            result[scene["scene"]] = entries

    path = Path(__file__).with_name("puzzle-catalog.json")
    egg_spawners = sorted(row["id"] for row in spawners["rows"] if row["objectType"] == 31)
    catalog = {"revision": REVISION, "version": version["resource_versions"]["raw_base_package"],
               "maps": result, "egg_spawners": egg_spawners}
    path.write_text(json.dumps(catalog, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {sum(map(len, result.values()))} puzzle placements to {path}")


if __name__ == "__main__":
    main()
