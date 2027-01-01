"""Shared helpers for relic-to-stage bindings, hidden-group detection and mutual exclusion."""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain
from arkrogue.spec.diagnostics import issue


def stage_hidden_groups(details):
    """Collect all hidden group keys declared on a stage detail payload."""
    if not isinstance(details, dict):
        return set()
    groups = set()
    raw_groups = details.get("hidden_groups")
    if isinstance(raw_groups, dict):
        groups.update(k for k in raw_groups if isinstance(k, str) and k)
    elif isinstance(raw_groups, (list, tuple, set)):
        groups.update(k for k in raw_groups if isinstance(k, str) and k)
    for enemy in details.get("enemies") or ():
        if isinstance(enemy, dict):
            for key in enemy.get("hidden_groups") or ():
                if isinstance(key, str) and key:
                    groups.add(key)
    for wave in details.get("waves") or ():
        if not isinstance(wave, dict):
            continue
        for fragment in wave.get("fragments") or ():
            if not isinstance(fragment, dict):
                continue
            for action in fragment.get("actions") or ():
                if not isinstance(action, dict):
                    continue
                key = action.get("hiddenGroup") or action.get("hidden_group")
                if isinstance(key, str) and key:
                    groups.add(key)
    return groups


def stage_hidden_tokens(details):
    """Collect all hidden token / device IDs on a stage detail payload."""
    if not isinstance(details, dict):
        return set()
    tokens = {
        token
        for token in (details.get("hidden_token_ids") or ())
        if isinstance(token, str) and token
    }
    for device in details.get("devices") or ():
        if isinstance(device, dict) and isinstance(device.get("id"), str):
            tokens.add(device["id"])
    return tokens


def build_exclusive_group(catalog_data, *, group_id, title, note, specs):
    """Build a declarative exclusive relic group payload for stage_hints."""
    relics = catalog_collection(catalog_data, "relics")
    options = []
    for relic_id, mode, effect in specs:
        row = relics.get(relic_id)
        if not isinstance(row, dict):
            continue
        options.append(
            {
                "id": relic_id,
                "name": row.get("name") or relic_id,
                "mode": mode,
                "effect": effect,
                "usage": plain(row.get("usage")),
            }
        )
    if not options:
        return None
    return {
        "id": group_id,
        "title": title,
        "note": note,
        "options": options,
    }


def exclusive_group_warning(
    held_relic_ids,
    catalog_data,
    *,
    relic_ids,
    code,
    message_template,
    path="/relics",
):
    """Return a non-blocking warning when multiple mutually exclusive relics are held."""
    held = [rid for rid in relic_ids if rid in held_relic_ids]
    if len(held) <= 1:
        return None
    relics_table = catalog_collection(catalog_data, "relics")
    names = "、".join(
        f"「{(relics_table.get(rid) or {}).get('name') or rid}」" for rid in held
    )
    return issue(path, code, message_template.format(names=names))


def resolve_forward_stage_rules(catalog_data, stage_id, relics, rules):
    """Apply forward-only stage replacement rules without forcing fallback.

    Each rule is ``(required_relic_ids, base_stage, target_stage, blocker_relic_ids)``.
    If the user selected ``base_stage`` and holds all ``required_relic_ids`` (and none
    of ``blocker_relic_ids``), switch to ``target_stage`` when present in catalog.
    Explicitly selecting ``target_stage`` without holding the relics is preserved so
    users can freely test enhanced maps; callers emit warnings separately.
    """
    held = {row.get("id") for row in (relics or ()) if isinstance(row, dict)}
    stages = catalog_collection(catalog_data, "stages")
    for required, base, target, blockers in rules:
        if stage_id != base:
            continue
        if all(rid in held for rid in required) and not any(
            rid in held for rid in blockers
        ):
            if target in stages:
                return target
    return stage_id


def stage_rule_warnings(
    requested_stage,
    actual_stage,
    relics,
    catalog_data,
    rules,
    *,
    allow_missing_target=True,
):
    """Build bidirectional warnings for relic-driven stage variants."""
    held = {row.get("id") for row in (relics or ()) if isinstance(row, dict)}
    relics_table = catalog_collection(catalog_data, "relics")
    stages_table = catalog_collection(catalog_data, "stages")
    warnings = []
    for required, base, target, blockers in rules:
        req_names = "、".join(
            f"「{(relics_table.get(rid) or {}).get('name') or rid}」"
            for rid in required
        )
        if requested_stage == base and actual_stage == target:
            target_name = (stages_table.get(target) or {}).get("name") or target
            warnings.append(
                issue(
                    "/stage",
                    "cli.stage_variant_relic_active",
                    f"已携带 {req_names}，实际将自动进入变体关「{target_name}」（{target}）。",
                )
            )
            break
        if (
            allow_missing_target
            and requested_stage == target
            and actual_stage == target
            and (
                not all(rid in held for rid in required)
                or any(rid in held for rid in blockers)
            )
        ):
            missing = [rid for rid in required if rid not in held]
            if missing:
                missing_names = "、".join(
                    f"「{(relics_table.get(rid) or {}).get('name') or rid}」"
                    for rid in missing
                )
                warnings.append(
                    issue(
                        "/stage",
                        "cli.stage_variant_relic_missing",
                        f"所选变体/加强态关卡原版需携带 {missing_names}；当前已按所选关卡保留配置，如需还原原版条件请补充对应藏品。",
                    )
                )
                break
    return warnings
