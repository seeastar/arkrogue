"""Link the shared difficulty definitions to each topic's grade and relic tables."""


def difficulty_catalog(detail, development):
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
    return difficulties
