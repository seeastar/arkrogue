"""Registered topic rules used to compile and describe battles."""

from collections.abc import Callable, Mapping
from typing import Protocol

from arkrogue.core.contracts import TopicResources
from arkrogue.core.errors import DomainError


class TopicDefinition(Protocol):
    ID: str
    NAME: str
    resources: TopicResources
    describe: Callable
    summarize: Callable
    validate_compiled: Callable
    adapt_spec: Callable
    expand: Callable
    default_topic_options: Callable
    effect_warnings: Callable
    effect_hints: Callable
    stage_hints: Callable
    catalog_rows: Callable
    stage_summary: Callable
    # Optional extensions read via getattr(..., default):
    # extra_buff_display_meta: Callable[..., dict]
    # validate_frozen_entry: Callable[..., list[dict]]
    # battle_master_chars: frozenset[str]
    # brief_resource_fields: Mapping[str, str]
    # brief_global_modifiers: Callable[..., list[tuple] | None]


_topics: dict[str, TopicDefinition] = {}
_builtins_loaded: bool = False
_unused_mapping = Mapping


def _ensure_builtin_topics():
    global _builtins_loaded
    if _builtins_loaded:
        return
    _builtins_loaded = True
    try:
        from .rogue_6 import topic as rogue_6_topic
        from .rogue_5 import topic as rogue_5_topic
        from .rogue_3 import topic as rogue_3_topic
        from .rogue_4 import topic as rogue_4_topic
        from .rogue_2 import topic as rogue_2_topic
    except Exception:
        _builtins_loaded = False
        raise

    for builtin in (
        rogue_6_topic,
        rogue_5_topic,
        rogue_4_topic,
        rogue_3_topic,
        rogue_2_topic,
    ):
        _topics.setdefault(builtin.ID, builtin)


def register_topic(topic: TopicDefinition):
    from jsonschema import Draft202012Validator

    if topic.ID in _topics:
        raise ValueError(f"主题已注册：{topic.ID}")
    Draft202012Validator.check_schema(topic.describe()["topic_schema"])
    _topics[topic.ID] = topic


def unregister_topic(topic_id):
    del _topics[topic_id]


def list_topics():
    _ensure_builtin_topics()
    return tuple(_topics.values())


def get_topic(topic_id):
    topics = list_topics()
    if topic_id is None and len(topics) == 1:
        return topics[0]
    for topic in topics:
        if topic.ID == topic_id:
            return topic
    raise DomainError(
        f"不支持的主题：{topic_id}", code="configuration.topic_unsupported"
    )
