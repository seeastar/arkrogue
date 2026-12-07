"""Curate PRTS stage families while preserving fixed-client stage identities."""

SOURCE = "https://prts.wiki/w/沉沦者的黑流树海#关卡一览"
REVISION = 444659

# 名称和层级来自关卡一览；0、i 为第六层的两个特殊地图分组。
COMBAT_LAYERS = {
    "1": "猎犬病原 遗忘时间 急不可耐 灌水贤者".split(),
    "2": "虫虫游戏厅 无主地 本性难移 远北猎场 枝头陷阱 木本玉米".split(),
    "3": "预算否决 生存习性 辟路行进 趁火打劫 焦土之家 黑色逆流 圆石技艺".split(),
    "4": "未来见闻 种植园惊魂 选边站 诞生礼 暴力押运 长刀寒夜 侵占家园 取景胜地 安魂节起义".split(),
    "5": "一步之遥 物欲遮天 恶意讨薪 送别仪式 彼处水如酒 丛林法则 过度繁殖 灵魂归宿 刺生灾害".split(),
    "6": "命运共享 同域共存 贫瘠行军 不解之缘".split(),
}
CATEGORIES = {
    "combat": "一般作战",
    "boss": "险路恶敌",
    "treasure": "鸭爵与雇员",
    "duel": "狭路相逢",
    "challenge": "特殊挑战",
    "event": "不期而遇",
    "resident": "流窜居民",
    "stronghold": "居民据点",
    "shop": "坎诺特的挑战",
    "hunting": "追猎遭遇",
}
BOSS_FAMILIES = {
    "铁腕迷思": ("ro6_b_1", "3", False),
    "哀悼铁腕": ("ro6_b_1", "3", True),
    "光荣远征": ("ro6_b_2", "3", False),
    "赤金厄运": ("ro6_b_2", "3", True),
    "狂热敬虔": ("ro6_b_3", "3", False),
    "冰冷流亡": ("ro6_b_3", "3", True),
    "永无安宁": ("ro6_b_4", "5", False),
    "痛苦将息": ("ro6_b_4", "5", True),
    "混沌源阶理论": ("ro6_b_5", "5", False),
    "失恒常量": ("ro6_b_5", "5", False),
    "畸症": ("ro6_b_6", "6", False),
    "熄日": ("ro6_b_7", "6", False),
}
SPECIAL_STAGES = {
    "ro6_t_1": ("treasure", "cross_layer"),
    "ro6_t_2": ("treasure", "cross_layer"),
    "ro6_t_3": ("treasure", "cross_layer"),
    "ro6_t_4": ("treasure", "cross_layer"),
    "ro6_t_5": ("challenge", "cross_layer"),
    "ro6_t_6": ("shop", "cross_layer"),
    "ro6_t_7": ("shop", "cross_layer"),
    "ro6_t_8": ("resident", "cross_layer"),
    "ro6_t_8_b": ("resident", "cross_layer"),
    "ro6_t_8_c": ("resident", "cross_layer"),
    "ro6_t_9": ("resident", "cross_layer"),
    "ro6_t_9_b": ("resident", "cross_layer"),
    "ro6_t_9_c": ("resident", "cross_layer"),
    "ro6_t_10": ("stronghold", "cross_layer"),
    "ro6_t_11": ("stronghold", "cross_layer"),
    "ro6_t_12": ("challenge", "cross_layer"),
    "ro6_t_13": ("event", "4"),
    "ro6_t_14": ("event", "4"),
    "ro6_t_15": ("event", "4"),
    "ro6_t_16": ("event", "4"),
    "ro6_duel_1": ("duel", "cross_layer"),
    "ro6_duel_2": ("duel", "cross_layer"),
    "ro6_c_1": ("hunting", "1"),
    "ro6_c_1_b": ("hunting", "1"),
    "ro6_c_1_c": ("hunting", "1"),
    "ro6_c_2": ("hunting", "2"),
    "ro6_c_3": ("hunting", "2"),
    "ro6_c_4": ("hunting", "2"),
    "ro6_c_5": ("hunting", "4"),
    "ro6_c_6": ("hunting", "4"),
    "ro6_c_7": ("hunting", "4"),
    "ro6_c_8": ("hunting", "2"),
    "ro6_c_9": ("hunting", "4"),
    "ro6_s_1": ("challenge", "cross_layer"),
}

# 黑诞事件与追猎复用场地，但原版关卡编号和追猎状态分别保留。
INCIDENT_HUNTING_GROUPS = {
    "ro6_c_5": "ro6_t_13",
    "ro6_c_6": "ro6_t_14",
    "ro6_c_7": "ro6_t_15",
    "ro6_c_9": "ro6_t_16",
}


def build_stage_selection(stages):
    """Build choices from explicit facts and original linked emergency entries."""
    groups, entries = {}, {}
    combat_layers = {
        name: layer for layer, names in COMBAT_LAYERS.items() for name in names
    }
    original_by_name = {
        row["name"]: key
        for key, row in stages.items()
        if not row["isElite"]
        and row["name"] in combat_layers
        and "/DLC1/" not in row["levelId"]
    }
    for key, row in stages.items():
        base_key = row["linkedStageId"] or key
        base = stages[base_key]
        name = base["name"]
        hunting = False
        if base["isBoss"]:
            group_id, layer, hunting = BOSS_FAMILIES[name]
            category = "boss"
        elif base_key in SPECIAL_STAGES:
            category, layer = SPECIAL_STAGES[base_key]
            # 同名居民及追猎地图保留在同一关卡的不同地图变种内。
            candidates = [
                k
                for k, r in stages.items()
                if r["name"] == name
                and k in SPECIAL_STAGES
                and SPECIAL_STAGES[k][0] == category
            ]
            group_id = candidates[0]
            hunting = category == "hunting"
            if base_key in INCIDENT_HUNTING_GROUPS:
                group_id = INCIDENT_HUNTING_GROUPS[base_key]
                category = "event"
        elif name in combat_layers:
            category, layer, group_id = (
                "combat",
                combat_layers[name],
                original_by_name[name],
            )
        else:
            raise ValueError(f"关卡尚未纳入PRTS分组记录：{key} {name}")
        group = groups.setdefault(
            group_id,
            {
                "id": group_id,
                "name": stages[group_id]["name"],
                "category": category,
                "layers": ["3", "4", "5"] if category == "duel" else [layer],
                "options": [],
            },
        )
        variant = "afterglow" if "/DLC1/" in row["levelId"] else "original"
        if name == "失恒常量":
            variant = "unstable_constant"
        elif key == "ro6_b_7_b" or (
            base_key in SPECIAL_STAGES and base_key != group_id
        ):
            variant = base_key
        option = {
            "stage_id": key,
            "name": name,
            "difficulty": "emergency" if row["isElite"] else "normal",
            "is_hunting": hunting,
            "variant": variant,
        }
        group["options"].append(option)
        entries[key] = {
            "group_id": group_id,
            "category": category,
            "layers": group["layers"],
            **option,
        }
    return {
        "source": {
            "url": SOURCE,
            "revision": REVISION,
            "checked_on": "2026-11-01",
            "scope": "PRTS分组提示，非完整探索生成池；跨层项允许手动选择",
        },
        "layers": {
            **{str(i): f"第{i}层" for i in range(1, 7)},
            "cross_layer": "跨层／未限定",
        },
        "categories": CATEGORIES,
        "groups": groups,
        "entries": entries,
    }


def select_stages(topic_id, stages):
    if topic_id == "rogue_6":
        return build_stage_selection(stages)
    entries = {
        key: {
            "stage_id": key,
            "name": row["name"],
            "group_id": key,
            "layers": ["cross_layer"],
            "category": "boss" if row.get("isBoss") else "combat",
            "difficulty": "emergency" if row.get("isElite") else "normal",
            "variant": "original",
        }
        for key, row in stages.items()
    }
    return {
        "layers": {"cross_layer": "未限定"},
        "categories": {"combat": "作战", "boss": "首领"},
        "groups": {
            key: {
                "id": key,
                "name": row["name"],
                "layers": row["layers"],
                "category": row["category"],
                "options": [row],
            }
            for key, row in entries.items()
        },
        "entries": entries,
    }
