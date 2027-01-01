import json
import unittest

from arkrogue.core.contracts import validate
from arkrogue.player.replay_guide import (
    build_replay_guide,
    render_replay_guide_markdown,
)
from tests.player.test_replay_bundle import sample_bundle


class ReplayGuideTests(unittest.TestCase):
    def test_portable_snapshot_preserves_compiled_setup_and_journal(self):
        bundle = sample_bundle()
        replay = bundle["replay"]
        replay["duel_confirmation"] = {"frame": 0}
        journal = replay["journal"]
        journal["metadata"].update(
            operationNames={"0": "SPAWN", "1": "SKILL", "9": "WITHDRAW"},
            directionNames={"1": "RIGHT"},
        )
        journal["logs"].append(dict(journal["logs"][0], op=9, timestamp=59.999))
        spec = bundle["spec"]
        spec.update(
            defaults=dict(level="max", trust=160),
            random_spawns={"selections": {"wave_1": "up"}},
        )
        operator = dict(
            id="char_123_fang",
            phase=1,
            level=55,
            potential_rank=5,
            skill_index=0,
            skill_id="skill",
            skill_level=10,
            module=dict(id="module", level=3),
        )
        entry = dict(
            initial_cost=0,
            emergency_operators=["char_123_fang"],
            box_layout={"boxes": [dict(row=4, col=7, type="box")]},
            special_enemies={"events": ["1:0:0"]},
            char_buffs=[dict(id="buff", operators=["char_123_fang"])],
            random_targets=[
                dict(
                    relic_id="relic", operators=["char_123_fang"], operator_indices=[0]
                )
            ],
        )
        frozen = dict(
            stage=dict(id=spec["stage"], difficulty=2),
            operators=[operator],
            roguelike=dict(
                hp=7,
                max_hp=8,
                shield=0,
                gold=8,
                remain_population=6,
                entry=entry,
                topic_entry=dict(
                    temporary_operators=[
                        dict(operator, id="temp", skill_index=-1, module=None)
                    ]
                ),
            ),
        )
        summary = dict(
            variant=1,
            effects=[
                dict(category="分队", name="高规格分队"),
                dict(
                    category="藏品",
                    name="金酒之杯",
                    estimated_effect="攻速 +35",
                    layer=3,
                ),
                dict(category="藏品", name="指定受益者", targets=["芬"]),
                dict(category="天气", name="黑流", description="测试"),
            ],
        )
        names = {
            "char_123_fang": "芬",
            "skill": "冲锋号令",
            "module": "模组甲",
            "temp": "临时成员",
            "relic": "金酒之杯",
            "box": "珍稀恶笼草",
            "1:0:0": "鸭爵",
            "buff": "增益甲",
        }
        guide = build_replay_guide(
            replay, spec=spec, frozen=frozen, summary=summary, entity_names=names
        )
        validate("cli/replay-guide.schema.json", guide)
        self.assertEqual(len(guide["setup"]["relics"]), 1)
        self.assertEqual(
            [step["same_timestamp_as_prev"] for step in guide["steps"]],
            [False, True, False],
        )
        portable = json.loads(json.dumps(dict(bundle, guide=guide)))
        markdown = render_replay_guide_markdown(portable)
        for label in (
            "第 0 帧",
            "N16 · 紧急作战 · 替换地图 1",
            "精一 55 级",
            "潜 6 · 信赖 160%",
            "1 技能「冲锋号令」（专三）",
            "模组甲 · 3 级",
            "应急干员",
            "临时干员",
            "高规格分队",
            "金酒之杯",
            "攻速 +35",
            "层数 3",
            "增益甲 → 芬",
            "金酒之杯 → 芬",
            "黑流",
            "(4, 7) 珍稀恶笼草",
            "鸭爵",
            "wave_1=up",
            "7 / 8",
            "初始费用**：0",
            "00:08.50",
            "~255",
            "部署 **芬**",
            "向右",
            "开启/切换技能",
            "撤退",
            "01:00.00",
            "原版代理",
            "暂停切卡",
            "跨热更新",
        ):
            with self.subTest(label=label):
                self.assertIn(label, markdown)
        self.assertEqual(markdown.count("⚠ 与上步同时间戳"), 1)

    def test_grade_preserved_when_frozen_exploration_uses_a_catalog_id(self):
        bundle = sample_bundle()
        frozen = {"roguelike": {"exploration": {"difficulty_id": "2:16"}}}
        for inputs in (dict(spec=bundle["spec"]), dict(summary={"resolved_grade": 16})):
            guide = build_replay_guide(bundle["replay"], frozen=frozen, **inputs)
            self.assertEqual(guide["setup"]["difficulty"], "N16")

    def test_compiled_skill_level_and_favor_trust_override_spec_defaults(self):
        bundle = sample_bundle()
        spec = bundle["spec"]
        spec["defaults"] = {"mastery": 3}
        frozen = {
            "stage": {"id": spec["stage"], "difficulty": 1},
            "operators": [
                {
                    "id": "char_123_fang",
                    "phase": 1,
                    "level": 55,
                    "potential_rank": 5,
                    "favor_battle_phase": 100,
                    "skill_index": 0,
                    "skill_id": "skill_fang",
                    "skill_level": 7,
                    "module": None,
                }
            ],
            "roguelike": {
                "topic_entry": {
                    "temporary_operators": [
                        {
                            "id": "char_temp",
                            "phase": 2,
                            "level": 90,
                            "potential_rank": 0,
                            "favor_battle_phase": 0,
                            "skill_index": 2,
                            "skill_id": "skill_temp",
                            "skill_level": 10,
                            "module": None,
                        }
                    ]
                }
            },
        }
        guide = build_replay_guide(
            bundle["replay"],
            spec=spec,
            frozen=frozen,
            summary={"favor_trust": {0: 0, 100: 200}},
            entity_names={
                "char_123_fang": "芬",
                "skill_fang": "冲锋号令",
                "char_temp": "临时干员甲",
                "skill_temp": "终结技",
            },
        )
        validate("cli/replay-guide.schema.json", guide)
        fang, temp = guide["setup"]["operators"]
        self.assertEqual(fang["skill"], "1 技能「冲锋号令」（7 级）")
        self.assertEqual(fang["potential_trust"], "潜 6 · 信赖 200%")
        self.assertEqual(temp["skill"], "3 技能「终结技」（专三）")
        self.assertEqual(temp["potential_trust"], "潜 1 · 信赖 0%")

    def test_compact_bundle_does_not_guess_unknown_enums(self):
        bundle = sample_bundle()
        bundle["spec"]["operators"][0]["elite"] = 1
        bundle["source"]["stage_name"] = "关卡|<测试>"
        markdown = render_replay_guide_markdown(bundle)
        self.assertIn("关卡｜&lt;测试&gt;", markdown)
        self.assertIn("精一", markdown)
        self.assertIn("操作 0 **char_123_fang**", markdown)
        self.assertIn("方向 1", markdown)
        self.assertIn("与上步同时间戳", markdown)
