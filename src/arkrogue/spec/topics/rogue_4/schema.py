"""Shape of the public Sarkaz (rogue_4) topic options."""

IDENTIFIER = {"type": "string", "minLength": 1, "maxLength": 256}
IDS = {"type": "array", "items": IDENTIFIER, "uniqueItems": True}
POSITIVE = {"type": "integer", "minimum": 1, "maximum": 2147483647}
NON_NEGATIVE = {"type": "integer", "minimum": 0, "maximum": 2147483647}


def group(**fields):
    return {"type": "object", "additionalProperties": False, "properties": fields}


SCHEMA = group(
    active_tool=IDENTIFIER,
    exploration=group(
        grade={"type": "integer", "minimum": 0, "maximum": 18},
        zone_id=IDENTIFIER,
        normal_zone_visits=POSITIVE,
        developments=IDS,
    ),
    variant={"type": "integer", "minimum": 0},
    disasters=IDS,
    fragment=group(
        carry_operators={"type": "array", "items": IDENTIFIER, "maxItems": 256},
        is_weight_limit={"type": "boolean"},
        count=NON_NEGATIVE,
        has_inspiration={"type": "boolean"},
        active_buffs=IDS,
    ),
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
