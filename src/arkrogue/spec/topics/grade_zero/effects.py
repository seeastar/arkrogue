"""Resolve the legacy development tree for a settled battle entry."""

from arkrogue.spec.battle_configuration import ConfigurationError
from ..effects import DevelopmentEffects


NODE_PATH = "/topic/developments"


OVERRIDES = {
    "attack_percent": "display_bat_attack",
    "defense_percent": "display_bat_def",
    "hp_percent": "display_bat_max_hp",
    "deployment_slots": "display_bat_char_limit",
}


def development_effects(exploration, selected, overrides=None, *, source="rl01"):
    nodes = exploration["developments"]
    if not isinstance(selected, list) or not all(isinstance(k, str) for k in selected):
        raise ConfigurationError("成长节点必须是编号列表", path=NODE_PATH)
    unlocked = set(selected)
    if len(unlocked) != len(selected):
        raise ConfigurationError("成长节点不能重复", path=NODE_PATH)
    bonuses = DevelopmentEffects()
    settled = []
    unresolved = []
    for key in sorted(unlocked):
        if key not in nodes:
            raise ConfigurationError(f"未知成长节点：{key}", path=NODE_PATH)
        node = nodes[key]
        parents = set(node["frontNodeId"] or [])
        if parents and not (
            parents <= unlocked if exploration["need_all_front"] else parents & unlocked
        ):
            raise ConfigurationError(f"成长节点 {key} 缺少前置节点", path=NODE_PATH)
        if not node["buffDisplayInfo"]:
            unresolved.append(key)
        for display in node["buffDisplayInfo"] or []:
            if bonuses.add(display):
                continue
            kind = display["displayType"]
            if kind not in {
                "display_gold",
                "display_hp",
                "display_temp_hp",
                "display_exp",
                "display_squad_capacity",
                "display_grow_point",
            }:
                raise ConfigurationError(
                    f"成长节点 {key} 的 {kind} 尚未接入", path=NODE_PATH
                )
            settled.append({"node": key, "type": kind})
    automatic = list(bonuses.records())
    if overrides is not None:
        if not isinstance(overrides, dict) or any(
            key not in OVERRIDES
            or type(value) is not int
            or not 0 <= value <= 2147483647
            for key, value in overrides.items()
        ):
            raise ConfigurationError(
                "成长加成覆盖值须为非负整数", path="/topic/development_override"
            )
        bonuses.override({OVERRIDES[key]: value for key, value in overrides.items()})
    result = {
        "schema": "arkrogue-background-effects-v1",
        "rule_set": f"{source}-development-v1",
        "source_mode": "reconstructed",
        "outer_buffs": list(bonuses.records()),
        "runes": [],
        "provenance": [
            {
                "origin": "original_table_description_reconstruction",
                "source": f"roguelike_topic_table.customizeData.{source}."
                + ("commonDevelopment." if source == "rl04" else "")
                + "developments",
                "parameters": {"developments": sorted(unlocked), "excluded": settled},
                "note": "只汇总战斗属性和部署上限。探索收益不重放，生命、护盾和源石锭按已结算入场值填写。",
            }
        ],
    }
    if unresolved:
        result["provenance"][0]["parameters"]["unresolved"] = unresolved
    if overrides:
        result["provenance"].append(
            {
                "origin": "manual_override",
                "source": "/topic/development_override",
                "parameters": {"automatic": automatic, "override": dict(overrides)},
                "note": "指定字段替换成长节点合计值，其他字段沿用原表重建结果。",
            }
        )
    return result
