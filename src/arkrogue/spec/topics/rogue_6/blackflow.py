"""Resolve Black Forest blackflow hound hidden groups from stage data."""

from __future__ import annotations


from arkrogue.spec.briefing_groups import already_enabled_groups

BLACKFLOW_HOUND_ID = "enemy_2137_shsdgo"
PHASE_LABELS = ("早期", "中期", "晚期")


def validate_stage_details(stage_id, stage_details):
    """Load and validate full wave and route data for blackflow group selection."""
    if stage_details is None:
        raise ValueError(f"黑流地脉选组缺少关卡 {stage_id} 的原图波次与路线数据读取器")
    try:
        details = stage_details(stage_id)
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(
            f"黑流地脉读取关卡 {stage_id} 原图数据失败：{error}"
        ) from error
    if (
        not isinstance(details, dict)
        or not isinstance(details.get("waves"), list)
        or not isinstance(details.get("geometry"), dict)
        or "routes" not in details["geometry"]
    ):
        raise ValueError(f"关卡 {stage_id} 缺少黑流地脉选组所需的完整波次或路线数据")
    return details


def _valid_hound_spawn(action, geometry):
    routes = geometry.get("extraRoutes" if action.get("useExtraRoute") else "routes")
    index = action.get("routeIndex")
    return (
        action.get("actionType", 0) == 0
        and action.get("managedByScheduler") is True
        and action.get("key") == BLACKFLOW_HOUND_ID
        and not action.get("randomSpawnGroupKey")
        and not action.get("randomSpawnGroupPackKey")
        and type(action.get("count")) is int
        and action["count"] > 0
        and isinstance(routes, (list, tuple))
        and type(index) is int
        and 0 <= index < len(routes)
        and routes[index] is not None
    )


def scan_blackflow_candidates(details, *, enabled_groups=()):
    """Only enable groups consisting entirely of scheduled, fixed hound spawns."""
    geometry = details["geometry"]
    # 开启隐藏组会同时启用同名分支动作，不能只计算其中可用的猎犬。
    excluded = {
        action.get("hiddenGroup")
        for branch in (geometry.get("branches") or {}).values()
        for phase in branch.get("phases") or ()
        for action in phase.get("actions") or ()
    }
    counts = {}
    for wave in details["waves"]:
        for fragment in wave.get("fragments") or ():
            for action in fragment.get("actions") or ():
                group = action.get("hiddenGroup")
                if not isinstance(group, str) or not group:
                    continue
                if not _valid_hound_spawn(action, geometry):
                    excluded.add(group)
                    continue
                counts[group] = counts.get(group, 0) + action["count"]
    eligible = {key: n for key, n in counts.items() if key not in excluded}
    return {
        key: n for key, n in eligible.items() if key not in enabled_groups
    }, eligible


def _available_groups_hint(candidates):
    if not candidates:
        return "当前关卡没有可用的黑流猎犬候选隐藏组"
    items = ", ".join(
        f"{group}({count}只)" for group, count in sorted(candidates.items())
    )
    return f"可用候选组：{items}"


def blackflow_stage_groups(details, *, difficulty=1):
    """List selectable blackflow hound groups for stage catalog views."""
    if (
        not isinstance(details, dict)
        or not isinstance(details.get("waves"), list)
        or not isinstance(details.get("geometry"), dict)
        or "routes" not in details["geometry"]
    ):
        return []
    raw_hidden = details.get("hidden_groups")
    if isinstance(raw_hidden, dict):
        enabled = {group for group, active in raw_hidden.items() if active is True}
    else:
        enabled = already_enabled_groups(details, difficulty)
    candidates, _ = scan_blackflow_candidates(details, enabled_groups=enabled)
    return [
        {"group": group, "hound_count": count}
        for group, count in sorted(candidates.items())
    ]


def phase_allowed_candidates(candidates, phase):
    """Filter candidates to min-count groups in early/mid and max-count in late."""
    if not candidates:
        return {}
    target = max(candidates.values()) if phase == 2 else min(candidates.values())
    return {
        group: count for group, count in sorted(candidates.items()) if count == target
    }


def resolve_blackflow_group(
    stage_id,
    difficulty,
    phase,
    *,
    selected_group=None,
    stage_details,
    rogue=None,
    extra_records=(),
):
    """Validate candidate blackflow groups and apply an explicit manual selection."""
    details = validate_stage_details(stage_id, stage_details)
    enabled = already_enabled_groups(
        details, difficulty, rogue=rogue, extra_records=extra_records
    )
    candidates, all_counts = scan_blackflow_candidates(details, enabled_groups=enabled)
    sorted_stage_candidates = dict(sorted(candidates.items()))
    allowed_candidates = phase_allowed_candidates(candidates, phase)
    sorted_all = dict(sorted(all_counts.items()))
    excluded_enabled = sorted(enabled & set(all_counts))
    phase_label = PHASE_LABELS[phase]

    if selected_group is None:
        return {
            "stage_id": stage_id,
            "phase": phase_label,
            "selection_mode": "unselected",
            "candidate_counts": allowed_candidates,
            "stage_candidate_counts": sorted_stage_candidates,
            "all_group_counts": sorted_all,
            "excluded_enabled_groups": excluded_enabled,
            "selected_group": None,
            "hound_count": 0,
        }

    if not isinstance(selected_group, str) or not selected_group:
        raise ValueError("黑流地脉出怪组（blackflow_group）必须为非空字符串")
    if selected_group in allowed_candidates:
        return {
            "stage_id": stage_id,
            "phase": phase_label,
            "selection_mode": "manual",
            "candidate_counts": allowed_candidates,
            "stage_candidate_counts": sorted_stage_candidates,
            "all_group_counts": sorted_all,
            "excluded_enabled_groups": excluded_enabled,
            "selected_group": selected_group,
            "hound_count": allowed_candidates[selected_group],
        }
    hint = _available_groups_hint(allowed_candidates)
    if selected_group in sorted_stage_candidates:
        raise ValueError(
            f"黑流地脉出怪组 {selected_group}（{sorted_stage_candidates[selected_group]}只）"
            f"不符合{phase_label}数量规则；{phase_label}{hint}"
        )
    if selected_group in all_counts:
        raise ValueError(
            f"黑流地脉出怪组 {selected_group} 已由当前关卡或已有效果启用，无需重复选择；{hint}"
        )
    raise ValueError(
        f"黑流地脉出怪组 {selected_group} 在关卡 {stage_id} 不可用；{hint}"
    )
