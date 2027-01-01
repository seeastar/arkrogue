"""Read map declarations and base enemy values for the configuration screen."""

from __future__ import annotations

from arkrogue.core.runtime_paths import STATE, PYTHON_TOOLS, CODEC_SOURCE
from arkrogue.materials.context import client_source, material_directory
from arkrogue.core.layout import ResourceLayout

import copy
import re
from functools import lru_cache

from arkrogue.materials.catalog.store import (
    CatalogReader,
    TableReader,
    catalog_reference,
    operator_token_ids,
    token_entry,
)


from arkrogue.core.contracts import SPECIAL_ENEMIES


def level_hidden_groups(runes, difficulty):
    """Resolve only groups declared by original difficulty-masked level runes."""
    groups = {}
    for rune in runes or []:
        if rune.get("key") != "level_hidden_group_enable":
            continue
        key = next(
            (
                row.get("valueStr")
                for row in rune.get("blackboard") or []
                if row["key"] == "key"
            ),
            None,
        )
        if key:
            active = ((rune.get("difficultyMask") or 0) & difficulty) == difficulty
            groups[key] = groups.get(key, False) or active
    return groups


def _classify_tile(tile):
    if not isinstance(tile, dict):
        return "X"
    key = str(tile.get("tileKey") or "").lower()
    if "start" in key:
        return "S"
    if "end" in key:
        return "E"
    if "hole" in key:
        return "H"
    if "forbidden" in key or "empty" in key:
        return "X"
    if tile.get("heightType") == 1 or "wall" in key:
        return "W"
    return "R"


def stage_devices(geometry, difficulty):
    """Keep available cards separate from devices already placed on the map."""
    for field in ("predefines", "hardPredefines"):
        if field == "hardPredefines" and difficulty != 2:
            continue
        source = geometry.get(field) or {}
        for kind in ("tokenCards", "tokenInsts"):
            for row in source.get(kind) or ():
                key = row["inst"]["characterKey"]
                if row.get("hidden"):
                    continue
                yield dict(
                    id=key, placed=kind == "tokenInsts", count=row.get("initialCnt", 1)
                )
    for rune in geometry.get("runes") or ():
        if rune.get("key") != "insert_token_card":
            continue
        if (rune.get("difficultyMask") or 0) & difficulty != difficulty:
            continue
        values = {row["key"]: row for row in rune.get("blackboard") or ()}
        token = values.get("token_key", {}).get("valueStr")
        if token:
            yield dict(id=token, placed=False, count=values.get("cnt", {}).get("value"))


def extract_map_preview(geometry):
    """Extract a compact grid preview suitable for cached stage summaries."""
    map_data = (geometry or {}).get("mapData")
    if not isinstance(map_data, dict):
        return None
    tiles = map_data.get("tiles") or []
    matrix = map_data.get("map")
    if isinstance(matrix, list) and matrix and isinstance(matrix[0], list):
        rows = len(matrix)
        cols = len(matrix[0])
        grid = []
        for row in matrix:
            chars = []
            for idx in row:
                tile = (
                    tiles[idx]
                    if isinstance(idx, int) and 0 <= idx < len(tiles)
                    else None
                )
                chars.append(_classify_tile(tile))
            grid.append("".join(chars))
        return {"rows": rows, "cols": cols, "grid": grid}
    width = map_data.get("width")
    height = map_data.get("height")
    if (
        isinstance(width, int)
        and isinstance(height, int)
        and width > 0
        and height > 0
        and len(tiles) >= width * height
    ):
        grid = []
        for r in range(height):
            start = r * width
            grid.append(
                "".join(_classify_tile(t) for t in tiles[start : start + width])
            )
        return {"rows": height, "cols": width, "grid": grid}
    return None


def hidden_predefined_token_ids(geometry):
    """Collect unique characterKeys of hidden predefined tokens in original order."""
    seen = set()
    result = []
    for field in ("predefines", "hardPredefines"):
        for token in ((geometry or {}).get(field) or {}).get("tokenInsts") or ():
            if not token.get("hidden"):
                continue
            key = (token.get("inst") or {}).get("characterKey")
            if isinstance(key, str) and key and key not in seen:
                seen.add(key)
                result.append(key)
    return result


def special_enemy_events(waves, enemies, normal_route_count):
    """Preserve original action coordinates for saved special-enemy choices."""
    known = {row["id"] for row in enemies}
    events = []
    for wave_index, wave in enumerate(waves):
        for fragment_index, fragment in enumerate(wave.get("fragments") or []):
            for action_index, action in enumerate(fragment.get("actions") or []):
                key = action.get("key")
                if key not in SPECIAL_ENEMIES or key not in known:
                    continue
                route_index = action.get("routeIndex")
                if action.get("useExtraRoute") and route_index is not None:
                    route_index += normal_route_count
                events.append(
                    {
                        "id": f"{wave_index}:{fragment_index}:{action_index}",
                        "wave": wave_index,
                        "fragment": fragment_index,
                        "action": action_index,
                        "action_type": action.get("actionType", 0),
                        "enemy_id": key,
                        "special": True,
                        "special_selectable": bool(action.get("randomSpawnGroupKey")),
                        "random_group": action.get("randomSpawnGroupKey") or "",
                        "random_pack": action.get("randomSpawnGroupPackKey") or "",
                        "route_index": route_index,
                        "original_route_index": action.get("routeIndex"),
                        "extra_route": bool(action.get("useExtraRoute")),
                        "action_delay": action.get("preDelay") or 0,
                        "interval": action.get("interval", 0),
                        "count": action.get("count", 0),
                        "hidden_group": action.get("hiddenGroup")
                        or fragment.get("hiddenGroup")
                        or wave.get("hiddenGroup"),
                    }
                )
    return events


def merge_defined(previous, update):
    result = copy.deepcopy(previous)
    for key, value in (update or {}).items():
        if isinstance(value, dict) and "m_defined" in value:
            if value["m_defined"]:
                result[key] = value["m_value"]
        elif isinstance(value, dict):
            result[key] = merge_defined(result.get(key) or {}, value)
        elif value is not None:
            result[key] = value
    return result


class BattleDetails:
    def __init__(
        self,
        catalog,
        *,
        state=STATE,
        version=None,
        python_tools=PYTHON_TOOLS,
        codec_source=CODEC_SOURCE,
        check_same_thread=True,
        persist_schema=True,
        stages=None,
    ):
        self.state = state
        self.version = version
        self.python_tools = python_tools
        self.codec_source = codec_source
        self.catalog = catalog
        collection = getattr(catalog.data, "collection", None)
        if collection is None:
            self.operators = catalog.data["operators"]
        else:
            self.operators = collection("operators")
        if stages is not None:
            self.stages = stages
        elif collection is None:
            self.stages = catalog.data["stages"]
        else:
            self.stages = collection("stages") if "stages" in catalog.data else {}
        key = material_directory(state=self.state, version=self.version)
        directory = ResourceLayout(self.state).catalog(key)
        self.reader = CatalogReader(
            ResourceLayout(self.state).materials(key),
            directory / "resources.sqlite",
            self.python_tools,
            self.codec_source,
            state=self.state,
            check_same_thread=check_same_thread,
            persist_schema=persist_schema,
        )
        self.enemies = None
        self.enemy_rows = {}
        self.handbook = None
        self.tokens = None
        self.device_skills = None
        self.characters = None
        self._enemy_mode_counts = {}
        from arkrogue.materials.formats.index_reader import (
            ResourceIndex,
            Materials,
            ObjectReader,
        )

        try:
            source = client_source(key, state=self.state)
            materials = Materials(self.reader.materials, source)
            self.index = ResourceIndex(
                directory / "resources.sqlite", check_same_thread=check_same_thread
            )
            try:
                self.objects = ObjectReader(self.reader.unity, self.index, materials)
            except BaseException:
                self.index.connection.close()
                raise
        except BaseException:
            self.reader.close()
            raise

    def close(self):
        if self.enemies is not None:
            self.enemies.close()
        if self.device_skills is not None:
            self.device_skills.close()
        if self.tokens is not None:
            self.tokens.close()
        if self.characters is not None:
            self.characters.close()
        self.reader.close()
        self.index.connection.close()

    def _level(self, key):
        if key in self.stages:
            return self.stages[key]
        identity, sep, variant = key.partition("@")
        stage = self.stages[identity]
        if not sep:
            return stage
        replacements = stage.get("levelReplaceIds") or []
        if not variant.isdecimal() or not 1 <= int(variant) <= len(replacements):
            raise ValueError("所选关卡没有此地图变体")
        return {**stage, "levelId": replacements[int(variant) - 1]}

    def source_stamps(self, key):
        from pathlib import Path
        from arkrogue.core.layout import os_path
        from arkrogue.materials.verification import file_identity

        stage = self._level(key)
        asset = self.index.asset("gamedata/levels/" + stage["levelId"].lower())
        bundle = self.index.bundles[asset["bundle_id"]]["name"]
        source = self.objects.materials.bundle(bundle)
        paths = [self.reader.resource_index, self.objects.materials.manifest_path]
        if source["fixed"]:
            paths.append(Path(source["path"]))
        paths.extend(
            self.reader.materials / "client" / relative
            for relative in self.reader._verified
        )
        return {
            "local": [
                (str(path), file_identity(os_path(path).stat())) for path in paths
            ],
            "level_bundle": {
                "path": source["relative_path"],
                "sha256": source["sha256"],
                "fixed": source["fixed"],
            },
        }

    def _load_enemies(self):
        if self.enemies is None:
            enemies, _ = self.reader.keyed_table(
                "gamedata/levels/enemydata/enemy_database"
            )
            try:
                self.handbook, _ = self.reader.read_table(
                    "gamedata/excel/enemy_handbook_table",
                    "Torappu.EnemyHandBookDataGroup",
                )
                self.enemy_offsets, self.enemy_element = enemies.key_offsets(
                    "Torappu.EnemyDatabase", "enemies", "key"
                )
            except BaseException:
                enemies.close()
                raise
            self.enemies = enemies

    def _token_data(self, identity):
        if self.tokens is None:
            self.tokens, _ = self.reader.keyed_table("gamedata/excel/token_table")
        token_row = self.tokens.read_entry_by_key(
            "Torappu.CharacterData", None, "key", identity
        )
        data = token_row["value"] if token_row else (self.operators.get(identity) or {})
        if not data.get("name"):
            if self.characters is None:
                self.characters, _ = self.reader.keyed_table(
                    "gamedata/excel/character_table"
                )
            char_row = self.characters.read_entry_by_key(
                "Torappu.CharacterData", None, "key", identity
            )
            if char_row and isinstance(char_row.get("value"), dict):
                data = char_row["value"]
        return data

    def resolve_token_entry(self, token_id):
        data = self._token_data(token_id)
        if not data:
            return None
        return token_entry(token_id, data, self._entity_skills(data, None))

    def entity_names(self, identifiers):
        names = {}
        for key in identifiers:
            if key.startswith("enemy_"):
                self._load_enemies()
                book = (
                    self.handbook.get("enemyData") or self.handbook.get("enemies") or {}
                )
                name = self._enemy_display_name(key, book)
            elif key.startswith(("token_", "trap_")):
                name = self._token_data(key).get("name")
            else:
                name = (self.operators.get(key) or {}).get("name")
            if name:
                names[key] = name.strip()
        return names

    def _enemy_display_name(self, enemy_id, book):
        if isinstance(book, dict):
            guide = book.get(enemy_id)
            if isinstance(guide, dict) and guide.get("name"):
                return guide["name"]
        if enemy_id not in self.enemy_rows:
            offset = self.enemy_offsets.get(enemy_id)
            self.enemy_rows[enemy_id] = (
                self.enemies.value(offset, self.enemy_element, enemy_id)
                if offset is not None
                else None
            )
        enemy = self.enemy_rows.get(enemy_id)
        for version in sorted(
            enemy["value"] if enemy else (), key=lambda row: row["level"] or 0
        ):
            name = (version.get("enemyData") or {}).get("name")
            if isinstance(name, dict):
                name = name.get("m_value")
            if isinstance(name, str) and name:
                return name
        return None

    def _enemy_mode_count(self, prefab_key):
        if not prefab_key:
            return None
        if prefab_key not in self._enemy_mode_counts:
            mode_count = None
            asset = self.index.asset(
                f"battle/prefabs/enemies/{prefab_key}", allow_missing=True
            )
            if asset is not None:
                for _, type_name, data in self.objects.graph(asset):
                    if type_name == "MonoBehaviour" and isinstance(
                        data.get("_modes"), list
                    ):
                        mode_count = len(data["_modes"])
                        break
            self._enemy_mode_counts[prefab_key] = mode_count
        return self._enemy_mode_counts[prefab_key]

    def stage(self, key, *, preview=False, briefing=False):
        from arkrogue.materials.formats.signed_assets import verify_signature

        stage = self._level(key)
        logical = "gamedata/levels/" + stage["levelId"].lower()
        raw = self.objects.text(self.index.asset(logical))
        source = {"logical_name": logical}
        verify_signature(raw, self.reader.public_key)
        parser = TableReader(memoryview(raw)[128:], self.reader.schema)
        try:
            root = parser.indirect(0)
            fields = parser.fields("Torappu.LevelData")
            refs_index = next(
                i for i, row in enumerate(fields) if row["name"] == "enemyDbRefs"
            )
            position = parser.field(root, refs_index)
            references = []
            if position is not None:
                vector = parser.indirect(position)
                count = parser.unpack("I", vector)
                if count > 10000 or vector + 4 + count * 4 > len(parser.data):
                    raise ValueError("关卡敌人引用越界")
                for i in range(count):
                    table = parser.indirect(vector + 4 + i * 4)
                    row = parser.object(
                        table,
                        "Torappu.LevelData+EnemyDataDbReference",
                        "enemy",
                        {"id", "level", "useDb"},
                    )
                    override = parser.field(table, 3)
                    row["override"] = (
                        parser.object(
                            parser.indirect(override),
                            "Torappu.EnemyDatabase+EnemyData",
                            "enemy.override",
                        )
                        if override is not None
                        else {}
                    )
                    references.append(row)
            waves_index = next(
                i for i, row in enumerate(fields) if row["name"] == "waves"
            )
            waves = (
                parser.value(
                    parser.field(root, waves_index),
                    fields[waves_index]["type"],
                    "waves",
                )
                or []
            )
            geometry = parser.object(
                root,
                "Torappu.LevelData",
                "level",
                {
                    "mapData",
                    "options",
                    "tilesDisallowToLocate",
                    "routes",
                    "extraRoutes",
                    "branches",
                    "predefines",
                    "hardPredefines",
                    "runes",
                },
            )
        finally:
            parser.close()
        self._load_enemies()
        conditional = {}
        for wave in waves:
            for fragment in wave.get("fragments") or []:
                for action in fragment.get("actions") or []:
                    if action.get("key"):
                        conditional.setdefault(action["key"], set()).add(
                            action.get("hiddenGroup")
                            or action.get("randomSpawnGroupKey")
                            or action.get("randomSpawnGroupPackKey")
                            or fragment.get("hiddenGroup")
                            or wave.get("hiddenGroup")
                            or ""
                        )
        rows = []
        book = self.handbook.get("enemyData") or self.handbook.get("enemies") or {}
        for ref in references:
            value = {}
            if ref["useDb"]:
                if ref["id"] not in self.enemy_rows:
                    offset = self.enemy_offsets.get(ref["id"])
                    self.enemy_rows[ref["id"]] = (
                        self.enemies.value(offset, self.enemy_element, ref["id"])
                        if offset is not None
                        else None
                    )
                enemy = self.enemy_rows[ref["id"]]
                for version in sorted(
                    enemy["value"] if enemy else (), key=lambda row: row["level"] or 0
                ):
                    if (version["level"] or 0) <= (ref["level"] or 0):
                        value = merge_defined(value, version["enemyData"])
            value = merge_defined(value, ref["override"])
            summon_target_key = None
            summon_target_name = None
            for pair in value.get("talentBlackboard") or ():
                if isinstance(pair, dict) and pair.get("key") == "summon.enemy_key":
                    target_key = pair.get("valueStr")
                    if isinstance(target_key, str) and target_key:
                        summon_target_key = target_key
                        summon_target_name = self._enemy_display_name(target_key, book)
                    break
            guide = book.get(ref["id"], {}) if isinstance(book, dict) else {}
            groups = conditional.get(ref["id"], set())
            row = {
                "id": ref["id"],
                "name": value.get("name") or guide.get("name") or "未命名敌人",
                "level": ref["level"] or 0,
                "condition": "条件出场"
                if groups and "" not in groups
                else "正常波次"
                if groups
                else "条件出场（事件或动态引用）",
                "hidden_groups": sorted(g for g in groups if g),
            }
            if summon_target_name:
                row["summon_target_key"] = summon_target_key
                row["summon_target_name"] = summon_target_name
            if preview:
                rows.append(row)
                continue
            attrs = value.get("attributes") or {}
            if briefing:
                row.update(
                    motion_mode={0: "GROUND", 1: "FLY"}.get(value.get("motion")),
                    attack_type_name={0: "none", 1: "melee", 2: "ranged", 3: "all"}.get(
                        value.get("applyWay")
                    ),
                    range_radius=value.get("rangeRadius"),
                    attack_speed=attrs.get("attackSpeed"),
                    base_attack_time=attrs.get("baseAttackTime"),
                    tags=value.get("enemyTags"),
                    life_point_reduce=value.get("lifePointReduce"),
                    skills=value.get("skills"),
                    talent_blackboard=value.get("talentBlackboard"),
                    mode_count=self._enemy_mode_count(
                        value.get("prefabKey") or ref["id"]
                    ),
                )
            rows.append(
                {
                    "id": row["id"],
                    "icon_id": value.get("prefabKey") or ref["id"],
                    **row,
                    "hp": attrs.get("maxHp"),
                    "atk": attrs.get("atk"),
                    "def": attrs.get("def"),
                    "magic_resistance": attrs.get("magicResistance"),
                    "move_speed": attrs.get("moveSpeed"),
                    "mass": attrs.get("massLevel"),
                    "abilities": [
                        re.sub(r"<[^>]*>", "", row["text"])
                        for row in guide.get("abilityList") or []
                        if row.get("text")
                    ],
                    "description": guide.get("description")
                    or value.get("description")
                    or "",
                    "attack_type": value.get("applyWay"),
                    "class_type": value.get("levelType"),
                }
            )
        from arkrogue.materials.catalog.box_candidates import box_candidates

        hidden_groups = level_hidden_groups(geometry.get("runes"), stage["difficulty"])
        summary = {
            "events": special_enemy_events(
                waves, rows, len(geometry.get("routes") or [])
            ),
            "hidden_groups": hidden_groups,
            "box_candidates": box_candidates(
                geometry, waves, hidden_groups, hard=stage["difficulty"] == 2
            ),
            "map_preview": extract_map_preview(geometry),
            "hidden_token_ids": hidden_predefined_token_ids(geometry),
        }
        sources = list(stage_devices(geometry, stage["difficulty"]))
        tokens = {
            key: self._token_data(key)
            for key in dict.fromkeys(row["id"] for row in sources)
        }
        if sources:
            summary["stage_devices"] = [
                dict(row, name=tokens[row["id"]].get("name") or row["id"])
                for row in sources
            ]
        if preview:
            return {"enemies": rows, **summary}

        devices = []
        for field in ("predefines", "hardPredefines"):
            for token in (geometry.get(field) or {}).get("tokenInsts") or []:
                identity = token["inst"]["characterKey"]
                data = tokens.get(identity) or self._token_data(identity)
                devices.append(
                    {
                        **(self._device_data(data, token) if briefing else {}),
                        "id": identity,
                        "alias": token["alias"],
                        "name": data.get("name") or identity,
                        "position": token["position"],
                        "hidden": token["hidden"],
                        "field": field,
                    }
                )
        return {
            "id": key.partition("@")[0],
            "name": stage["name"],
            "description": stage.get("description"),
            "enemies": rows,
            "enemy_references": references,
            **(
                {"tile_definitions": self._tile_definitions(geometry)}
                if briefing
                else {}
            ),
            "devices": devices,
            "geometry": geometry,
            "waves": waves,
            **summary,
            "scope": "关卡基础信息，包含原版等级与关卡覆盖，不包含本场难度和藏品等加成",
            "source": source,
        }

    def _entity_skills(self, data, level):
        skills = []
        for item in data.get("skills") or ():
            key = item.get("skillId")
            if not key:
                continue
            if self.device_skills is None:
                self.device_skills, _ = self.reader.keyed_table(
                    "gamedata/excel/skill_table"
                )
            row = self.device_skills.read_entry_by_key(
                "Torappu.SkillDataBundle", None, "key", key
            )
            levels = ((row or {}).get("value") or {}).get("levels") or []
            lv = level or len(levels) or 1
            selected = levels[lv - 1] if 1 <= lv <= len(levels) else {}
            skills.append(
                {
                    "id": key,
                    "level": lv,
                    "name": selected.get("name"),
                    "description": selected.get("description"),
                    "blackboard": selected.get("blackboard") or [],
                    "sp_data": selected.get("spData"),
                }
            )
        return skills

    def _device_data(self, data, token):
        skills = self._entity_skills(data, token.get("mainSkillLvl") or 1)
        inst = token["inst"]
        phases = data.get("phases") or []
        phase = inst.get("phase") or 0
        frames = (
            phases[phase].get("attributesKeyFrames") if 0 <= phase < len(phases) else []
        )
        return {
            "mechanics": {
                "description": data.get("description"),
                "position": data.get("position"),
                "profession": data.get("profession"),
                "tag_list": data.get("tagList") or [],
                "skills": skills,
                "talents": [
                    candidate
                    for bundle in data.get("talents") or []
                    for candidate in bundle.get("candidates") or []
                ],
                "frames": frames,
                "level": inst.get("level"),
            }
        }

    def _tile_definitions(self, geometry):
        keys = {tile["tileKey"] for tile in geometry["mapData"]["tiles"]} - {
            "tile_road",
            "tile_floor",
            "tile_wall",
            "tile_forbidden",
        }
        if not keys:
            return {}
        root = "Torappu.StageTable"
        table, _ = self.reader.read_table(
            "gamedata/excel/stage_table", root, projection={root: {"tileInfo"}}
        )
        info = table.get("tileInfo") or {}
        return {
            key: {
                "name": item.get("name"),
                "description": item.get("description"),
                "is_passable": item.get("isPassable"),
                "height_type": item.get("heightType"),
            }
            for key in sorted(keys)
            if (item := info.get(key))
        }


def token_details(catalog, identifiers):
    if not identifiers:
        return {}
    reader = BattleDetails(catalog, state=catalog.state, version=catalog.version)
    try:
        entries = {}
        for identity in sorted(identifiers):
            if entry := reader.resolve_token_entry(identity):
                entries[identity] = entry
        return entries
    finally:
        reader.close()


def attach_tokens(catalog, rows):
    collection = getattr(catalog.data, "collection", None)
    operators = collection("operators") if collection else catalog.data["operators"]
    references = []
    for row in rows:
        raw = operators.get(row["id"]) or operators.get(row.get("base_id")) or {}
        refs = operator_token_ids(
            {**raw, "skills": [*(raw.get("skills") or []), *row["skills"]]}
        )
        references.append(refs)
    entries = token_details(catalog, {key for refs in references for key in refs})
    for row, refs in zip(rows, references, strict=True):
        row["tokens"] = []
        for key in refs:
            if key not in entries:
                row["tokens"].append({"id": key, "available": False})
                continue
            entry = entries[key]
            row["tokens"].append(
                {
                    **{
                        k: entry[k]
                        for k in (
                            "name",
                            "id",
                            "position",
                            "consumes_deploy_limit",
                            "deploy_target_hint",
                        )
                    },
                    "cost": entry["attributes"]["cost"],
                    "respawn_time": entry["attributes"]["respawn_time"],
                    "description": entry["description"]
                    or next(
                        (
                            skill["description"]
                            for skill in entry["skills"]
                            if skill["description"]
                        ),
                        None,
                    ),
                }
            )


def read_stage_details(catalog, stage_id, *, briefing=False):
    """Read from the catalog's fixed materials for a standalone query."""
    version = (
        catalog.version
        or catalog_reference(catalog.sha256, state=catalog.state).version
    )
    reader = BattleDetails(catalog, state=catalog.state, version=version)
    try:
        result = reader.stage(stage_id, briefing=briefing)
        if briefing:
            from arkrogue.materials.catalog.range_templates import read_ranges

            result["ranges"] = read_ranges(
                ResourceLayout(catalog.state), version, reader.reader
            )
        return result
    finally:
        reader.close()


@lru_cache(maxsize=32)
def cached_stage_details(catalog_sha256, stage_id):
    """Cache plain verified values; no SQLite handles cross thread boundaries."""
    return read_stage_details(catalog_reference(catalog_sha256), stage_id)
