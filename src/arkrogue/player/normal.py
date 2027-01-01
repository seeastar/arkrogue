"""Build a single default-mode battle from a resolved stage and operator roster."""

import hashlib
import json

from arkrogue.core.wire_ids import NORMAL_BATTLE_INPUT_SCHEMA


def normal_input(
    stage, operators, seed, *, material_version, manifest_sha256, catalog_sha256
):
    if stage.status != "indexed":
        raise ValueError(f"关卡无法启动：{stage.stage_id} ({stage.status})")
    predefined = stage.hard_predefined if stage.difficulty == 2 else stage.predefined
    if predefined:
        raise ValueError("普通关卡的预设编队尚未接入")
    if not operators or (stage.max_slot > 0 and len(operators) > stage.max_slot):
        raise ValueError("请检查关卡编队人数")
    if type(seed) is not int or not 0 <= seed <= 2147483647:
        raise ValueError("种子须为 0 到 2147483647 之间的整数")
    value = {
        "schema": NORMAL_BATTLE_INPUT_SCHEMA,
        "material_version": material_version,
        "source_manifest_sha256": manifest_sha256,
        "catalog_sha256": catalog_sha256,
        "stage": {
            "id": stage.stage_id,
            "name": stage.name,
            "code": stage.code,
            "level_id": stage.level_id,
            "difficulty": stage.difficulty,
            "diff_group": stage.diff_group,
        },
        "operators": operators,
        "seed": seed,
    }
    value["config_sha256"] = hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    return value
