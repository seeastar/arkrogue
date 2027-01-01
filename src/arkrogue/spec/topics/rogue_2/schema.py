"""Shape of the public Mizuki & Caerula Arbor topic options."""

IDENTIFIER = {"type": "string", "minLength": 1, "maxLength": 256}
IDS = {"type": "array", "items": IDENTIFIER, "uniqueItems": True}
POSITIVE = {"type": "integer", "minimum": 1, "maximum": 2147483647}
NON_NEGATIVE = {"type": "integer", "minimum": 0, "maximum": 2147483647}


def group(**fields):
    return {"type": "object", "additionalProperties": False, "properties": fields}


SCHEMA = group(
    active_tool=IDENTIFIER,
    mode={"enum": ["normal", "casual"]},
    exploration=group(
        grade={"type": "integer", "minimum": 0, "maximum": 18},
        normal_zone_visits=POSITIVE,
        zone_id=IDENTIFIER,
        developments=IDS,
    ),
    san={"type": "integer", "minimum": 0, "maximum": 100},
    dice_roll={
        "type": "array",
        "items": {"type": "integer", "minimum": 1, "maximum": 12},
        "maxItems": 64,
    },
    battle_dice=IDENTIFIER,
    squad_buffs=IDS,
    variations=IDS,
    developments=IDS,
    development_override=group(
        attack_percent=NON_NEGATIVE,
        defense_percent=NON_NEGATIVE,
        hp_percent=NON_NEGATIVE,
        deployment_slots=NON_NEGATIVE,
    ),
)
