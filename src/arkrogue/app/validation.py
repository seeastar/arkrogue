"""Validate battle requests, prepare inputs and resolve stage briefings."""

from pathlib import Path
import time

from arkrogue.core.errors import DomainError, RemoteError
from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA
from arkrogue.spec.compiler import apply_spec_overrides as apply_spec_overrides


def draft_spec(
    self,
    topic_id=None,
    *,
    stage,
    operators,
    defaults=None,
    squad=None,
    relics=None,
    seed=None,
    topic_options=None,
):
    from arkrogue.spec.compiler import draft_spec

    version = self._version()
    topic = self._topic(topic_id, version=version)
    catalog = self._catalogs.catalog(version, topic_id=topic.ID, read_only=True)
    return draft_spec(
        catalog,
        topic.ID,
        stage=stage,
        operators=operators,
        defaults=defaults,
        squad=squad,
        relics=relics,
        seed=seed,
        topic_options=topic_options,
    )


def validate(self, spec, *, overrides=None):
    from arkrogue.materials.catalog.index_db import IndexedCatalogView
    from arkrogue.core.contracts import validator
    from arkrogue.spec.compiler import SPEC_SCHEMA, inspect_spec
    from arkrogue.spec.diagnostics import issue, schema_issues, validation_result
    from arkrogue.spec.topics.registry import get_topic

    errors = schema_issues(validator(SPEC_SCHEMA), spec, "cli.spec_invalid")
    if not isinstance(spec, dict) or any(
        row["path"] in {"/", "/topic_id"} for row in errors
    ):
        return validation_result(errors)
    try:
        topic = get_topic(spec["topic_id"])
    except DomainError as error:
        return validation_result([*errors, issue("/topic_id", error.code, str(error))])
    version = self._version()
    catalog = self._catalogs.catalog(version, topic_id=topic.ID, read_only=True)
    box_layout = spec.get("box_layout")
    needs_details = getattr(topic, "requires_stage_details", None)
    use_preview = (
        isinstance(catalog.data, IndexedCatalogView)
        and getattr(topic, "supports_stage_preview", False)
        and not (isinstance(box_layout, dict) and box_layout.get("boxes"))
        and not (callable(needs_details) and needs_details(spec, catalog))
    )

    def details(stage):
        build_preview = (
            getattr(topic, "stage_summary", None)
            if getattr(topic, "supports_stage_preview", False)
            else None
        )
        if use_preview:
            return self._catalogs.stage_preview(
                version, catalog, stage, build_preview=build_preview
            )
        return self._catalogs.stage_details(
            version, catalog, stage, read_only=True, build_preview=build_preview
        )

    return inspect_spec(
        spec,
        catalog,
        overrides=overrides,
        stage_details=details,
    )


def validate_request(self, request):
    from arkrogue.core.battle_wire import encode_battle_input
    from arkrogue.spec.configuration_summary import summarize_frozen_input
    from arkrogue.spec.diagnostics import issue, validation_result
    from arkrogue.spec.resolution import ValidatedConfiguration
    from arkrogue.spec.topics.registry import get_topic

    if request["kind"] == "spec":
        return self.validate(request["value"], overrides=request.get("overrides"))
    snapshot = request["value"]
    from arkrogue.core.wire_ids import NORMAL_BATTLE_INPUT_SCHEMA

    normal = request["kind"] == "normal" or (
        request["kind"] == "frozen"
        and isinstance(snapshot, dict)
        and snapshot.get("schema") == NORMAL_BATTLE_INPUT_SCHEMA
    )
    try:
        if normal:
            if (
                not isinstance(snapshot, dict)
                or snapshot.get("schema") != NORMAL_BATTLE_INPUT_SCHEMA
            ):
                raise DomainError(
                    "普通关卡输入格式错误", code="cli.frozen_schema", path="/schema"
                )
        else:
            _check_frozen_schema(snapshot)
        ValidatedConfiguration.from_frozen(snapshot)
        encode_battle_input(snapshot)
    except DomainError as error:
        return validation_result([issue(error.path or "/", error.code, str(error))])
    version = self._version()
    try:
        if normal:
            catalog = self._catalogs.catalog_common(version)
        else:
            topic_id = snapshot["roguelike"]["topic_id"]
            topic = get_topic(topic_id)
            catalog = self._catalogs.catalog(version, topic_id=topic.ID, read_only=True)
    except (FileNotFoundError, DomainError) as error:
        return validation_result(
            [
                issue(
                    "/catalog_sha256" if normal else "/roguelike/topic_id",
                    "configuration.catalog_unavailable"
                    if normal
                    else "configuration.topic_unavailable",
                    str(error),
                )
            ]
        )
    mismatches = []
    for field, expected in (
        ("material_version", version.material_version),
        ("catalog_sha256", catalog.sha256),
        ("source_manifest_sha256", version.manifest_sha256),
    ):
        if snapshot[field] != expected:
            mismatches.append(
                issue(
                    "/" + field,
                    "cli.frozen_material_mismatch",
                    "冻结输入与当前启用的材料目录身份不一致",
                )
            )
    if mismatches:
        return validation_result(mismatches)
    if not normal:
        rogue = snapshot["roguelike"]
        for index, effect in enumerate(
            rogue.get("topic_entry", {}).get("extra_buffs", ())
        ):
            if "_active_tool_" not in effect["id"]:
                continue
            tools = (
                catalog.data.get("extensions", {})
                .get("exploration", {})
                .get("active_tools", {})
            )
            if effect["id"] not in tools:
                return validation_result(
                    [
                        issue(
                            f"/roguelike/topic_entry/extra_buffs/{index}/id",
                            "configuration.frozen_input_invalid",
                            "当前主题目录没有这件战术道具",
                        )
                    ]
                )
        validate_entry = getattr(topic, "validate_frozen_entry", None)
        if validate_entry:
            errors = validate_entry(snapshot["roguelike"], catalog)
            if errors:
                return validation_result(errors)
    return validation_result(
        summary={
            "stage": snapshot["stage"],
            "operator_count": len(snapshot["operators"]),
            "operators": [
                {"id": row["id"], "name": row["id"]} for row in snapshot["operators"]
            ],
            "effects": [
                {"category": "规则包", "name": row["id"] or f"第 {index} 项"}
                for index, row in enumerate(snapshot.get("rune_packages", []), 1)
            ],
        }
        if normal
        else summarize_frozen_input(snapshot),
        battle_input=snapshot,
    )


def _validated_request(self, request):
    result = self.validate_request(request)
    if not result["valid"]:
        first = result["errors"][0]
        raise DomainError(first["message"], code=first["code"], path=first["path"])
    return result


def _frozen(self, request):
    return self._validated_request(request)["battle_input"]


def brief(
    self,
    spec=None,
    *,
    frozen=None,
    stage_id=None,
    topic_id=None,
    include_roster_options=False,
):
    return self._brief_context(
        spec,
        frozen=frozen,
        stage_id=stage_id,
        topic_id=topic_id,
        include_roster_options=include_roster_options,
    )[0]


def _brief_context(
    self,
    spec=None,
    *,
    frozen=None,
    stage_id=None,
    topic_id=None,
    include_roster_options=False,
):
    from arkrogue.core.contracts import validate
    from arkrogue.materials.catalog.battle_details import read_stage_details
    from arkrogue.spec.battle_configuration import catalog_collection
    from arkrogue.spec.briefing import build_briefing
    from arkrogue.spec.brief_panels import build_panels

    version = self._version()
    if stage_id is None:
        snapshot = self._frozen(_battle_request(spec, frozen))
        stage = snapshot["stage"]
        stage_id = stage["id"]
        topic_id = snapshot["roguelike"]["topic_id"]
    else:
        if spec is not None or frozen is not None:
            raise ValueError("关卡编号与战斗输入不能同时指定")
        snapshot = None
    identity = stage_id.partition("@")[0]
    topics = [topic_id] if topic_id else [item["id"] for item in self.list_topics()]
    for topic in topics:
        catalog = self._catalogs.catalog(version, topic_id=topic, read_only=True)
        row = catalog_collection(catalog.data, "stages").get(identity)
        if row is not None:
            break
    else:
        raise ValueError(f"未找到关卡 {stage_id}")
    levels = [row["levelId"], *(row.get("levelReplaceIds") or [])]
    if snapshot is None:
        index = stage_id.partition("@")[2]
        if "@" in stage_id and (
            not index.isdecimal() or not 0 < int(index) < len(levels)
        ):
            raise ValueError("所选关卡没有此地图变体")
        stage = {
            "id": stage_id,
            "name": row["name"],
            "difficulty": row["difficulty"],
            "level_id": levels[int(index or 0)],
        }
    elif stage["level_id"] not in levels:
        raise ValueError("冻结输入的地图与当前关卡目录不一致")
    variant = levels.index(stage["level_id"])
    key = f"{identity}@{variant}" if variant else identity
    details = read_stage_details(catalog, key, briefing=True)
    options = [] if include_roster_options else None
    panels = build_panels(
        snapshot or {"stage": stage}, details, catalog, roster_options=options
    )
    result = build_briefing(snapshot or {"stage": stage}, details, panels, catalog)
    if options is not None:
        from arkrogue.materials.catalog.battle_details import attach_tokens

        attach_tokens(catalog, options)
        result["roster_options"] = options
    validate("cli/stage-briefing.schema.json", result)
    return (
        result,
        catalog,
        details.get("ranges", {}),
        (snapshot or {}).get("operators", []),
    )


def _range(
    self,
    analyze,
    spec,
    *,
    op,
    frozen=None,
    stage_id=None,
    topic_id=None,
    module=None,
    override_range_id=None,
    extra_relative_tiles=(),
    **options,
):
    from arkrogue.spec.range_analysis import resolve_operator_ranges

    brief, catalog, ranges, operators = self._brief_context(
        spec, frozen=frozen, stage_id=stage_id, topic_id=topic_id
    )
    profile = resolve_operator_ranges(
        catalog,
        op,
        ranges=ranges,
        operators=operators,
        module=module,
        override_range_id=override_range_id,
        extra_relative_tiles=extra_relative_tiles,
    )
    return analyze(brief, profile, **options)


def check_range(self, spec=None, **options):
    from arkrogue.spec.range_analysis import check_placement

    return self._range(check_placement, spec, **options)


def find_range(self, spec=None, **options):
    from arkrogue.spec.range_analysis import find_placements

    return self._range(find_placements, spec, **options)


def _battle_request(spec, frozen):
    if (spec is None) == (frozen is None):
        raise ValueError("须提供一份战斗规格或冻结输入")
    return (
        {"kind": "frozen", "value": frozen}
        if frozen is not None
        else {"kind": "spec", "value": spec}
    )


def _check_frozen_schema(value):
    if not isinstance(value, dict) or value.get("schema") != BATTLE_INPUT_SCHEMA:
        raise DomainError(
            "冻结入口需要 arkrogue-battle-input-v1",
            code="cli.frozen_schema",
            path="/schema",
        )


def prepare_battle_input(
    resources,
    version,
    snapshot,
    *,
    progress=lambda *a, **k: None,
    planning_cache=None,
    conversion_session=None,
):
    """Validate a frozen input and return its ready single-battle record."""
    from arkrogue.assets.planning.resolution import resolve
    from arkrogue.spec.resolution import ValidatedConfiguration

    frozen = ValidatedConfiguration.from_frozen(snapshot)
    plan_options = {} if planning_cache is None else {"planning_cache": planning_cache}
    loading_seconds = {}
    prepared_selection = {}
    started = time.perf_counter()
    result = resolve(
        frozen.battle_input.read(),
        lambda value: resources.plan_battle(
            version,
            value,
            progress=progress,
            preparation_timings=loading_seconds,
            conversion_session=conversion_session,
            prepared_selection=prepared_selection,
            **plan_options,
        ),
    )
    if result.battle is None:
        raise RemoteError(result.diagnostics[0].to_dict())
    loading_seconds["planning"] = (
        time.perf_counter() - started - loading_seconds.get("conversion", 0)
    )
    conversion_options = (
        {} if conversion_session is None else {"conversion_session": conversion_session}
    )
    if prepared_selection:
        conversion_options["prepared_selection"] = prepared_selection
    prepared = resources.prepare(
        version,
        result.battle,
        progress=progress,
        loading_seconds=loading_seconds,
        **conversion_options,
    )
    if not prepared["ready"]:
        raise DomainError(
            "本场资源未准备就绪", code="player.preparation_incomplete", phase="prepare"
        )
    return Path(prepared["battles"][0])
