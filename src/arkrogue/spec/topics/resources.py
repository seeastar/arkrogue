from arkrogue.core.contracts import TopicResources


def _duel_roots(topic):
    directory = f"ui/rogueliketopic/topics/{topic}/roguelikeduel/"
    return tuple(
        directory + name
        for name in (
            "roguelike_duel_ui_plugin",
            "roguelike_duel_camera_plugin",
            "panel_battle_start",
            "panel_battle_result",
        )
    ) + ("ui/rogueliketopic/topics/rogue_4/roguelikeduel/roguelike_duel_camera_plugin",)


def battle_resources(topic):
    return TopicResources(
        (
            "ui/rogueliketopic/topics/rogue_battle_topic_holder",
            f"ui/rogueliketopic/topics/{topic}/rogue_plugin",
        ),
        _duel_roots(topic),
    )
