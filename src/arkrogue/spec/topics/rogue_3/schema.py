"""Shape of the public Sami topic options."""

IDENTIFIER = {"type": "string", "minLength": 1, "maxLength": 256}
IDS = {"type": "array", "items": IDENTIFIER, "uniqueItems": True}
POSITIVE = {"type": "integer", "minimum": 1, "maximum": 2147483647}
NON_NEGATIVE = {"type": "integer", "minimum": 0, "maximum": 2147483647}


def group(**fields):
    return {"type": "object", "additionalProperties": False, "properties": fields}


SCHEMA = group(
    active_tool=IDENTIFIER,
    exploration=group(
        grade={"type": "integer", "minimum": 0, "maximum": 15},
        normal_zone_visits=POSITIVE,
        developments=IDS,
    ),
    variant={"type": "integer", "minimum": 0},
    chaos=IDS,
    variations=IDS,
    totem_effects=IDS,
    temporary_operators={
        "type": "array",
        "items": {"oneOf": [IDENTIFIER, {"type": "object"}]},
        "maxItems": 1,
    },
    developments=IDS,
    development_override=group(
        attack_percent=NON_NEGATIVE,
        defense_percent=NON_NEGATIVE,
        hp_percent=NON_NEGATIVE,
        deployment_slots=NON_NEGATIVE,
    ),
)
