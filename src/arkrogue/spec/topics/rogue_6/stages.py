"""Resolve the Black Forest map variants and original entry node context."""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain

RELIC_STAGE_ITEM = "rogue_6_relic_final_7"
RELIC_STAGE_BASES = frozenset(
    f"ro6_b_{i}{suffix}" for i in (1, 2, 3) for suffix in ("", "_b")
)
RELIC_STAGE_RULES = [
    (RELIC_STAGE_ITEM, base, base + "_dlc1") for base in sorted(RELIC_STAGE_BASES)
] + [("rogue_6_relic_final_10", "ro6_b_7", "ro6_b_7_b")]

EXPLORER_TOKEN_IDS = frozenset({"trap_344_shadvr", "trap_348_shadvr2"})
EXPLORER_HIDDEN_GROUPS = frozenset({"shadvr", "shadvr2"})
EXPLORER_RELIC_SPECS = (
    (
        "rogue_6_relic_final_7",
        "enable",
        "开启探险者隐藏装置（shadvr），并解锁熄日余径与 3 层异化首领",
    ),
    (
        "rogue_6_relic_final_9",
        "enable",
        "开启探险者隐藏装置（shadvr2），使探险者重新出现于熄日余径战斗",
    ),
    (
        "rogue_6_relic_final_8",
        "disable",
        "关闭探险者隐藏装置（shadvr/shadvr2），且所有干员再部署时间 +50%",
    ),
)

_ENDING_RELIC_RULES = {
    "ro6_b_5": {
        "recommended": (
            (
                "rogue_6_relic_final_1",
                "结局二前置必经（与沙盘β至少持其一），我方费用 +2",
            ),
            (
                "rogue_6_relic_final_2",
                "结局二前置必经（与沙盘α至少持其一），我方费用 +3",
            ),
        ),
        "optional": (),
    },
    "ro6_b_5_b": {
        "recommended": (
            (
                "rogue_6_relic_final_1",
                "结局二前置必经（与沙盘β至少持其一），我方费用 +2",
            ),
            (
                "rogue_6_relic_final_2",
                "结局二前置必经（与沙盘α至少持其一），我方费用 +3",
            ),
            ("rogue_6_relic_final_8", "进入失恒常量必经，所有干员再部署时间 +50%"),
        ),
        "optional": (),
    },
    "ro6_b_6": {
        "recommended": (
            ("rogue_6_relic_final_3", "结局三前置必经，全敌生命 +20%、我方生命 -40%"),
        ),
        "optional": (
            ("rogue_6_relic_final_4", "机制削弱：首领首次「灾厄之口」不摧毁危朽"),
            ("rogue_6_relic_final_5", "机制削弱：降低首领「灾厄之口」伤害"),
            ("rogue_6_relic_final_6", "机制削弱：阻止「灾厄之口」封锁待部署区"),
        ),
    },
    "ro6_b_7": {
        "recommended": (
            ("rogue_6_relic_final_8", "结局四终战必经，所有干员再部署时间 +50%"),
        ),
        "optional": (
            ("rogue_6_relic_final_10", "主动加难并切换为含额外敌人的加强版地图"),
        ),
    },
    "ro6_b_7_b": {
        "recommended": (
            ("rogue_6_relic_final_8", "结局四终战必经，所有干员再部署时间 +50%"),
        ),
        "optional": (),
    },
}


def ending_relic_hints(catalog, stage_id):
    """Return non-blocking recommended/optional ending relics for a boss stage."""
    spec = _ENDING_RELIC_RULES.get(stage_id)
    if not spec:
        return None
    required_ids = {
        relic for relic, _, target in RELIC_STAGE_RULES if target == stage_id
    }
    relics = catalog_collection(catalog, "relics")

    def _build(entries):
        items = []
        for relic_id, reason in entries:
            if relic_id in required_ids:
                continue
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


def has_explorer_hidden_device(details):
    if not isinstance(details, dict):
        return False
    token_ids = details.get("hidden_token_ids") or ()
    if any(token_id in EXPLORER_TOKEN_IDS for token_id in token_ids):
        return True
    hidden_groups = details.get("hidden_groups") or {}
    if any(group in hidden_groups for group in EXPLORER_HIDDEN_GROUPS):
        return True
    for device in details.get("devices") or ():
        if isinstance(device, dict) and device.get("id") in EXPLORER_TOKEN_IDS:
            return True
    return False


def explorer_relic_options(catalog, details):
    """Return optional DLC1 ending relics controlling explorer hidden devices."""
    if not has_explorer_hidden_device(details):
        return []
    relics = catalog_collection(catalog, "relics")
    options = []
    for relic_id, mode, effect in EXPLORER_RELIC_SPECS:
        row = relics.get(relic_id)
        if not isinstance(row, dict):
            continue
        options.append(
            {
                "id": relic_id,
                "name": row.get("name") or relic_id,
                "mode": mode,
                "effect": effect,
                "usage": plain(row.get("usage")),
            }
        )
    return options


def final_stage_id(catalog, stage_id, relics):
    """Resolve the map variant using relic possession."""
    for relic, base, target in RELIC_STAGE_RULES:
        if stage_id in (base, target):
            selected = target if any(row.get("id") == relic for row in relics) else base
            if selected not in catalog_collection(catalog, "stages"):
                raise ValueError("当前版本缺少藏品对应的首领关卡：" + selected)
            return selected
    return stage_id


def stage_effects(stage_id, relics, catalog):
    held = {row.get("id") for row in relics or []}
    return [
        {
            "relic_id": relic,
            "relic_name": catalog_collection(catalog, "relics")[relic]["name"],
        }
        for relic, _, target in RELIC_STAGE_RULES
        if target == stage_id and relic in held
    ]


def stage_context(catalog, stage_id, *, is_hunting=None):
    """Derive the entry context independently from the map's own difficulty."""
    entry = catalog["stage_selection"]["entries"][stage_id]
    hunting = entry["is_hunting"] if is_hunting is None else is_hunting
    category = entry["category"]
    stage = catalog_collection(catalog, "stages")[stage_id]
    if hunting:
        node_type = 0
    elif category == "duel":
        node_type = 262144
    elif category == "stronghold":
        node_type = 134217728
    elif category == "shop":
        node_type = 4096
    elif category in ("treasure", "challenge", "event"):
        node_type = 32
    elif category == "resident":
        node_type = 0
    else:
        node_type = 4 if stage["isBoss"] else 2 if stage["isElite"] else 1
    reconstructed = hunting or category in (
        "resident",
        "stronghold",
        "shop",
        "treasure",
        "challenge",
        "event",
    )
    return {
        "category": category,
        "is_hunting": hunting,
        "node_type": node_type,
        "node_context_source": "prts_reconstruction"
        if reconstructed
        else "original_entry",
        "node_context_note": "按PRTS节点外语义使用NONE，原版追猎元数据未取得，不能视为等价记录"
        if hunting
        else "按PRTS节点类别独立映射，未取得逐关原版入场记录"
        if reconstructed
        else None,
    }
