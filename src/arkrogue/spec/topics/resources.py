from arkrogue.core.contracts import TopicResources


def _duel_roots(topic, *, include_panels=True):
    directory = f"ui/rogueliketopic/topics/{topic}/roguelikeduel/"
    names = (
        "roguelike_duel_ui_plugin",
        "roguelike_duel_camera_plugin",
        *(("panel_battle_start", "panel_battle_result") if include_panels else ()),
    )
    return tuple(directory + name for name in names) + (
        "ui/rogueliketopic/topics/rogue_4/roguelikeduel/roguelike_duel_camera_plugin",
    )


def battle_resources(topic, *, include_duel_panels=True):
    return TopicResources(
        (
            "ui/rogueliketopic/topics/rogue_battle_topic_holder",
            f"ui/rogueliketopic/topics/{topic}/rogue_plugin",
        ),
        _duel_roots(topic, include_panels=include_duel_panels),
    )
