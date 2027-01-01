"""Immutable configuration values shared by analysis and resource planning."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json


def encoded(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def identity(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


@dataclass(frozen=True)
class JsonValue:
    """Keep no mutable references; readers receive independent decoded values."""

    text: str

    @classmethod
    def of(cls, value):
        return cls(encoded(value))

    def read(self):
        return json.loads(self.text)


@dataclass(frozen=True)
class ValidatedConfiguration:
    configuration: JsonValue
    battle_input: JsonValue
    rules_version: str
    summary: JsonValue | None = None

    @classmethod
    def from_frozen(cls, value):
        from arkrogue.core.contracts import validate_battle_input
        from arkrogue.core.errors import DomainError

        validate_battle_input(value)
        if "roguelike" not in value:
            return cls(JsonValue.of({}), JsonValue.of(value), "frozen-input")
        topic_entry = value.get("roguelike", {}).get("topic_entry", {})
        applied = {r["id"] for r in value["roguelike"]["relics"]}
        for index, relic in enumerate(value["roguelike"]["relics"]):
            if "_active_tool_" in relic["id"]:
                raise DomainError(
                    "战术道具不能作为藏品传入",
                    code="configuration.frozen_input_invalid",
                    phase="contract",
                    path=f"/roguelike/relics/{index}/id",
                )
        squad = value["roguelike"].get("squad")
        if squad:
            applied.add(squad.get("relic_id", squad["id"]))
        active_tool = None
        for index, effect in enumerate(topic_entry.get("extra_buffs", ())):
            if "_active_tool_" in effect["id"]:
                prefix = value["roguelike"]["topic_id"] + "_active_tool_"
                if (
                    active_tool
                    or effect["layer"] != 1
                    or not effect["id"].startswith(prefix)
                ):
                    raise DomainError(
                        "战术道具只能选择本主题的一件且不可叠层",
                        code="configuration.frozen_input_invalid",
                        phase="contract",
                        path=f"/roguelike/topic_entry/extra_buffs/{index}/id",
                    )
                active_tool = effect["id"]
            if effect["id"] in applied:
                raise DomainError(
                    f"附加效果重复指定 {effect['id']}",
                    code="configuration.frozen_input_invalid",
                    phase="contract",
                    path=f"/roguelike/topic_entry/extra_buffs/{index}/id",
                )
        seen_enemies = set()
        for index, enemy in enumerate(topic_entry.get("enemy_hp_ratios", ())):
            identifier = enemy["id"]
            if identifier in seen_enemies:
                raise DomainError(
                    f"敌人生命比例重复指定 {identifier}",
                    code="configuration.frozen_input_invalid",
                    phase="contract",
                    path=f"/roguelike/topic_entry/enemy_hp_ratios/{index}/id",
                )
            seen_enemies.add(identifier)
        temporary = topic_entry.get("temporary_operators", ())
        if temporary:
            roster_size = len(value["operators"])
            instances = set()
            for index, operator in enumerate(temporary):
                instance = operator["player_instance_id"]
                if instance <= roster_size or instance in instances:
                    raise DomainError(
                        f"临时角色实例编号 {instance} 与本场编队或临时名单重复",
                        code="configuration.frozen_input_invalid",
                        phase="contract",
                        path=f"/roguelike/topic_entry/temporary_operators/{index}/player_instance_id",
                    )
                instances.add(instance)
        return cls(JsonValue.of({}), JsonValue.of(value), "frozen-input")
