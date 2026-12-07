"""Extract topic-specific extensions from original tables."""

_extractors = {}


def register_extractor(topic_id, extract):
    if topic_id in _extractors:
        raise ValueError(f"主题目录提取器已注册：{topic_id}")
    _extractors[topic_id] = extract


def extract_topic_extensions(topic_id, raw_topic):
    extract = _extractors.get(topic_id)
    return extract(raw_topic) if extract else {}


def scrap_catalog(topic):
    detail = topic["details"]["rogue_6"]
    module = topic["modules"]["rogue_6"]["scrap"]
    archive = detail["archiveComp"]["scrap"]["scraps"]
    types = module["scrapItemToType"]
    items = {key: row for key, row in detail["items"].items() if row["type"] == 48}
    result = {}
    for type_id, kind, field in (
        (1, "MOVE", "moveScrapData"),
        (2, "GOODS", "goodsScrapData"),
        (3, "PASSIVE", "passiveScrapData"),
    ):
        for key, definition in module[field].items():
            item = items.get(key, {})
            if (
                key in result
                or types.get(key) != type_id
                or item.get("id") != key
                or not item.get("name")
                or definition["scrapId"] != key
                or archive.get(key, {}).get("scrapId") != key
            ):
                raise ValueError(f"零件目录、物品和图鉴身份不一致：{key}")
            result[key] = {
                "id": key,
                "name": item["name"],
                "kind": kind,
                "usage": definition["scrapDesc"],
                "node": definition.get("node"),
                "definition": definition,
            }
            if kind == "MOVE":
                range_id = definition["range"]
                range_data = module["moveScrapRangeData"].get(range_id)
                if (
                    range_id is not None
                    and (
                        not isinstance(range_data, dict)
                        or range_data.get("id") != range_id
                    )
                ) or (range_id is None and definition["rangeType"] == 0):
                    raise ValueError(f"加工品缺少匹配的原版移动范围：{key}")
                result[key]["range_data"] = range_data
    if (
        set(result) != set(types)
        or set(result) != set(archive)
        or set(result) != set(items)
    ):
        raise ValueError("零件目录分类未完整覆盖原版物品和图鉴")
    return result


def exploration_catalog(topic):
    detail = topic["details"]["rogue_6"]
    weather = topic["modules"]["rogue_6"]["weather"]
    development = topic["customizeData"]["rl06"]

    def difficulties_by_identity(rows):
        result = {}
        for row in rows:
            key = f"{row['modeDifficulty']}:{row['grade']}"
            if key in result:
                raise ValueError(f"原版难度的模式与等级身份重复：{key}")
            result[key] = row
        return result

    definitions = difficulties_by_identity(detail["difficulties"])
    extensions = difficulties_by_identity(development["difficulties"])
    groups = detail["difficultyUpgradeRelicGroups"]
    for group_id, group in groups.items():
        for row in group["relicData"]:
            if row["relicId"] not in detail["relics"]:
                raise ValueError(
                    f"原版难度藏品组引用不存在的效果条目：{group_id}/{row['relicId']}"
                )

    def relic_choices(definition):
        if definition is None:
            return None
        choices = {}
        for group_id, group in groups.items():
            selected = None
            # GetRelicItemIdByEquivalentGrade32061：按原列表保留最后一个合格项。
            for row in group["relicData"]:
                if row["equivalentGrade"] <= definition["equivalentGrade"]:
                    selected = row["relicId"]
            choices[group_id] = selected
        return choices

    difficulties = {
        key: {
            "id": key,
            "name": definitions.get(key, {}).get("name"),
            "definition": definitions.get(key),
            "topic_extension": extensions.get(key),
            "relic_choices_by_table_equivalent_grade": relic_choices(
                definitions.get(key)
            ),
        }
        for key in sorted(
            definitions.keys() | extensions.keys(),
            key=lambda key: tuple(int(part) for part in key.split(":")),
        )
    }
    portals = detail["gameConst"]["portalZones"]
    if len(set(portals)) != len(portals) or set(portals) - detail["zones"].keys():
        raise ValueError("原版门户区域名单重复或引用不存在的区域")
    for entries in (
        detail["zones"],
        weather["mainWeatherData"],
        weather["subWeatherData"],
        detail["variationData"],
    ):
        for key, row in entries.items():
            if row["id"] != key:
                raise ValueError(f"原版探索资料的字典键与身份不符：{key}")
    return {
        "difficulties": difficulties,
        "zones": {
            key: {**row, "is_portal": key in portals}
            for key, row in detail["zones"].items()
        },
        "main_weathers": weather["mainWeatherData"],
        "sub_weathers": weather["subWeatherData"],
        "variations": detail["variationData"],
        "portal_zone_ids": portals,
        "common_development": development["commonDevelopment"],
        "difficulty_relic_groups": groups,
        "node_type_definitions": detail["nodeTypeData"],
        # 显示表没有生成池；null 表示未查明，不能解释为空集合或无限制。
        "occurrence_rules": {"stages": None, "main_weathers": None, "variations": None},
    }


def _rogue_6_extensions(topic):
    return {"exploration": exploration_catalog(topic), "scraps": scrap_catalog(topic)}


register_extractor("rogue_6", _rogue_6_extensions)
