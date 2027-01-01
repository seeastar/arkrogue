"""Inspect playable content separately from the list of registered battle modes."""

from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from enum import IntEnum
from pathlib import Path

from arkrogue.core.layout import ResourceLayout
from arkrogue.core.runtime_paths import CODEC_SOURCE, PYTHON_TOOLS
from arkrogue.core.state_access import state_lease
from arkrogue.materials.context import (
    installed_material_directory,
    load_context,
)
from .store import CatalogReader


# Torappu.StageType, verified against the supported PC metadata.
class StageType(IntEnum):
    MAIN = 0
    DAILY = 1
    TRAINING = 2
    ACTIVITY = 3
    GUIDE = 4
    SUB = 5
    CAMPAIGN = 6
    SPECIAL_STORY = 7
    HANDBOOK_BATTLE = 8
    CLIMB_TOWER = 9


@dataclass(frozen=True)
class Stage:
    stage_id: str
    code: str
    name: str
    stage_type: int
    difficulty: int
    diff_group: int
    level_id: str | None
    hard_stage_id: str | None
    max_slot: int
    predefined: bool
    hard_predefined: bool
    story_only: bool
    level_indexed: bool

    @property
    def status(self):
        if self.story_only:
            return "story"
        if self.stage_type not in StageType or self.stage_type in (
            StageType.SPECIAL_STORY,
            StageType.CLIMB_TOWER,
        ):
            return "special_mode"
        if not self.level_id:
            return "missing_level_id"
        if not self.level_indexed:
            return "missing_level_index"
        return "indexed"

    def describe(self):
        return {**asdict(self), "status": self.status}


class StageCatalog:
    def __init__(self, stages, identity):
        self.identity = identity
        self.stages = {}
        self.codes = {}
        for stage in stages:
            if not stage.stage_id or stage.stage_id in self.stages:
                raise ValueError(f"关卡标识为空或重复：{stage.stage_id}")
            self.stages[stage.stage_id] = stage
            if stage.code:
                self.codes.setdefault(stage.code.casefold(), []).append(stage)

    def summary(self):
        return {
            "identity": self.identity,
            "total": len(self.stages),
            "counts": dict(Counter(stage.status for stage in self.stages.values())),
        }

    def resolve(self, selector, *, hard=False):
        stage = self.stages.get(selector)
        if stage is None:
            matches = self.codes.get(selector.casefold(), [])
            if not matches:
                raise ValueError(f"未知关卡：{selector}")
            if len(matches) > 1:
                ids = ", ".join(row.stage_id for row in matches)
                raise ValueError(f"关卡编号有多个匹配，请使用关卡标识：{ids}")
            stage = matches[0]
        if hard:
            if not stage.hard_stage_id:
                raise ValueError(f"关卡没有声明突袭变体：{stage.stage_id}")
            target = self.stages.get(stage.hard_stage_id)
            if target is None or target == stage:
                raise ValueError(f"突袭变体无效：{stage.hard_stage_id}")
            stage = target
        return stage


def read_stages(reader, indexed_levels):
    """Read the signed StageTable through a caller-supplied material reader."""
    root = "Torappu.StageTable"
    table, source = reader.read_table(
        "gamedata/excel/stage_table",
        root,
        projection={
            root: {"stages"},
            "Torappu.StageData": {
                "stageType",
                "difficulty",
                "diffGroup",
                "stageId",
                "levelId",
                "code",
                "name",
                "hardStagedId",
                "maxSlot",
                "isPredefined",
                "isHardPredefined",
                "isStoryOnly",
            },
        },
    )
    if not source.get("signature_verified"):
        raise ValueError("关卡表签名未验证")
    rows = []
    for key, row in table["stages"].items():
        if key != row["stageId"]:
            raise ValueError(f"关卡字典与标识不符：{key}")
        level = row["levelId"]
        rows.append(
            Stage(
                key,
                row["code"] or "",
                row["name"] or "",
                row["stageType"],
                row["difficulty"],
                row["diffGroup"],
                level,
                row["hardStagedId"],
                row["maxSlot"],
                row["isPredefined"],
                row["isHardPredefined"],
                row["isStoryOnly"],
                bool(level and level.lower() in indexed_levels),
            )
        )
    return StageCatalog(
        rows,
        {
            "material_version": reader.manifest["hot_update_version"],
            "material_files_sha256": reader.manifest["files_digest_sha256"],
            "stage_table_sha256": source["sha256"],
            "resource_index_sha256": reader.sources["resource_index"]["sha256"],
        },
    )


@contextmanager
def _reader(state):
    state = Path(state).resolve(strict=True)
    with state_lease(state, shared=True):
        key = installed_material_directory(state=state)
        if not key:
            raise ValueError("缺少已启用的固定材料")
        layout = ResourceLayout(state)
        with closing(
            CatalogReader(
                layout.materials(key),
                layout.catalog(key) / "resources.sqlite",
                PYTHON_TOOLS,
                CODEC_SOURCE,
                state=state,
            )
        ) as reader:
            yield reader


def _levels(reader):
    return {
        name.removeprefix("gamedata/levels/")
        for (name,) in reader.index.execute(
            "SELECT logical_name FROM assets WHERE logical_name GLOB 'gamedata/levels/*' "
            "GROUP BY logical_name HAVING count(*) = 1"
        )
    }


def load_stage_catalog(state):
    with _reader(state) as reader:
        return read_stages(reader, _levels(reader))


def discover_topics(state, *, include_stages=False):
    root = "Torappu.RoguelikeTopicTable"
    with _reader(state) as reader:
        table, source = reader.read_table(
            "gamedata/excel/roguelike_topic_table",
            root,
            projection={
                root: {"topics", "details"},
                "Torappu.RoguelikeTopicBasicData": {"name"},
                "Torappu.RoguelikeTopicDetail": {"stages"},
                "Torappu.RoguelikeGameStageData": {
                    "id",
                    "code",
                    "name",
                    "levelId",
                    "levelReplaceIds",
                },
            },
        )
        levels = _levels(reader)
        topics = []
        for key, topic in table["topics"].items():
            if key not in table["details"]:
                raise ValueError(f"主题缺少关卡定义：{key}")
            stages = []
            for stage_id, row in table["details"][key]["stages"].items():
                if stage_id != row["id"] or not row["levelId"]:
                    raise ValueError(f"肉鸽关卡身份或地图缺失：{stage_id}")
                stages.append(
                    {
                        "id": stage_id,
                        "name": row["name"],
                        "code": row["code"],
                        "level_id": row["levelId"],
                        "level_indexed": row["levelId"].lower() in levels,
                        "variants": [
                            {
                                "level_id": level,
                                "level_indexed": bool(
                                    level and level.lower() in levels
                                ),
                            }
                            for level in row["levelReplaceIds"] or []
                        ],
                    }
                )
            report = {
                "id": key,
                "name": topic["name"],
                "total": len(stages),
                "base_levels_indexed": sum(item["level_indexed"] for item in stages),
            }
            if include_stages:
                report["stages"] = stages
            topics.append(report)
        return {
            "material_version": reader.manifest["hot_update_version"],
            "source_sha256": source["sha256"],
            "topics": topics,
        }


def preview_stage(state, identifier, *, hard=False):
    from arkrogue.materials.catalog.battle_details import BattleDetails
    from arkrogue.materials.catalog.data import Catalog

    with state_lease(state, shared=True):
        with _reader(state) as reader:
            version = load_context(state, reader.materials.name)
            catalog = read_stages(reader, _levels(reader))
        stage = catalog.resolve(identifier, hard=hard)
        if stage.status != "indexed":
            raise ValueError(f"关卡无法预览：{stage.stage_id} ({stage.status})")
        common = Catalog.load_common(state=state, version=version)
        selection = {
            stage.stage_id: {
                "levelId": stage.level_id,
                "name": stage.name,
                "difficulty": stage.difficulty,
            }
        }
        with closing(
            BattleDetails(common, state=state, version=version, stages=selection)
        ) as details:
            preview = details.stage(stage.stage_id, preview=True)
        return {
            "identity": catalog.identity,
            "stage": stage.describe(),
            "preview": preview,
        }
