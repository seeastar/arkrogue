"""Build original battle effects without selecting topic rules or targets."""

from dataclasses import dataclass
import math

CHAR_PROFESSIONS = "warrior|sniper|tank|medic|support|caster|special|pioneer"
ENEMY_PROFESSIONS = CHAR_PROFESSIONS + "|token"


def _record(effect_key, **values):
    return {
        "key": effect_key,
        "blackboard": [
            {
                "key": name,
                "value": 0.0 if isinstance(value, str) else float(value),
                "valueStr": value if isinstance(value, str) else None,
            }
            for name, value in values.items()
        ],
    }


def _enemy_rune(effect_key, enemy_id, **values):
    # Rune 使用关卡别名；由版本适配层在读取本场 LevelData 后解析。
    return {**_record(effect_key, **values), "enemy_db_id": enemy_id}


def _global(key, **values):
    return _record("global_buff_normal", key=key, **values)


def _enemy_buff(key, *, level=None, enemy=None, exclude=None, **values):
    values["selector.profession"] = ENEMY_PROFESSIONS
    if level:
        values["selector.enemy_level_type"] = level
    if enemy:
        values["selector.enemy"] = enemy
    if exclude:
        values["selector.enemy_exclude"] = exclude
    return _global(key, **values)


def _trap_buff(key, ids, **values):
    return _global(
        key,
        **{
            "selector.side": "ALL",
            "selector.profession": "trap",
            "selector.char": ids,
            "selector.enemy": ids,
            **values,
        },
    )


def enemy_blackboard(enemy, parameter, value, *, talent=None, skill=None):
    """Assign one parameter on a specific enemy talent or skill."""
    if bool(talent) == bool(skill):
        raise ValueError("必须指定一个天赋或技能")
    target = {"talent_key": talent} if talent else {"skill_name": skill}
    field = "value_str" if isinstance(value, str) else "value"
    return _record(
        "enemy_talent_blackboard_assign" if talent else "enemy_skill_blackboard_assign",
        **{"selector.enemy": enemy, **target, "key": parameter, field: value},
    )


@dataclass(frozen=True)
class ZoneGrowth:
    """Attack and HP multipliers for one visit or a sequence of visits."""

    atk: float
    max_hp: float

    @classmethod
    def from_percent(cls, attack, health):
        return cls(1 + attack / 100, 1 + health / 100)

    def cumulative(self, visits, *, base_atk=1, base_hp=1):
        total = ZoneGrowth(self.atk**visits, self.max_hp**visits)
        for value in (total.atk * base_atk, total.max_hp * base_hp):
            if not math.isfinite(value) or value > 3.4028234663852886e38:
                raise OverflowError("累计区域倍率超过 Player 的单精度数值范围")
        return total

    def append_visit(self, buffs, traps, *, exclude_atk, exclude_hp, trap_ids):
        buffs.append(_enemy_buff("enemy_atk_down", atk=self.atk, exclude=exclude_atk))
        buffs.append(
            _enemy_buff("enemy_max_hp_down", max_hp=self.max_hp, exclude=exclude_hp)
        )
        if trap_ids:
            traps.append(_trap_buff("enemy_atk_down", trap_ids, atk=self.atk))
            traps.append(_trap_buff("enemy_max_hp_down", trap_ids, max_hp=self.max_hp))


_ATTRIBUTES = {
    "display_bat_attack": "atk",
    "display_bat_def": "def",
    "display_bat_max_hp": "max_hp",
}


class DevelopmentEffects:
    """Sum percentage bonuses and deployment slots across unlocked nodes."""

    def __init__(self, *, include_zero_attributes=False):
        self._percents = (
            dict.fromkeys(_ATTRIBUTES.values(), 0) if include_zero_attributes else {}
        )
        self.limit = 0

    @property
    def attributes(self):
        return {field: round(value / 100, 6) for field, value in self._percents.items()}

    def add(self, display):
        kind = display["displayType"]
        if kind in _ATTRIBUTES:
            field = _ATTRIBUTES[kind]
            self._percents[field] = self._percents.get(field, 0) + display["displayNum"]
        elif kind == "display_bat_char_limit":
            self.limit += display["displayNum"]
        else:
            return False
        return True

    def override(self, totals):
        """Replace selected totals in original display units, including explicit zeros."""
        for kind, amount in totals.items():
            if kind == "display_bat_char_limit":
                self.limit = amount
            else:
                self._percents[_ATTRIBUTES[kind]] = amount

    def records(self):
        attrs = self.attributes
        if any(attrs.values()):
            yield _record("char_attribute_mul", **attrs)
        if self.limit:
            yield _record("level_char_limit_add", value=self.limit)


def format_development_description(node):
    """Build a human-readable description from rawDesc or buffDisplayInfo."""
    raw_desc = [str(part).strip() for part in (node.get("rawDesc") or ()) if part]
    if raw_desc:
        return "，".join(raw_desc)
    parts = []
    for display in node.get("buffDisplayInfo") or ():
        if not isinstance(display, dict):
            continue
        label = display.get("tokenDesc") or display.get("displayType") or ""
        num = display.get("displayNum")
        if not label:
            continue
        if isinstance(num, (int, float)):
            suffix = "%" if display.get("displayForm") == 1 else ""
            parts.append(f"{label} {num:+g}{suffix}")
        else:
            parts.append(str(label))
    return "，".join(parts)


def development_has_battle_effect(node, *, is_gate=False):
    """Return whether a development tree node affects a single battle."""
    if is_gate:
        return True
    for display in node.get("buffDisplayInfo") or ():
        if not isinstance(display, dict):
            continue
        kind = display.get("displayType") or ""
        if kind.startswith("display_bat_") and kind != "display_bat_conceive":
            return True
    return False
