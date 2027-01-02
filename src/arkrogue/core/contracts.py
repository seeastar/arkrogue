"""Validate versioned local contracts without network schema resolution."""

from functools import lru_cache
import json

from dataclasses import dataclass

from arkrogue.core.errors import DomainError

from arkrogue.core.runtime_paths import PROGRAM

SCHEMAS = PROGRAM / "schemas"


@lru_cache(maxsize=1)
def definitions():
    from referencing import Registry, Resource

    documents = {}
    for path in sorted(SCHEMAS.rglob("*.schema.json")):
        relative = path.relative_to(SCHEMAS).as_posix()
        value = json.loads(path.read_bytes())
        value["$id"] = f"file:///arkrogue/schemas/{relative}"
        documents[relative] = value
    registry = Registry().with_resources(
        (value["$id"], Resource.from_contents(value)) for value in documents.values()
    )
    return documents, registry


@lru_cache(maxsize=None)
def validator(name):
    from jsonschema import Draft202012Validator

    documents, registry = definitions()
    return Draft202012Validator(documents[name], registry=registry)


def validate(name, value, *, code="contract.invalid"):
    _validate(validator(name), value, code)


def _validate(contract, value, code):
    error = next(contract.iter_errors(value), None)
    if error is not None:
        path = "/" + "/".join(str(part) for part in error.absolute_path)
        raise DomainError(
            f"{path}：{error.message}", code=code, path=path, phase="contract"
        )


@lru_cache(maxsize=1)
def _plan_envelope_contract():
    base = validator("assets/plan.schema.json")
    properties = {**base.schema["properties"], "packages": {"type": "array"}}
    return base.evolve(schema={**base.schema, "properties": properties})


@lru_cache(maxsize=1)
def _resolved_battle_envelope_contract():
    base = validator("assets/resolved-battle.schema.json")
    properties = {**base.schema["properties"], "resource_plan": {"type": "object"}}
    return base.evolve(schema={**base.schema, "properties": properties})


def validate_plan_envelope(value, *, code="content.plan_invalid"):
    _validate(_plan_envelope_contract(), value, code)


def validate_resolved_battle_envelope(
    value, *, code="configuration.resolution_output_invalid"
):
    _validate(_resolved_battle_envelope_contract(), value, code)


@lru_cache(maxsize=1)
def _normal_contract():
    from arkrogue.core.wire_ids import NORMAL_BATTLE_INPUT_SCHEMA

    battle = validator("player/battle-input.schema.json")
    stage = {key: {"type": "string"} for key in ("id", "name", "code", "level_id")}
    stage["difficulty"] = {"type": "integer", "enum": [0, 1, 2, 4, 8, 15]}
    stage["diff_group"] = {"type": "integer", "enum": [0, 1, 2, 4, 7]}
    shared = (
        "material_version",
        "source_manifest_sha256",
        "catalog_sha256",
        "config_sha256",
        "operators",
        "rune_packages",
    )
    properties = {
        key: {"$ref": f"{battle.schema['$id']}#/properties/{key}"} for key in shared
    }
    properties.update(
        schema={"const": NORMAL_BATTLE_INPUT_SCHEMA},
        stage={
            "type": "object",
            "properties": stage,
            "required": list(stage),
            "additionalProperties": False,
        },
        seed={"type": "integer", "minimum": 0, "maximum": 2147483647},
    )
    return battle.evolve(
        schema={
            "type": "object",
            "properties": properties,
            "required": [key for key in properties if key != "rune_packages"],
            "additionalProperties": False,
        }
    )


def validate_battle_input(value):
    from arkrogue.core.wire_ids import NORMAL_BATTLE_INPUT_SCHEMA

    normal = (
        isinstance(value, dict) and value.get("schema") == NORMAL_BATTLE_INPUT_SCHEMA
    )
    contract = (
        _normal_contract() if normal else validator("player/battle-input.schema.json")
    )
    _validate(contract, value, "configuration.frozen_input_invalid")


BOX_TYPES = {
    "trap_321_shnbox": "普通恶笼草",
    "trap_322_shrbox": "珍稀恶笼草",
    "trap_323_shsbox": "伪装恶笼草",
    "trap_320_shtlbx": "丰饶树冢",
    "trap_223_dynbox": "宝葫芦",
    "trap_224_dyrbox": "铁葫芦",
    "trap_225_dysbox": "怪葫芦",
    "trap_108_smbox": "宝箱",
    "trap_109_smrbox": "尖刺宝箱",
    "trap_110_smbbox": "巨壳藤蔓",
    "trap_757_skzbox": "宝箱",
    "trap_758_skzmbx": "停滞巧械",
    "trap_759_skzwyx": "垂死羽兽",
    "trap_065_normbox": "宝箱",
    "trap_066_rarebox": "尖刺宝箱",
    "trap_068_badbox": "箱形恐鱼",
    "trap_051_vultres": "无主的财富",
}

SPECIAL_ENEMIES = frozenset(
    {
        "enemy_2001_duckmi",
        "enemy_2002_bearmi",
        "enemy_2034_sythef",
        "enemy_2085_skzjxd",
        "enemy_2125_dylnpp",
    }
)


@dataclass(frozen=True)
class TopicResources:
    base_roots: tuple[str, ...]
    duel_roots: tuple[str, ...]

    def battle_roots(self, node_type):
        return self.base_roots + (self.duel_roots if node_type == 262144 else ())
