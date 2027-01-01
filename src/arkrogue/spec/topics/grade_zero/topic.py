"""Opt-in grade-zero battle checks. Not registered by regular setup."""

from arkrogue.spec.battle_configuration import (
    ConfigurationError,
    catalog_collection,
    ENTRY_SCHEMA,
)
from arkrogue.spec.catalog_views import catalog_rows as common_rows
from arkrogue.spec.compiler import _operators, resolve_stage
from arkrogue.spec.diagnostics import issue
from arkrogue.spec.stage_selection import resolve_stage_selection
from .. import shared
from ..resources import battle_resources
from ..selection import _entry_targets, _selections
from ..stage_view import stage_summary as stage_summary
from .effects import OVERRIDES, development_effects


class GradeZeroTopic:
    supports_stage_preview = False
    stage_summary = staticmethod(stage_summary)

    def __init__(self, number, name):
        self.ID = f"rogue_{number}"
        self.NAME = name
        self.prefix = f"ro{number}_"
        self.DEFAULT_STAGE_ID = self.prefix + "n_1_1"
        self.resources = battle_resources(self.ID)
        self.source = f"rl{number:02d}"
        # 早期主题的部分 BAND 在原表直接以物品编号引用效果。
        self.direct_band = number in (1, 2, 3)
        self.stage_prefixes = tuple(self.prefix + kind for kind in ("n_", "e_", "b_"))

    def describe(self):
        return dict(
            id=self.ID,
            name=self.NAME,
            capabilities=[],
            catalog_extensions=["exploration"],
            ui={
                "experimental": True,
                "advanced_subtitle": "成长节点、地图版本、入场状态与随机种子",
                "grade_label": "难度",
                "grade_prefix": "难度",
                "entry_defaults": None,
                "preserve_empty_arrays": ["developments"],
                "operator_flags": [],
                "supports_level_variants": True,
                "auto_fill_zone_from_layer": False,
                "supports_box_layout": False,
                "error_path_hints": [],
            },
            topic_schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "variant": {"type": "integer", "minimum": 0},
                    "development_override": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            key: {
                                "type": "integer",
                                "minimum": 0,
                                "maximum": 2147483647,
                            }
                            for key in OVERRIDES
                        },
                    },
                    "developments": {
                        "type": "array",
                        "uniqueItems": True,
                        "items": {"type": "string", "minLength": 1},
                    },
                },
            },
            fields=[
                dict(
                    path="/topic/variant",
                    label="地图序号",
                    group=self.NAME,
                    source="stages",
                    description="0 使用基础地图，1 起按原表顺序选择替换地图。",
                ),
                dict(
                    path="/topic/development_override",
                    label="成长加成覆盖",
                    group=self.NAME,
                    source="manual_override",
                    description="按字段覆盖攻击、防御、生命百分比或部署位总加成。",
                ),
                dict(
                    path="/topic/developments",
                    label="成长节点",
                    group=self.NAME,
                    source="exploration",
                    description="普通模式难度 0，填写已解锁节点及其前置。",
                ),
            ],
        )

    def default_topic_options(self):
        return {"developments": []}

    def adapt_spec(self, spec, catalog, diagnostics, stage_details):
        for field in (
            "box_layout",
            "emergency_operators",
        ):
            if spec.get(field):
                diagnostics.add("/" + field, "当前主题尚未支持该字段")
        if diagnostics.errors:
            return {}, []
        selection = diagnostics.check(
            "/stage", lambda: resolve_stage(spec["stage"]["id"], catalog.data)
        )
        operators, roster, warnings = _operators(spec, catalog, diagnostics)
        squad, relics = _selections(
            spec, catalog, diagnostics, direct_band=self.direct_band
        )
        entry = shared.empty_entry_state()
        for field in ("special_enemies", "random_spawns"):
            if field in spec:
                entry[field] = spec[field]
        _entry_targets(spec, entry, {}, catalog, roster, relics, diagnostics)
        if diagnostics.errors:
            return {}, warnings
        sid = resolve_stage_selection(catalog.data, selection)["stage_id"]
        initial = next(
            (
                row
                for row in catalog.data["theme_inputs"]["init"]
                if (row["modeId"], row["modeGrade"]) == (2, 0)
            ),
            None,
        )
        if not initial:
            diagnostics.add("/topic", "缺少普通模式难度 0 的初始状态")
            return {}, warnings
        rogue = dict(
            hp=initial["initialHp"],
            max_hp=initial["initialMaxHp"] or initial["initialHp"],
            shield=initial["initialShield"],
            gold=initial["initialGold"],
            remain_population=initial["initialPopulation"],
            seed=spec.get("seed", 1),
            entry=entry,
            topic_options=spec.get("topic", {}),
            relics=relics,
            squad=squad,
        )
        config = dict(
            schema=ENTRY_SCHEMA,
            material_version=catalog.data["material_version"],
            topic_id=self.ID,
            stage_id=sid,
            operators=operators,
            roguelike=rogue,
        )
        for key, value in spec.get("entry", {}).items():
            if key in ("char_buffs", "random_targets"):
                continue
            if key in ("hp", "max_hp", "shield", "gold", "remain_population"):
                rogue[key] = value
            elif key == "initial_cost":
                rogue["entry"][key] = value
            else:
                diagnostics.add("/entry/" + key, "当前验证范围不含该入场字段")
        return config, warnings

    def expand(
        self, configuration, catalog, *, stage_details, allow_unknown_zone_visits=False
    ):
        shared.validate_header(
            configuration, catalog, optional=("stage_id", "topic_id")
        )
        data = catalog.data
        sid = configuration.get("stage_id")
        if data["topic_id"] != self.ID or not isinstance(sid, str):
            raise ConfigurationError(f"需要{self.NAME}的关卡编号和主题目录")
        row = catalog_collection(data, "stages").get(sid)
        if not row or not sid.startswith(self.stage_prefixes):
            raise ConfigurationError(
                "只支持普通模式的普通、紧急和首领关卡", path="stage_id"
            )
        operators, rogue, relics, squad = shared.shared_inputs(
            configuration, catalog, direct_band=self.direct_band
        )
        if squad and squad["relic_id"] != squad["id"]:
            raise ConfigurationError("分队编号与原版效果编号不一致", path="/squad")
        options = rogue.get("topic_options", {})
        if not isinstance(options, dict) or options.keys() - {
            "developments",
            "variant",
            "development_override",
        }:
            raise ConfigurationError("普通模式难度 0 的主题参数无效")
        levels = [row["levelId"], *(row.get("levelReplaceIds") or [])]
        variant = options.get("variant", 0)
        if (
            type(variant) is not int
            or not 0 <= variant < len(levels)
            or not levels[variant]
        ):
            raise ConfigurationError("关卡没有该地图序号", path="/topic/variant")

        def details(key):
            return stage_details(f"{key}@{variant}" if variant else key)

        selected = options.get("developments", [])
        exploration = data["extensions"].get("exploration")
        if not exploration:
            raise ConfigurationError("当前主题目录缺少成长节点数据", path="topic_id")
        effects = development_effects(
            exploration,
            selected,
            options.get("development_override"),
            source=self.source,
        )
        entry = shared.compile_entry_state(
            rogue.get("entry", shared.empty_entry_state()),
            operators,
            relics,
            catalog,
            sid,
            stage_details=details if stage_details is not None else None,
            operator_sources=configuration["operators"],
        )
        entry["emergency_operators"] = []
        stage = dict(
            id=sid,
            name=row["name"],
            code=row["code"],
            level_id=levels[variant],
            difficulty=row["difficulty"],
            node_type=4 if row["isBoss"] else 2 if row["isElite"] else 1,
            category="boss" if row["isBoss"] else "combat",
            is_hunting=False,
            node_context_source="original_table_description_reconstruction",
            node_context_note="按关卡首领、紧急标志与主题节点表重建。",
        )
        frozen = {k: v for k, v in rogue.items() if k != "topic_options"}
        frozen.update(
            mode=2,
            relics=relics,
            squad=squad,
            entry=entry,
            exploration={"grade": 0, "developments": selected},
            generated_effects=effects,
        )
        return (
            dict(stage=stage, operators=operators, roguelike=frozen),
            [],
            {"rules": effects["provenance"], "variant": variant},
        )

    def validate_compiled(self, spec, compiled, diagnostics):
        if compiled[0]["roguelike"]["topic_id"] != self.ID:
            diagnostics.add("/topic_id", "冻结输入与主题不匹配")

    def summarize(self, configuration, catalog, compiled, sources):
        return {**compiled[1], "exploration": compiled[0]["roguelike"]["exploration"]}

    def effect_warnings(self, spec, catalog, config, compiled):
        warnings = [
            issue(
                "/topic",
                "cli.grade_zero_experimental",
                "仅验证普通模式难度 0。生命、护盾和源石锭按入场值处理，不重放探索收益。",
            )
        ]

        provenance = compiled[0]["roguelike"]["generated_effects"]["provenance"]
        unknown = provenance[0]["parameters"].get("unresolved", [])
        if unknown:
            warnings.append(
                issue(
                    "/topic/developments",
                    "cli.development_unresolved",
                    "以下节点缺少可解析的效果，未计入战斗加成：" + "、".join(unknown),
                )
            )
        row = catalog_collection(catalog.data, "stages")[compiled[0]["stage"]["id"]]
        if row.get("levelReplaceIds") and "variant" not in spec.get("topic", {}):
            warnings.append(
                issue(
                    "/topic/variant",
                    "cli.base_level_selected",
                    "本关存在替换地图，默认使用基础地图。可按原表顺序填写 variant。",
                )
            )
        return warnings

    def effect_hints(self, spec, catalog, config, compiled, details):
        return []

    def stage_hints(self, catalog, selection, details):
        return {"has_hunting_variant": False}

    def catalog_rows(self, kind, catalog):
        if kind != "exploration":
            return common_rows(kind, catalog)
        return catalog.data["extensions"]["exploration"]
