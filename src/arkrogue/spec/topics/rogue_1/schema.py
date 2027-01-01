"""Shape of the public Phantom & Crimson Solitaire topic options."""

IDENTIFIER = {"type": "string", "minLength": 1, "maxLength": 256}
IDS = {"type": "array", "items": IDENTIFIER, "uniqueItems": True}
NON_NEGATIVE = {"type": "integer", "minimum": 0, "maximum": 2147483647}


def group(**fields):
    return {"type": "object", "additionalProperties": False, "properties": fields}


SCHEMA = group(
    active_tool=IDENTIFIER,
    mode={"enum": ["normal", "casual"]},
    exploration=group(
        grade={"type": "integer", "minimum": 0, "maximum": 15},
        zone_id=IDENTIFIER,
        developments=IDS,
    ),
    variations=IDS,
    fusions=IDS,
    capsules=IDS,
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
