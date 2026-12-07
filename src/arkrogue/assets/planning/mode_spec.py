"""Resource selection revision and the frozen topic identifier."""

SELECTION_VERSION = "resource-selection-v90"


def battle_resource_mode(snapshot):
    return snapshot["roguelike"]["topic_id"]
