"""Load built-in material catalog rules when catalog generation needs them."""

from importlib import import_module

_catalog_validators = {}
_GRADE_ZERO_TOPICS = frozenset({"rogue_1"})


def ensure_builtin_topics():
    import_module(".rogue_6", __name__)
    import_module(".rogue_5", __name__)
    import_module(".rogue_3", __name__)
    import_module(".rogue_4", __name__)
    import_module(".rogue_2", __name__)


def register_catalog_validator(topic_id, validator):
    _catalog_validators[topic_id] = validator


def has_catalog_validator(topic_id):
    ensure_builtin_topics()
    return topic_id in _catalog_validators


def is_topic_catalog_stale(topic_id, payload):
    ensure_builtin_topics()
    validator = _catalog_validators.get(topic_id)
    if validator is None:
        return False
    return bool(validator(payload))


def fallback_extract_topic_extensions(topic_id, raw_topic):
    # 目录构建在独立进程中运行，只加载本次明确选择的可选主题。
    if topic_id in _GRADE_ZERO_TOPICS:
        from .grade_zero import extensions

        return extensions(raw_topic, topic_id)
    return {}


def registered_catalog_topic_ids():
    from ..stage_selection import _selectors
    from ..topic_extractors import _extractors

    ensure_builtin_topics()
    return tuple(sorted(_selectors.keys() | _extractors.keys()))
