"""Identify Kibo species from the IDs reported at each packet layer."""

import json


class KiboCatalog:
    def __init__(self, resource, locale):
        raw = json.loads(resource) if resource else {}
        self.names = {pet["id"]: pet["names"].get(locale) or pet["names"]["zh-CN"]
                      for pet in raw.get("species", ())}
        self._enemies = {int(enemy): pet for enemy, pet in raw.get("enemyPets", {}).items()}
        self._packs = {int(pack): pet for pack, pet in raw.get("packPets", {}).items()}
        self.wild_packs = frozenset(raw.get("wildPacks", ()))
        self._fixed_slots = raw.get("fixedSlots", {})
        self._fixed_wild_slots = raw.get("fixedWildSlots", {})
        self._random_group_slots = raw.get("randomGroupSlots", {})

    def species(self, enemy, pack):
        return self._enemies.get(enemy) or self._packs.get(pack)

    def fixed_species(self, map_id, object_id, index):
        slots = self._fixed_slots.get(str(map_id), {}).get(str(object_id), ())
        return slots[index] if 0 <= index < len(slots) else None

    def random_species(self, group_id, index):
        slots = self._random_group_slots.get(str(group_id), ())
        return slots[index] if 0 <= index < len(slots) else None

    def uniform_fixed_species(self, map_id, object_id):
        slots = self._fixed_slots.get(str(map_id), {}).get(str(object_id), ())
        if slots and all(pet == slots[0] for pet in slots):
            return slots[0] or None
        return None

    def fixed_wild_pets(self, map_id, object_id):
        map_id, object_id = str(map_id), str(object_id)
        indexes = self._fixed_wild_slots.get(map_id, {}).get(object_id, ())
        pets = self._fixed_slots.get(map_id, {}).get(object_id, ())
        return {index: pets[index] for index in indexes}
