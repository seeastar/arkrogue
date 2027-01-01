"""Resolve Sarkaz (rogue_4) boss ending relic hints."""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain

_ENDING_RELIC_RULES = {
    "ro4_b_5": {
        "recommended": (
            ("rogue_4_relic_final_1", "结局二前置必经，所有干员部署费用 +3"),
        ),
        "optional": (("rogue_4_relic_final_3", "尊主的残影最大生命值下降 50%"),),
    },
    "ro4_b_6": {
        "recommended": (
            ("rogue_4_relic_final_4", "结局三前置必经，年代更频繁出现、思绪负荷 +1"),
        ),
        "optional": (),
    },
    "ro4_b_7": {
        "recommended": (
            ("rogue_4_relic_final_6", "结局四前置必经，精英与领袖最大生命值 +50%"),
        ),
        "optional": (),
    },
    "ro4_b_8": {
        "recommended": (
            ("rogue_4_relic_final_8", "终结的骨架，费用 +2、全敌物法减伤 20%"),
        ),
        "optional": (
            ("rogue_4_relic_final_9", "终结的躯体，额外使全敌攻击力 +20%"),
            ("rogue_4_relic_final_10", "终结的实相，额外在最终战场出现额外敌人"),
            ("rogue_4_relic_final_7", "预言显像，终曲合声会在作战中出现"),
        ),
    },
    "ro4_b_9": {
        "recommended": (("rogue_4_relic_final_11", "开启对应终战分支路线"),),
        "optional": (),
    },
}


def ending_relic_hints(catalog_data, stage_id):
    """Return non-blocking recommended/optional ending relics for a boss stage."""
    base_id = str(stage_id or "").partition("@")[0]
    spec = _ENDING_RELIC_RULES.get(base_id)
    if spec is None and base_id.startswith("ro4_b_5"):
        spec = _ENDING_RELIC_RULES["ro4_b_5"]
    if not spec:
        return None
    relics = catalog_collection(catalog_data, "relics")

    def _build(entries):
        items = []
        for relic_id, reason in entries:
            row = relics.get(relic_id)
            if not isinstance(row, dict):
                continue
            items.append(
                {
                    "id": relic_id,
                    "name": row.get("name") or relic_id,
                    "usage": plain(row.get("usage")),
                    "reason": reason,
                }
            )
        return items

    recommended = _build(spec["recommended"])
    optional = _build(spec["optional"])
    if not recommended and not optional:
        return None
    return {"recommended": recommended, "optional": optional}
