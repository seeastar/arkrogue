"""Opt in to experimental gameplay rules for one command."""

from contextlib import contextmanager


OPTIONAL_TOPICS = {
    "rogue_1": (1, "傀影与猩红孤钻"),
    "rogue_2": (2, "水月与深蓝之树"),
    "rogue_3": (3, "探索者的银凇止境"),
    "rogue_4": (4, "萨卡兹的无终奇语"),
}


@contextmanager
def activate_extension(identifier):
    from .registry import register_topic, unregister_topic

    if identifier not in OPTIONAL_TOPICS:
        raise ValueError(f"未知玩法扩展：{identifier}")
    from .grade_zero.topic import GradeZeroTopic

    topic = GradeZeroTopic(*OPTIONAL_TOPICS[identifier])

    register_topic(topic)
    try:
        yield topic
    finally:
        unregister_topic(topic.ID)
