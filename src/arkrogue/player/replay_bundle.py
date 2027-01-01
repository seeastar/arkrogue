"""Portable replay archives and the local two-bucket library."""

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from uuid import uuid4

from arkrogue.core.contracts import validate
from arkrogue.core.files import atomic_json
from arkrogue.core.layout import os_path
from arkrogue.core.state_access import file_lock
from .operation_records import validate_journal
from .replay_guide import build_replay_guide as build_replay_guide
from .replay_guide import render_replay_guide_markdown as render_replay_guide_markdown


def _clean(text):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "", text)
    value = "-".join(value.split()).strip(". ")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?", value):
        value = "_" + value
    return value


def default_replay_title(source):
    grade = source.get("grade")
    suffix = (f"_N{grade}" if grade is not None else "") + (
        f"_{source['operator_count']}人_{source['relic_count']}藏"
    )
    return (
        (_clean(source["stage_name"]) or "关卡")[: max(1, 32 - len(suffix))] + suffix
    )[:32]


def format_replay_filename(bundle):
    source = bundle["source"]
    stamp = (
        datetime.fromisoformat(bundle["created_utc"])
        .astimezone()
        .strftime("%Y%m%d-%H%M%S")
    )
    title = _clean(bundle.get("name", ""))[:32] or default_replay_title(source)
    tail = f"_{title}_{source['outcome']}_{bundle['id'][:6]}.replay.json"
    stage = _clean(source["stage_id"]) or "stage"
    return f"{stamp}_{stage[: 94 - len(stamp) - len(tail)]}{tail}"


def format_guide_filename(bundle):
    return format_replay_filename(bundle).removesuffix(".replay.json") + ".axis.md"


def count_same_timestamp_pairs(journal):
    logs = journal["logs"]
    return sum(a["timestamp"] == b["timestamp"] for a, b in zip(logs, logs[1:]))


def validate_replay_bundle(bundle):
    validate("cli/replay-bundle.schema.json", bundle)
    created = datetime.fromisoformat(bundle["created_utc"])
    if created.tzinfo is None or created.utcoffset().total_seconds():
        raise ValueError("回放保存时间必须使用 UTC")
    replay, source = bundle["replay"], bundle["source"]
    journal = replay["journal"]
    validate_journal(journal)
    if any(
        a["timestamp"] > b["timestamp"]
        for a, b in zip(journal["logs"], journal["logs"][1:])
    ):
        raise ValueError("操作时间顺序无效")
    if any(source[k] != replay[k] for k in ("stage_id", "topic_id")):
        raise ValueError("回放摘要与操作记录的主题或关卡不一致")
    if source["action_count"] != len(journal["logs"]) or source[
        "same_timestamp_pairs"
    ] != count_same_timestamp_pairs(journal):
        raise ValueError("回放摘要与操作数量不一致")
    metadata = journal["metadata"]
    if metadata.get("stageId", source["stage_id"]) != source["stage_id"]:
        raise ValueError("原版日志关卡与回放不一致")
    if "guide" in bundle:
        guide = bundle["guide"]
        if guide["setup"]["seed"] != journal["randomSeed"] or guide["setup"][
            "duel_confirmation_frame"
        ] != replay.get("duel_confirmation", {}).get("frame"):
            raise ValueError("操作轴的种子或选敌确认帧与原版日志不一致")
        steps = guide["steps"]
        if len(steps) != len(journal["logs"]) or any(
            step["timestamp"] != log["timestamp"]
            or step["char_id"] != log["signiture"]["charId"]
            for step, log in zip(steps, journal["logs"])
        ):
            raise ValueError("操作轴与原版日志不一致")
    if bundle["frozen"] is not None:
        frozen = bundle["frozen"]
        if (
            frozen["roguelike"]["topic_id"] != source["topic_id"]
            or frozen["stage"]["id"] != source["stage_id"]
        ):
            raise ValueError("回放冻结输入与主题或关卡不一致")
    if bundle["spec"] is not None and bundle["spec"]["topic_id"] != source["topic_id"]:
        raise ValueError("回放规格主题不一致")
    return bundle


def check_replay_compatibility(bundle, compiled_frozen, current_version):
    validate_replay_bundle(bundle)
    replay = bundle["replay"]
    if (
        compiled_frozen["roguelike"]["topic_id"] != replay["topic_id"]
        or compiled_frozen["stage"]["id"] != replay["stage_id"]
    ):
        raise ValueError("回放与本机编译的主题或关卡不一致")
    if (compiled_frozen["stage"]["node_type"] == 262144) != (
        "duel_confirmation" in replay
    ):
        raise ValueError("狭路相逢选敌确认帧与关卡类型不匹配")
    temporary = (
        compiled_frozen["roguelike"]
        .get("topic_entry", {})
        .get("temporary_operators", [])
    )
    roster = {
        op.get(key)
        for op in [*compiled_frozen["operators"], *temporary]
        for key in ("id", "template_id", "base_id")
    }
    for log in replay["journal"]["logs"]:
        char = log["signiture"]["charId"]
        if char.startswith("char_") and char not in roster:
            raise ValueError(f"回放干员不在本场编队中：{char}")
    warnings = []
    version = getattr(current_version, "material_version", current_version)
    if bundle["source"]["material_version"] != version:
        warnings.append(
            f"材料版本不同（记录 {bundle['source']['material_version']}，本机 {version}），代理可能偏轴"
        )
    pairs = count_same_timestamp_pairs(replay["journal"])
    if pairs:
        warnings.append(f"有 {pairs} 对相邻操作使用同一时间戳，回放顺序可能变化")
    return warnings


def make_replay_bundle(replay, *, frozen, spec, guide, topic_name, outcome, profile):
    stage, rogue = frozen["stage"], frozen["roguelike"]
    topic = (spec or {}).get("topic", {})
    journal = replay["journal"]
    metadata = journal["metadata"]
    source = dict(
        outcome=outcome,
        topic_id=rogue["topic_id"],
        topic_name=topic_name,
        stage_id=stage["id"],
        stage_name=stage["name"],
        stage_code=stage["code"],
        grade=guide["setup"].get(
            "grade", topic.get("exploration", {}).get("grade", topic.get("grade"))
        ),
        operator_count=len(frozen["operators"]),
        relic_count=len(rogue["relics"]),
        material_version=frozen["material_version"],
        client_profile_id=profile,
        action_count=len(journal["logs"]),
        same_timestamp_pairs=count_same_timestamp_pairs(journal),
        play_time_seconds=metadata["standardPlayTime"],
        remaining_life_point=metadata["remainingLifePoint"],
    )
    return dict(
        schema="arkrogue-replay-bundle-v1",
        id=uuid4().hex,
        created_utc=datetime.now(timezone.utc).isoformat(),
        name=default_replay_title(source),
        source=source,
        spec=spec,
        frozen=None if spec else frozen,
        replay=replay,
        guide=guide,
    )


def _root(state):
    return Path(state) / "records" / "replays"


def _lock(state):
    return file_lock(os_path(_root(state) / ".library.lock"))


def _entries(state, bucket):
    if bucket not in ("auto", "saved"):
        raise ValueError("回放分区无效")
    entries = []
    for path in os_path(_root(state) / bucket).glob("*.replay.json"):
        try:
            data = validate_replay_bundle(json.loads(os_path(path).read_bytes()))
        except (FileNotFoundError, ValueError):
            continue
        entries.append((path, data))
    return sorted(
        entries,
        key=lambda item: datetime.fromisoformat(item[1]["created_utc"]),
        reverse=True,
    )


def _find(state, bucket, replay_id):
    for path, data in _entries(state, bucket):
        if replay_id is None or data["id"] == replay_id:
            return path, data
    raise ValueError("未找到指定回放" if replay_id else "暂无回放")


def list_replays(state):
    with _lock(state):
        return {
            bucket: [
                dict(
                    id=data["id"],
                    name=data.get("name") or default_replay_title(data["source"]),
                    created_utc=data["created_utc"],
                    source=data["source"],
                    filename=path.name,
                )
                for path, data in _entries(state, bucket)
            ]
            for bucket in ("auto", "saved")
        }


def load_replay(state, bucket, replay_id=None):
    with _lock(state):
        return _find(state, bucket, replay_id)[1]


def _write(state, bucket, data):
    validate_replay_bundle(data)
    path = os_path(_root(state) / bucket / format_replay_filename(data))
    while path.exists():
        data = dict(data, id=uuid4().hex)
        path = os_path(_root(state) / bucket / format_replay_filename(data))
    atomic_json(path, data, compact=True)
    return data


def save_auto_replay(state, bundle, *, max_entries=5):
    if max_entries < 1:
        raise ValueError("自动保存条数必须为正数")
    with _lock(state):
        data = _write(state, "auto", bundle)
        for path, _ in _entries(state, "auto")[max_entries:]:
            os_path(path).unlink()
        return data


def _title(name):
    title = _clean(name)[:32].rstrip(".") if isinstance(name, str) else ""
    if not title:
        raise ValueError("请填写有效的回放名称")
    return title


def _save_permanent(state, bundle, name):
    validate_replay_bundle(bundle)
    title = (
        _title(name)
        if name is not None
        else bundle.get("name") or default_replay_title(bundle["source"])
    )
    return _write(
        state,
        "saved",
        dict(
            bundle,
            id=uuid4().hex,
            name=title,
            created_utc=datetime.now(timezone.utc).isoformat(),
        ),
    )


def save_permanent_replay(state, bundle, *, name=None):
    with _lock(state):
        return _save_permanent(state, bundle, name)


def promote_auto_replay(state, auto_id=None, *, name=None):
    with _lock(state):
        return _save_permanent(state, _find(state, "auto", auto_id)[1], name)


def rename_permanent_replay(state, replay_id, name):
    if not replay_id:
        raise ValueError("缺少回放编号")
    with _lock(state):
        path, data = _find(state, "saved", replay_id)
        updated = dict(data, name=_title(name))
        target = os_path(path.with_name(format_replay_filename(updated)))
        if path != target and target.exists():
            raise ValueError("同名文件已存在")
        if str(path) != str(target):
            os_path(path).rename(target)
        try:
            atomic_json(target, updated, compact=True)
        except OSError:
            if str(path) != str(target):
                target.rename(os_path(path))
            raise
        return updated


def delete_replay(state, bucket, replay_id):
    if not replay_id:
        raise ValueError("缺少回放编号")
    with _lock(state):
        path, _ = _find(state, bucket, replay_id)
        os_path(path).unlink()
    return {"deleted": replay_id}
