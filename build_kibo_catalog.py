"""Refresh the species and encounter lookup from the pinned client tables."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from build_catalog import REVISION, read_table


def main():
    root = Path(__file__).resolve().parent
    fixed_locations = json.loads((root / "encounter-locations.json").read_bytes())["maps"]
    scenes = read_table("apc/world_objects.json")
    world_tables = {str(scene["scene"]): scene["source"]["table"] for scene in scenes}
    paths = [
        "CN/tables/pet.json", "JP/tables/pet.json", "CN/tables/enemy.json",
        "CN/tables/enemy_pack.json", "CN/tables/world_enemy_group.json", "CN/tables/world_spawner.json",
    ]
    world_ids = [map_id for map_id, objects in fixed_locations.items() if objects and map_id in world_tables]
    paths.extend(f"CN/tables/{world_tables[map_id]}.json" for map_id in world_ids)
    with ThreadPoolExecutor() as pool:
        cn, jp, enemies, packs, groups, spawners, *worlds = pool.map(read_table, paths)

    def names(table, locale):
        translated = table["texts"][locale]
        return {row["id"]: translated.get(row["name"]) for row in table["rows"]}

    chinese, japanese = names(cn, "zh-CN"), names(jp, "ja-JP")
    species = []
    for row in cn["rows"]:
        pet_id = row["id"]
        if not row["IsCatch"] or not chinese[pet_id]:
            continue
        display_names = {"zh-CN": chinese[pet_id]}
        if japanese.get(pet_id):
            display_names["ja"] = japanese[pet_id]
        species.append({
            "id": pet_id, "names": display_names, "elements": [int(value) for value in row["element"].split("|")],
        })
    species.sort(key=lambda pet: pet["id"])
    pet_ids = {pet["id"] for pet in species}
    enemy_pets = {row["id"]: row["petId"] for row in enemies["rows"] if row["petId"] in pet_ids}
    pack_pets = {row["id"]: enemy_pets[row["enemyId"]] for row in packs["rows"] if row["enemyId"] in enemy_pets}
    wild_packs = {row["id"] for row in packs["rows"] if row["id"] in pack_pets and not row["uncatchableType"]}
    group_packs = {
        row["id"]: [int(pack) for pack in row["enemyList"].split("|")]
        for row in groups["rows"] if row["enemyList"] and all(pack.isdecimal() for pack in row["enemyList"].split("|"))
    }
    random_slots = {}
    for row in groups["rows"]:
        if row["enemyGroupType"] != 3:
            continue
        slots = [pack_pets.get(pack, 0) if pack in wild_packs else 0 for pack in group_packs.get(row["id"], ())]
        if any(slots):
            random_slots[row["id"]] = slots
    fixed_spawners = {row["id"] for row in spawners["rows"] if row["objectType"] == 50}
    fixed_slots = {}
    fixed_wild_slots = {}
    for map_id, table in zip(world_ids, worlds):
        for row in table["rows"]:
            if row["spawnerId"] not in fixed_spawners or str(row["id"]) not in fixed_locations[map_id]:
                continue
            roster = group_packs.get(row["expandId"], ())
            slots = [pack_pets.get(pack, 0) for pack in roster]
            if any(slots):
                fixed_slots.setdefault(map_id, {})[row["id"]] = slots
            wild = [index for index, pack in enumerate(roster) if pack in wild_packs]
            if wild:
                fixed_wild_slots.setdefault(map_id, {})[row["id"]] = wild

    catalog = {
        "revision": REVISION, "species": species, "enemyPets": enemy_pets, "packPets": pack_pets,
        "wildPacks": sorted(wild_packs), "fixedSlots": fixed_slots, "fixedWildSlots": fixed_wild_slots,
        "randomGroupSlots": random_slots,
    }
    (root / "kibo-catalog.json").write_text(
        json.dumps(catalog, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
