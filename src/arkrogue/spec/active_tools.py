"""Describe hand cards and map devices without rolling or applying effects."""

from collections import Counter

from .battle_configuration import catalog_collection
from .topics.registry import get_topic


def _effect(category, name, description):
    return dict(category=category, name=name, description=description, targets=[])


def device_sources(snapshot, catalog, details):
    rogue = snapshot.get("roguelike") or {}
    if not catalog or not rogue.get("topic_id"):
        return []
    ext = catalog.data.get("extensions", {}).get("exploration", {})
    tools = ext.get("active_tools")
    if not tools:
        return []
    names = {tool["trap_id"]: tool["name"] for tool in tools.values()}
    names.update(ext.get("device_names", {}))
    sources = []
    extras = (rogue.get("topic_entry") or {}).get("extra_buffs", ())
    metadata = getattr(get_topic(rogue["topic_id"]), "extra_buff_display_meta", None)
    labels = metadata(ext) if extras and metadata else {}
    for choice in extras:
        key = choice["id"]
        if tool := tools.get(key):
            sources.append(
                _effect(
                    "战术道具", f"{tool['name']} ×{tool['count']}", tool["description"]
                )
            )
        elif key in labels:
            info = labels[key]
            definition = ext.get("extra_definitions", {}).get(key, {})
            sources.extend(
                _insertions(info["category"], info["name"], definition, names)
            )
    if rogue.get("relics"):
        relics = catalog_collection(catalog.data, "relics")
        for choice in rogue["relics"]:
            relic = relics.get(choice["id"])
            if relic:
                sources.extend(_insertions("藏品", relic["name"], relic, names))
                for buff in relic.get("buffs") or ():
                    if buff["key"] == "global_buff_normal" and any(
                        row["key"] == "key"
                        and (row.get("valueStr") or "").endswith("_modify_cost[trap]")
                        for row in buff["blackboard"]
                    ):
                        sources.append(
                            _effect("装置费用", relic["name"], relic.get("usage") or "")
                        )
    layout = (rogue.get("entry") or {}).get("box_layout") or {}
    replaced = layout.get("replace_types") or ()
    rows = Counter()
    for row in (details or {}).get("stage_devices", ()):
        if row["placed"] and row["id"] in replaced:
            continue
        rows[row["placed"], row["name"], row["count"]] += 1
    for (placed, name, count), copies in rows.items():
        amount = f" ×{count * copies:g}" if count is not None and count > 0 else ""
        sources.append(
            _effect(
                "地图预置" if placed else "关卡手牌",
                name + amount,
                snapshot["stage"]["name"],
            )
        )
    return sources


def _insertions(category, name, definition, names):
    for buff in definition.get("buffs") or ():
        kind = buff["key"]
        if kind not in {"misc_insert_token_card", "misc_random_insert_token_card"}:
            continue
        values = {
            b["key"]: b.get("valueStr") or b.get("value") for b in buff["blackboard"]
        }
        keys = values["token_key"].split("|")
        options = "、".join(names.get(key, key) for key in keys)
        if kind == "misc_random_insert_token_card":
            text = f"随机获得 {values['count']:g} 件，候选为{options}"
        else:
            condition = (
                "投出时获得" if values.get("trig_type") == "TAKE_OUT" else "获得"
            )
            text = f"{condition}{options} ×{values['cnt']:g}"
        yield _effect(category + "装置", name, text)
