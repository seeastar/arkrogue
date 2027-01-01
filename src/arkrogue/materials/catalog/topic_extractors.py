"""Dispatch topic-specific extensions from original tables."""

from .topics import ensure_builtin_topics, fallback_extract_topic_extensions

__all__ = (
    "register_extractor",
    "unregister_extractor",
    "extract_topic_extensions",
)

_extractors = {}


def register_extractor(topic_id, extract):
    ensure_builtin_topics()
    if topic_id in _extractors:
        raise ValueError(f"主题目录提取器已注册：{topic_id}")
    _extractors[topic_id] = extract


def unregister_extractor(topic_id):
    ensure_builtin_topics()
    del _extractors[topic_id]


def extract_topic_extensions(topic_id, raw_topic):
    ensure_builtin_topics()
    extract = _extractors.get(topic_id)
    if extract is None:
        return fallback_extract_topic_extensions(topic_id, raw_topic)
    return extract(raw_topic)
