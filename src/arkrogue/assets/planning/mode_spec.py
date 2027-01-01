"""Resource selection revision and the frozen topic identifier."""

from arkrogue.core.wire_ids import NORMAL_BATTLE_INPUT_SCHEMA

NORMAL_MODE = "normal"
SELECTION_VERSION = "resource-selection-v91"


def battle_resource_mode(snapshot):
    if snapshot.get("schema") == NORMAL_BATTLE_INPUT_SCHEMA:
        return NORMAL_MODE
    return snapshot["roguelike"]["topic_id"]
