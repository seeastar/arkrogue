"""Shape of the public Sui topic options."""

IDENTIFIER = {"type": "string", "minLength": 1, "maxLength": 256}
IDS = {"type": "array", "items": IDENTIFIER, "uniqueItems": True}
POSITIVE = {"type": "integer", "minimum": 1, "maximum": 2147483647}


def group(**fields):
    return {"type": "object", "additionalProperties": False, "properties": fields}


EFFECTS = {
    "type": "array",
    "items": {
        "type": "object",
        "required": ["id"],
        "properties": {"id": IDENTIFIER, "layer": POSITIVE},
        "additionalProperties": False,
    },
    "maxItems": 512,
}
SCHEMA = group(
    active_tool=IDENTIFIER,
    exploration=group(
        grade={"type": "integer", "minimum": 0, "maximum": 18},
        zone_id=IDENTIFIER,
        normal_zone_visits=POSITIVE,
        developments=IDS,
    ),
    variant={"type": "integer", "minimum": 0},
    candle=group(holders={"type": "array", "items": IDENTIFIER, "maxItems": 256}),
    copper=group(active_effects=EFFECTS),
    extra_buffs=EFFECTS,
    wrath=IDS,
    sky=group(
        zone_type={"enum": ["NORMAL", "SP"]},
        sp_zone_node_type={"enum": ["NORMAL", "SKY"]},
        fail_protect={"type": "boolean"},
        battle_fail_display={"enum": ["NORMAL", "FAIL_R5_SKY"]},
    ),
    temporary_operators={
        "type": "array",
        "items": {"oneOf": [IDENTIFIER, {"type": "object"}]},
        "maxItems": 1,
    },
    enemy_hp_ratios={
        "type": "array",
        "maxItems": 2048,
        "items": {
            **group(
                id=IDENTIFIER, ratio={"type": "number", "minimum": 0, "maximum": 1}
            ),
            "required": ["id", "ratio"],
        },
    },
)
