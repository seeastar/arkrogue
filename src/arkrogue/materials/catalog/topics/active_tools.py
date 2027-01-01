"""Extract selectable tactical tools separately from other card sources."""


def active_tools(detail, topic_id):
    result = {}
    for key, item in detail.get("items", {}).items():
        if not key.startswith(f"{topic_id}_active_tool_") or item.get("type") != 13:
            continue
        trap = detail["traps"][key]
        buffs = detail["relics"][key]["buffs"]
        inserts = [buff for buff in buffs if buff["key"] == "misc_insert_token_card"]
        if len(inserts) != 1 or trap["itemId"] != key:
            raise ValueError(f"战术道具定义不匹配 {key}")
        values = {row["key"]: row for row in inserts[0]["blackboard"]}
        count = values["cnt"]["value"]
        if (
            values["token_key"]["valueStr"] != trap["trapId"]
            or count <= 0
            or count != int(count)
        ):
            raise ValueError(f"战术道具装置或数量不匹配 {key}")
        result[key] = dict(
            id=key,
            name=item["name"],
            trap_id=trap["trapId"],
            description=trap["trapDesc"],
            count=int(count),
            buffs=buffs,
        )
    return result
