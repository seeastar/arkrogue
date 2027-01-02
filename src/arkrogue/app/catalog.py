"""Query registered topics, stages and operator attributes."""

import copy

from arkrogue.core.errors import DomainError


def discover_topics(self, *, include_stages=False):
    from arkrogue.materials.catalog.discovery import discover_topics

    result = discover_topics(self.state, include_stages=include_stages)
    registered = {row["id"] for row in self.list_topics()}
    for topic in result["topics"]:
        topic["registered"] = topic["id"] in registered
    return result


def preview_stage(self, identifier, *, hard=False):
    from arkrogue.materials.catalog.discovery import preview_stage

    return preview_stage(self.state, identifier, hard=hard)


def stage_catalog(self):
    from arkrogue.materials.catalog.discovery import load_stage_catalog

    return load_stage_catalog(self.state)


def list_topics(self):
    from arkrogue.spec.topics.registry import list_topics

    return [{"id": topic.ID, "name": topic.NAME} for topic in list_topics()]


def _topic(self, topic_id, *, version=None):
    from arkrogue.materials.catalog.data import Catalog
    from arkrogue.spec.topics.registry import get_topic, list_topics

    if topic_id is not None:
        return get_topic(topic_id)
    if version is None:
        try:
            version = self._version()
        except FileNotFoundError:
            pass
    available = (
        Catalog.available_topics(state=self.state, version=version)
        if version is not None
        else ()
    )
    choices = [
        topic for topic in list_topics() if not available or topic.ID in available
    ]
    if len(choices) != 1:
        raise DomainError(
            "请指定主题", code="configuration.topic_required", path="/topic_id"
        )
    return choices[0]


def describe_topic(self, topic_id=None):
    return copy.deepcopy(self._topic(topic_id).describe())


def query_catalog(
    self,
    kind,
    identifier=None,
    *,
    topic_id=None,
    query=None,
    limit=None,
    full=False,
    profession=None,
    position=None,
    level=None,
    mastery=None,
    module=None,
    roster=None,
    include=None,
    compact=False,
):
    from arkrogue.materials.catalog.index_db import IndexedCatalogView
    from arkrogue.spec.catalog_views import operator_rows
    from arkrogue.spec.compiler import resolve_stage
    from arkrogue.spec.stage_selection import resolve_stage_selection

    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("目录条数上限必须为非负整数")
    if kind == "topic":
        return self.describe_topic(topic_id or identifier)
    if kind == "topics":
        return _filter_rows(self.list_topics(), query, limit)
    version = self._version()
    if kind in ("operator", "operators"):
        catalog = (
            self._catalogs.catalog_common(version)
            if not topic_id
            else self._catalogs.catalog(
                version,
                topic_id=self._topic(topic_id, version=version).ID,
                read_only=True,
            )
        )
        data = catalog.data
        if kind == "operator" or roster is not None:
            from arkrogue.spec.operator_query import operator_detail, operator_batch
            from arkrogue.materials.catalog.range_templates import catalog_ranges

            if roster is not None:
                if kind != "operators" or any((query, profession, position)):
                    raise ValueError("固定编队查询不能与目录筛选条件合用")
                return operator_batch(
                    catalog,
                    roster,
                    ranges=catalog_ranges(catalog),
                    include=include,
                    compact=compact,
                    limit=limit,
                    level=level,
                    mastery=mastery,
                    module=module,
                )
            from arkrogue.materials.catalog.battle_details import (
                attach_tokens,
                token_details,
            )

            if identifier and identifier.startswith("token_"):
                entry = token_details(catalog, [identifier]).get(identifier)
                if not entry:
                    raise ValueError(f"未找到召唤物 {identifier}")
                return entry
            detail = operator_detail(
                catalog,
                identifier,
                ranges=catalog_ranges(catalog),
                level=level,
                mastery=mastery,
                module=module,
            )
            attach_tokens(catalog, [detail])
            return detail
        rows = operator_rows(
            data, query=query, profession=profession, position=position
        )[:limit]
        return rows if isinstance(data, IndexedCatalogView) else copy.deepcopy(rows)
    topic = self._topic(topic_id, version=version)
    catalog = self._catalogs.catalog(version, topic_id=topic.ID, read_only=True)
    data = catalog.data
    if kind == "stage":
        if identifier is None:
            raise ValueError("请填写关卡编号或名称")
        identity, separator, variant = identifier.partition("@")
        selection = resolve_stage(identity, data)
        stage = resolve_stage_selection(data, selection)["stage_id"]
        entry = data["stage_selection"]["entries"][stage]
        if separator:
            levels = entry.get("level_variants", [])
            if not variant.isdecimal() or not 0 < int(variant) < len(levels):
                raise ValueError("该关卡没有所选地图变体")
            entry = {
                **entry,
                "variant_index": int(variant),
                "level_id": levels[int(variant)],
            }
            stage = f"{stage}@{int(variant)}"
        supports_preview = getattr(topic, "supports_stage_preview", False)
        preview_builder = topic.stage_summary if supports_preview else None

        def load_details(key):
            return self._catalogs.stage_details(
                version, catalog, key, read_only=True, build_preview=preview_builder
            )

        use_preview = (
            not full
            and isinstance(data, IndexedCatalogView)
            and supports_preview
            and not getattr(topic, "requires_full_stage_summary", False)
        )
        if use_preview:
            details = self._catalogs.stage_preview(
                version, catalog, stage, build_preview=preview_builder
            )
        else:
            details = load_details(stage)
        result = {
            "stage": entry,
            "hints": topic.stage_hints(data, selection, details),
        }
        base_stage_id = None
        if separator:
            base_stage_id = stage.partition("@")[0]
        elif entry.get("variant") not in (None, "original"):
            group = data["stage_selection"]["groups"].get(entry.get("group_id")) or {}
            options = group.get("options") or ()
            same_diff = next(
                (
                    opt["stage_id"]
                    for opt in options
                    if opt.get("variant") == "original"
                    and opt.get("difficulty") == entry.get("difficulty")
                ),
                None,
            )
            any_orig = next(
                (
                    opt["stage_id"]
                    for opt in options
                    if opt.get("variant") == "original"
                ),
                None,
            )
            candidate = same_diff or any_orig
            if candidate and candidate != stage:
                base_stage_id = candidate
        current_for_diff = None
        if base_stage_id:
            from arkrogue.spec.topics.stage_view import diff_stage_variants

            current_for_diff = (
                details
                if "devices" in details and "waves" in details
                else load_details(stage)
            )
            base_details = load_details(base_stage_id)
            variant_diff = diff_stage_variants(base_details, current_for_diff)
            if variant_diff:
                result["variant_diff"] = variant_diff
        if entry.get("difficulty") == "emergency":
            from arkrogue.spec.topics.stage_view import diff_emergency_stage

            raw_stage_id = stage.partition("@")[0]
            stage_row = (data.get("stages") or {}).get(raw_stage_id) or {}
            elite_desc = stage_row.get("eliteDesc")
            group = data["stage_selection"]["groups"].get(entry.get("group_id")) or {}
            options = group.get("options") or ()
            normal_opt = next(
                (
                    opt["stage_id"]
                    for opt in options
                    if (opt.get("difficulty") or "normal") == "normal"
                    and opt.get("variant") == entry.get("variant")
                ),
                None,
            ) or next(
                (
                    opt["stage_id"]
                    for opt in options
                    if (opt.get("difficulty") or "normal") == "normal"
                ),
                None,
            )
            normal_details = None
            if normal_opt and normal_opt != raw_stage_id:
                normal_target = f"{normal_opt}@{variant}" if separator else normal_opt
                if current_for_diff is None:
                    current_for_diff = (
                        details
                        if "waves" in details and "geometry" in details
                        else load_details(stage)
                    )
                normal_details = load_details(normal_target)
            emergency_diff = diff_emergency_stage(
                normal_details,
                current_for_diff if normal_details is not None else details,
                elite_desc=elite_desc,
            )
            if emergency_diff:
                result["emergency_diff"] = emergency_diff
        response = (
            {**result, "details": details}
            if full
            else {**result, **topic.stage_summary(details)}
        )
        if not full and not response.get("map_preview"):
            from arkrogue.materials.catalog.battle_details import extract_map_preview

            try:
                geometry = details.get("geometry")
                if geometry is None and use_preview:
                    geometry = (current_for_diff or load_details(stage)).get("geometry")
                preview = extract_map_preview(geometry)
                if preview is not None:
                    response["map_preview"] = preview
            except (OSError, RuntimeError, ValueError):
                # Cached stage summaries remain usable without local map resources.
                pass
        return (
            response
            if isinstance(data, IndexedCatalogView)
            else copy.deepcopy(response)
        )
    rows = topic.catalog_rows(kind, catalog)
    if isinstance(rows, dict):
        if query is not None or limit is not None:
            rows = {
                key: _filter_rows(value, query, limit)
                if isinstance(value, list)
                else value
                for key, value in rows.items()
            }
    else:
        rows = _filter_rows(rows, query, limit)
    return rows if isinstance(data, IndexedCatalogView) else copy.deepcopy(rows)


def preview_operator_attributes(
    self, preview_operator, operators, *, topic_id=None, defaults=None
):
    """Return display attributes for each operator independently of stage validation."""
    if not isinstance(operators, list):
        raise ValueError("operators 必须为列表")
    if defaults is not None and not isinstance(defaults, dict):
        raise ValueError("defaults 必须为对象")
    if not operators:
        return {"operators": []}
    version = self._version()
    topic = self._topic(topic_id, version=version)
    catalog = self._catalogs.catalog(version, topic_id=topic.ID, read_only=True)
    return {
        "operators": [
            preview_operator(row, defaults or {}, catalog) for row in operators
        ]
    }


def entity_names(self, identifiers, *, topic_id=None):
    from contextlib import closing
    from arkrogue.materials.catalog.battle_details import BattleDetails

    version = self._version()
    catalog = (
        self._catalogs.catalog(version, topic_id=topic_id, read_only=True)
        if topic_id
        else self._catalogs.catalog_common(version)
    )
    with closing(BattleDetails(catalog, state=self.state, version=version)) as reader:
        return reader.entity_names(identifiers)


def _filter_rows(rows, query, limit):
    terms = query.casefold().split() if query else ()
    if terms:

        def matches(row):
            label = " ".join(
                str(value) for value in row.values() if isinstance(value, (str, int))
            ).casefold()
            return all(term in label for term in terms)

        rows = [row for row in rows if matches(row)]
    return rows[:limit]


def _preview_single_operator(row, defaults, catalog):
    from arkrogue.spec.battle_configuration import (
        ConfigurationError,
        catalog_collection,
    )
    from arkrogue.spec.compiler import _unlocked, resolve_name, resolve_potential
    from arkrogue.spec.descriptions import operator_details
    from arkrogue.spec.operator_profiles import default_operator, entry_for

    if isinstance(row, str):
        row = {"id": row}
    if not isinstance(row, dict):
        return {"id": None, "attributes": {"issue": "干员配置必须为对象"}}
    raw_id = row.get("id")
    if not isinstance(raw_id, str) or not raw_id.strip():
        return {"id": raw_id, "attributes": {"issue": "请先选择干员"}}
    try:
        key = resolve_name(
            raw_id, catalog_collection(catalog.data, "operators"), "/operators/id"
        )
        template = row.get("template") if "template" in row else row.get("template_id")
        if template == "":
            template = None
        entry = entry_for(catalog, key, template)
        base = default_operator(catalog, key, template)

        raw_phase = (
            row["elite"]
            if row.get("elite") is not None
            else defaults.get("elite", "max")
        )
        if raw_phase == "max":
            phase = base["phase"]
        elif type(raw_phase) is int:
            phase = raw_phase
        else:
            raise ValueError("精英化参数无效")
        if str(phase) not in entry["max_levels"]:
            raise ValueError("该干员没有所选精英化阶段")

        raw_level = (
            row["level"]
            if row.get("level") is not None
            else defaults.get("level", "max")
        )
        if raw_level == "max":
            level = entry["max_levels"][str(phase)]
        elif type(raw_level) is int:
            level = raw_level
        else:
            raise ValueError("等级参数无效")

        potential = resolve_potential(row, defaults, base, catalog)
        if type(potential) is not int:
            raise ValueError("潜能参数无效")

        trust = (
            row["trust"]
            if row.get("trust") is not None
            else defaults.get("trust", base["trust"])
        )
        if type(trust) is not int:
            raise ValueError("信赖度参数无效")

        raw_module = row["module"] if "module" in row else defaults.get("module")
        if raw_module in (None, 0):
            module = None
        elif raw_module == "max":
            modules_map = catalog_collection(catalog.data, "modules")
            module = None
            for module_id in entry["module_ids"]:
                choice = modules_map[module_id]
                if (
                    choice["selectable"]
                    and not choice["raw"]["isSpecialEquip"]
                    and _unlocked(
                        {
                            "phase": choice["unlock_phase"],
                            "level": choice["unlock_level"],
                        },
                        {"phase": phase, "level": level},
                    )
                ):
                    module = {"id": module_id, "level": choice["max_level"]}
                    break
        elif (
            isinstance(raw_module, dict)
            and "id" in raw_module
            and "level" in raw_module
        ):
            module = {"id": raw_module["id"], "level": raw_module["level"]}
        else:
            raise ValueError("模组参数无效")

        operator = {
            "id": key,
            "template_id": template,
            "phase": phase,
            "level": level,
            "potential": potential,
            "trust": trust,
            "skill_index": 1 if entry.get("skills") else None,
            "skill_level": 1,
            "mastery": 0,
            "module": module,
        }
        return {
            "id": raw_id,
            "attributes": operator_details(operator, catalog)["attributes"],
        }
    except (ConfigurationError, ValueError) as error:
        return {"id": raw_id, "attributes": {"issue": str(error)}}
