"""Orchestrate local materials, scoped resource preparation and the Player."""

from contextlib import contextmanager
import copy
import hashlib
import json
import threading
import time
from pathlib import Path

from arkrogue.core.errors import DomainError, RemoteError
from arkrogue.core.runtime_paths import resolve_runtime_paths
from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA


submit = None


def discover_resident_pid(state):
    from arkrogue.player.resident import discover_resident_pid as discover

    return discover(state)


class ArkRogue:
    """Public application interface for local catalogs, battle inputs and Player sessions."""

    def __init__(self, state=None, progress=None):
        self.paths = resolve_runtime_paths(state=state)
        self.state = self.paths.state
        self.progress = progress or (lambda *args, **kwargs: None)
        self._catalogs = self._resources()
        self._version_cache = None
        self._version_lock = threading.RLock()

    def close(self):
        self._catalogs.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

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

    def _resources(self, unity=None, *, slot_index=0):
        from arkrogue.assets.manager import AssetManager
        from arkrogue.spec.topics.registry import get_topic

        paths = resolve_runtime_paths(
            state=self.state,
            dependencies=self.paths.dependencies,
            unity_runtime=unity,
        )
        return AssetManager(
            state=self.state,
            runtime_paths=paths,
            slot_index=slot_index,
            topic_resources=lambda topic_id: get_topic(topic_id).resources,
            python_tools=paths.dependencies / "python-tools",
            codec_source=paths.dependencies / "ark-unpacker-lz4ak/src",
        )

    def _version(self):
        from arkrogue.materials.context import (
            installed_material_directory,
            load_context,
        )
        from arkrogue.materials.verification import file_identity

        directory = installed_material_directory(state=self.state, validate=False)
        if directory is None:
            raise FileNotFoundError(
                "当前数据目录没有已启用的材料，请执行 arkrogue setup"
            )
        layout = self._catalogs.layout
        stamp = (
            directory,
            *(
                file_identity(path.stat())
                for path in (
                    layout.common_catalog(directory),
                    layout.materials(directory) / "manifest.json",
                )
            ),
        )
        with self._version_lock:
            if self._version_cache is None or self._version_cache[0] != stamp:
                self._version_cache = stamp, load_context(self.state, directory)
            return self._version_cache[1]

    def _resolve_runtime(
        self,
        *,
        headless=False,
        speed_scale=None,
        default_det_speed=1.0,
        clock_mode=None,
        client_clock=None,
        runtime_config=None,
        runtime_options=None,
        enable_diagnostics=False,
    ):
        from arkrogue.player.runtime_config import resolve_runtime_options

        if runtime_options is not None:
            resolved_speed = 1.0 if speed_scale is None else float(speed_scale)
            if not 1.0 <= resolved_speed <= 100.0:
                raise ValueError("倍率须在 1 到 100 之间")
            if runtime_options.client_clock and resolved_speed != 1.0:
                raise ValueError(
                    "client 时钟模式不支持 --speed-scale > 1（无头模式已默认解锁帧率全速运行）；"
                    "如需使用确定性倍速，请显式指定 --deterministic 或在 runtime-config 中设置 "
                    '"clock_mode": "deterministic"'
                )
            return runtime_options, resolved_speed
        return resolve_runtime_options(
            state=self.state,
            config_path=runtime_config,
            headless=headless,
            speed_scale=speed_scale,
            default_det_speed=default_det_speed,
            clock_mode=clock_mode,
            client_clock=client_clock,
            enable_diagnostics=enable_diagnostics,
        )

    @contextmanager
    def _host(
        self,
        resources,
        version,
        *,
        topic_id,
        control=False,
        diagnostics=False,
        headless=False,
        speed_scale=None,
        client_clock=None,
        runtime_options=None,
        review=False,
        runtime_directory=None,
        records_directory=None,
    ):
        from arkrogue.player.host import PlayerHost

        host = PlayerHost(
            state=self.state,
            resources=resources,
            resource_context=lambda: resources.context(version, topic_id=topic_id),
            version=version,
            review_result=review,
            headless=headless,
            speed_scale=speed_scale,
            client_clock=client_clock,
            runtime_options=runtime_options,
            enable_battle_commands=control,
            enable_diagnostics=diagnostics,
            authenticate_host=False,
            runtime_directory=runtime_directory,
            records_directory=records_directory,
        )
        try:
            request = resources.scope_request(version, "public", topic_id=topic_id)
            record = resources.prepare(
                version, request, progress=self.progress, topic_id=topic_id
            )
            host.initialize(record, self.progress)
            yield host
        finally:
            host.close()

    def status(self):
        from arkrogue.assets.deploy.unity_runtime import resolve_unity_runtime
        from arkrogue.materials.catalog.data import Catalog
        from arkrogue.player.resident import list_resident_sessions

        version = None
        material_issue = None
        try:
            version = self._version()
        except (OSError, ValueError) as error:
            material_issue = str(error)
        try:
            unity = resolve_unity_runtime(self.state, allow_download=False)
        except FileNotFoundError:
            unity = None
        return {
            "state": str(self.state),
            "material_version": version.material_version if version else None,
            "material_directory": version.directory if version else None,
            "material_issue": material_issue,
            "unity_ready": unity is not None,
            "unity_runtime": str(unity) if unity else None,
            "registered_topics": self.list_topics(),
            "built_topics": list(
                Catalog.available_topics(state=self.state, version=version)
            )
            if version
            else [],
            "sessions": list_resident_sessions(self.state, prune=False),
        }

    def setup(self, client=None, unity_runtime=None, allow_download=True):
        from arkrogue.assets.deploy.unity_runtime import resolve_unity_runtime
        from arkrogue.core.state_access import state_lease
        from arkrogue.materials.catalog.data import Catalog
        from arkrogue.materials.discovery import discover_client
        from arkrogue.materials.installation import MaterialInstallation
        from arkrogue.materials.versions import GameVersions
        from arkrogue.spec.topics.registry import get_topic, list_topics

        with state_lease(self.state):
            client = discover_client(self.state, explicit_client=client)
            if client is None:
                raise FileNotFoundError(
                    "未找到本机官方客户端，请使用 arkrogue setup --client <目录>"
                )
            unity = resolve_unity_runtime(
                self.state,
                explicit_source=unity_runtime,
                allow_download=allow_download,
                progress=self.progress,
            )
            resources = self._resources(unity)
            try:
                versions = GameVersions(
                    self.progress,
                    state=self.state,
                    topic_ids=tuple(topic.ID for topic in list_topics()),
                    installation=MaterialInstallation(
                        self.state,
                        reclaim=resources.reclaim_for_space,
                        dependencies=self.paths.dependencies,
                    ),
                )
                old_directory = versions.active_directory()
                assessment = versions.inspect(client)
                if not assessment["compatible"]:
                    raise ValueError(
                        "客户端版本不兼容：" + "；".join(assessment["issues"])
                    )
                version = versions.prepare(assessment["id"])
                topics = Catalog.available_topics(state=self.state, version=version)
                for topic_id in topics:
                    topic = get_topic(topic_id)
                    if getattr(topic, "supports_stage_preview", False):
                        self.progress("正在建立关卡摘要与规划表索引")
                        resources.warm_catalog_index(
                            version,
                            topic_id,
                            self.progress,
                            build_preview=getattr(topic, "stage_summary", None),
                        )
                with self._host(
                    resources,
                    version,
                    topic_id=topics[0],
                ):
                    if resources.needs_scene_pairs(version):
                        raise RuntimeError("公共环境未发布当前版本的场景映射")
                versions.commit_activation(version.directory, old_directory)
                return {
                    "material_version": version.directory,
                    "unity_runtime": str(unity),
                }
            finally:
                resources.close()

    def ensure_catalogs_up_to_date(self, *, missing_topic=None):
        from arkrogue.materials.catalog.index_db import ensure_catalog_index
        from arkrogue.materials.context import installed_material_directory
        from arkrogue.materials.installation import MaterialInstallation
        from arkrogue.spec.topics.registry import list_topics

        directory = installed_material_directory(state=self.state, validate=False)
        if directory is None:
            return False
        installation = MaterialInstallation(
            self.state, dependencies=self.paths.dependencies
        )
        if (
            missing_topic
            and installation.layout.topic_catalog(directory, missing_topic).is_file()
        ):
            return False
        topic_ids = tuple(topic.ID for topic in list_topics())
        before = {
            t: (
                p.stat().st_mtime_ns
                if (p := installation.layout.topic_catalog(directory, t)).is_file()
                else None
            )
            for t in topic_ids
        }
        installation.ensure_catalogs(
            directory,
            progress=self.progress,
            checkpoint=lambda: None,
            topic_ids=topic_ids,
        )
        after = {
            t: (
                p.stat().st_mtime_ns
                if (p := installation.layout.topic_catalog(directory, t)).is_file()
                else None
            )
            for t in topic_ids
        }
        if after != before:
            ensure_catalog_index(installation.layout, directory)
            self._version_cache = None
            return True
        return False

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
            if (
                not full
                and isinstance(data, IndexedCatalogView)
                and getattr(topic, "supports_stage_preview", False)
                and not getattr(topic, "requires_full_stage_summary", False)
            ):
                details = self._catalogs.stage_preview(
                    version,
                    catalog,
                    stage,
                    build_preview=getattr(topic, "stage_summary", None),
                )
            else:
                details = self._catalogs.stage_details(
                    version,
                    catalog,
                    stage,
                    read_only=True,
                    build_preview=getattr(topic, "stage_summary", None)
                    if getattr(topic, "supports_stage_preview", False)
                    else None,
                )
            result = {
                "stage": entry,
                "hints": topic.stage_hints(data, selection, details),
            }
            base_stage_id = None
            if separator:
                base_stage_id = stage.partition("@")[0]
            elif entry.get("variant") not in (None, "original"):
                group = (
                    data["stage_selection"]["groups"].get(entry.get("group_id")) or {}
                )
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
            preview_builder = (
                getattr(topic, "stage_summary", None)
                if getattr(topic, "supports_stage_preview", False)
                else None
            )
            current_for_diff = None
            if base_stage_id:
                from arkrogue.spec.topics.stage_view import diff_stage_variants

                current_for_diff = (
                    details
                    if "devices" in details and "waves" in details
                    else self._catalogs.stage_details(
                        version,
                        catalog,
                        stage,
                        read_only=True,
                        build_preview=preview_builder,
                    )
                )
                base_details = self._catalogs.stage_details(
                    version,
                    catalog,
                    base_stage_id,
                    read_only=True,
                    build_preview=preview_builder,
                )
                variant_diff = diff_stage_variants(base_details, current_for_diff)
                if variant_diff:
                    result["variant_diff"] = variant_diff
            if entry.get("difficulty") == "emergency":
                from arkrogue.spec.topics.stage_view import diff_emergency_stage

                raw_stage_id = stage.partition("@")[0]
                stage_row = (data.get("stages") or {}).get(raw_stage_id) or {}
                elite_desc = stage_row.get("eliteDesc")
                group = (
                    data["stage_selection"]["groups"].get(entry.get("group_id")) or {}
                )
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
                    normal_target = (
                        f"{normal_opt}@{variant}" if separator else normal_opt
                    )
                    if current_for_diff is None:
                        current_for_diff = (
                            details
                            if "waves" in details and "geometry" in details
                            else self._catalogs.stage_details(
                                version,
                                catalog,
                                stage,
                                read_only=True,
                                build_preview=preview_builder,
                            )
                        )
                    normal_details = self._catalogs.stage_details(
                        version,
                        catalog,
                        normal_target,
                        read_only=True,
                        build_preview=preview_builder,
                    )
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

    def preview_operator_attributes(self, operators, *, topic_id=None, defaults=None):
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
                _preview_single_operator(row, defaults or {}, catalog)
                for row in operators
            ]
        }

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
            return validation_result(
                [*errors, issue("/topic_id", error.code, str(error))]
            )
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
                catalog = self._catalogs.catalog(
                    version, topic_id=topic.ID, read_only=True
                )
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
                    {"id": row["id"], "name": row["id"]}
                    for row in snapshot["operators"]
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

    def _start(
        self,
        host,
        resources,
        version,
        request,
        topic_id,
        *,
        axis=None,
        captures=None,
        **caches,
    ):
        from arkrogue.assets.planning.mode_spec import battle_resource_mode
        from arkrogue.core.battle_wire import encode_battle_input

        idle = host.require_idle()
        frozen = self._frozen(request)
        if battle_resource_mode(frozen) != topic_id:
            raise DomainError(
                f"常驻 Player 使用主题 {topic_id}，请启动对应主题的会话",
                code="player.topic_mismatch",
                path="/roguelike/topic_id",
            )
        input_key = hashlib.sha256(encode_battle_input(frozen)).hexdigest()
        ready = host.find_ready(input_key)
        if ready is not None:
            record = Path(ready["prepared"])
        else:
            record = prepare_battle_input(
                resources, version, frozen, progress=self.progress, **caches
            )
            host.forget_preparations([record])
            host.connect(record, self.progress, input_key=input_key)
        if request.get("replay") is not None:
            return host.start(record, replay=request["replay"])
        if request.get("lua_script") is not None:
            return host.start(record, lua_script=request["lua_script"])
        if request.get("scout_interval") is not None:
            return host.start(record, scout_interval=request["scout_interval"])
        if axis is None:
            accepted = host.start(record)
            if captures is not None and "roguelike" in frozen:
                original = (
                    request["value"]
                    if request["kind"] == "spec"
                    else request.get("source_spec")
                )
                captures[accepted["session"]] = (frozen, original)
            return accepted
        from arkrogue.core.wire_ids import INPUT_FILE_LIMIT
        from arkrogue.player.axis import load_axis_json

        data, _ = load_axis_json(record, INPUT_FILE_LIMIT)
        digest = data["snapshot_sha256"]
        axis["identity"]["prepared_input_sha256"] = digest
        try:
            accepted = host.start(record, axis=axis["request"])
        except (OSError, RuntimeError, ValueError):
            # A rejected reply can still identify a new session that failed after
            # binding. Preserve only a matching Player status, not a guess.
            status = host.snapshot()
            session = status.get("session")
            if (
                type(session) is int
                and session > idle["session"]
                and status.get("pid") == axis["identity"]["pid"]
                and status.get("snapshot_sha256") == digest
            ):
                axis["identity"]["session"] = session
            raise
        axis["identity"]["session"] = accepted["session"]
        return accepted

    def entity_names(self, identifiers, *, topic_id=None):
        from contextlib import closing
        from arkrogue.materials.catalog.battle_details import BattleDetails

        version = self._version()
        catalog = (
            self._catalogs.catalog(version, topic_id=topic_id, read_only=True)
            if topic_id
            else self._catalogs.catalog_common(version)
        )
        with closing(
            BattleDetails(catalog, state=self.state, version=version)
        ) as reader:
            return reader.entity_names(identifiers)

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

    def scout(
        self,
        spec=None,
        *,
        frozen=None,
        pid=None,
        speed_scale=None,
        clock_mode=None,
        client_clock=None,
        runtime_config=None,
        runtime_options=None,
        sample_interval=15,
        task_binding=None,
    ):
        from arkrogue.player.scout import read_report, wait_for_record

        if type(sample_interval) is not int or not 1 <= sample_interval < 2**31:
            raise ValueError("采样间隔必须是正整数且小于 2^31")
        snapshot = self._frozen(_battle_request(spec, frozen))
        request = dict(kind="frozen", value=snapshot, scout_interval=sample_interval)
        if pid is None:
            opts, resolved_speed = self._resolve_runtime(
                headless=True,
                speed_scale=speed_scale,
                default_det_speed=16.0,
                clock_mode=clock_mode,
                client_clock=client_clock,
                runtime_config=runtime_config,
                runtime_options=runtime_options,
            )
            events = []
            self._run(
                request,
                resident=False,
                headless=True,
                speed_scale=resolved_speed,
                client_clock=opts.client_clock,
                runtime_options=opts,
                publish=events.append,
                battle_timeout=600,
            )
            finished = events[-1]
        else:
            options = {"task_binding": task_binding} if task_binding else {}
            status = self.session(pid=pid, **options)
            if not status.get("headless"):
                raise ValueError("空过侦察需要无头常驻 Player")
            if speed_scale is not None and speed_scale != status["speed_scale"]:
                raise ValueError("指定倍率与常驻 Player 启动倍率不一致")
            if any(
                v is not None
                for v in (clock_mode, client_clock, runtime_config, runtime_options)
            ):
                opts, _ = self._resolve_runtime(
                    headless=True,
                    speed_scale=speed_scale
                    if speed_scale is not None
                    else (
                        status["speed_scale"]
                        if clock_mode == "deterministic" or client_clock is False
                        else None
                    ),
                    default_det_speed=16.0,
                    clock_mode=clock_mode,
                    client_clock=client_clock,
                    runtime_config=runtime_config,
                    runtime_options=runtime_options,
                )
                if bool(status.get("client_clock", False)) != opts.client_clock:
                    raise ValueError("常驻 Player 的时钟模式与当前请求不一致")
                if (
                    status.get("runtime_fingerprint") is not None
                    and status["runtime_fingerprint"] != opts.fingerprint()
                ):
                    raise ValueError("常驻 Player 的运行优化配置与当前请求不一致")
            accepted = self.session("start", pid=pid, **request, **options)
            finished = wait_for_record(
                lambda: self.session(pid=pid, **options), pid, accepted["session"]
            )
        return read_report(finished, snapshot, sample_interval)

    def run_lua(
        self,
        script_path,
        *,
        spec=None,
        frozen=None,
        pid=None,
        headless=True,
        speed_scale=None,
        clock_mode=None,
        client_clock=None,
        runtime_config=None,
        runtime_options=None,
        max_instructions=200000,
        params=None,
        trace=None,
        experiment_id=None,
        params_sha256=None,
        on_started=None,
        records_directory=None,
    ):
        from arkrogue.player.lua_runner import load_lua_script, read_lua_report
        from arkrogue.player.research_store import canonical_params_sha256
        from arkrogue.player.scout import wait_for_record
        from arkrogue.player.sweep import encode_params

        script = load_lua_script(script_path)
        if params is not None and params_sha256 is None:
            params_sha256 = canonical_params_sha256(params)
        script_payload = {
            **script,
            "max_instructions_per_tick": int(max_instructions),
        }
        if trace:
            script_payload["trace"] = trace
        if params is not None:
            script_payload["params_json"] = encode_params(params)
        if experiment_id is not None:
            script_payload["experiment_id"] = experiment_id
        if params_sha256 is not None:
            script_payload["params_sha256"] = params_sha256
        snapshot = self._frozen(_battle_request(spec, frozen))
        request = dict(kind="frozen", value=snapshot, lua_script=script_payload)
        records_dir = records_directory or self.state / "records"
        if pid is None:
            opts, resolved_speed = self._resolve_runtime(
                headless=headless,
                speed_scale=speed_scale,
                default_det_speed=16.0,
                clock_mode=clock_mode,
                client_clock=client_clock,
                runtime_config=runtime_config,
                runtime_options=runtime_options,
            )
            events = []
            bound = {}

            def _bound(accepted):
                bound.update(accepted)
                if on_started is not None:
                    on_started(accepted)

            try:
                self._run(
                    request,
                    resident=False,
                    headless=headless,
                    speed_scale=resolved_speed,
                    client_clock=opts.client_clock,
                    runtime_options=opts,
                    publish=events.append,
                    battle_timeout=600,
                    on_started=_bound,
                    records_directory=records_directory,
                )
            except BaseException:
                if bound.get("pid") and bound.get("session"):
                    from arkrogue.player.research_store import recover_bound_run

                    recovered = recover_bound_run(
                        records_dir,
                        pid=bound["pid"],
                        session=bound["session"],
                        experiment_id=experiment_id,
                        expected_script_sha256=script["sha256"],
                        expected_frozen=snapshot,
                        expected_params_sha256=params_sha256,
                    )
                    if recovered is not None:
                        report = read_lua_report(
                            recovered,
                            snapshot,
                            script,
                            experiment_id=experiment_id,
                            params_sha256=params_sha256,
                        )
                        if params is not None:
                            report["params"] = params
                        report["_archive_path"] = recovered["record"]
                        report["_report_path"] = recovered["report_path"]
                        return report
                raise
            finished = events[-1]
        else:
            status = self.session(pid=pid)
            effective_headless = bool(status.get("headless", headless))
            effective_speed = (
                speed_scale
                if speed_scale is not None
                else (
                    status.get("speed_scale")
                    if (
                        clock_mode == "deterministic"
                        or client_clock is False
                        or (
                            runtime_options is not None
                            and not runtime_options.client_clock
                        )
                    )
                    else None
                )
            )
            opts, _ = self._resolve_runtime(
                headless=effective_headless,
                speed_scale=effective_speed,
                default_det_speed=16.0,
                clock_mode=clock_mode,
                client_clock=client_clock,
                runtime_config=runtime_config,
                runtime_options=runtime_options,
            )
            if bool(status.get("client_clock", False)) != opts.client_clock:
                raise ValueError("常驻 Player 的时钟模式与当前请求不一致")
            if (
                status.get("runtime_fingerprint") is not None
                and status["runtime_fingerprint"] != opts.fingerprint()
            ):
                raise ValueError("常驻 Player 的运行优化配置与当前请求不一致")
            accepted = self.session("start", pid=pid, **request)
            if on_started is not None:
                on_started(accepted)
            finished = wait_for_record(
                lambda: self.session(pid=pid),
                pid,
                accepted["session"],
                records_dir=records_dir,
                experiment_id=experiment_id,
                expected_script_sha256=script["sha256"],
                expected_frozen=snapshot,
                expected_params_sha256=params_sha256,
            )
        report = read_lua_report(
            finished,
            snapshot,
            script,
            experiment_id=experiment_id,
            params_sha256=params_sha256,
        )
        if params is not None:
            report["params"] = params
        report["_archive_path"] = str(Path(finished["record"]).resolve())
        report["_report_path"] = str(
            Path(finished["record"]).with_suffix(".lua.json").resolve()
        )
        return report

    def sweep_lua(
        self,
        script_path=None,
        spec=None,
        grid=None,
        *,
        pid=None,
        speed_scale=None,
        clock_mode=None,
        client_clock=None,
        runtime_config=None,
        runtime_options=None,
        workers=1,
        pids=None,
        use_residents=False,
        on_error=None,
        on_result=None,
        prepare=None,
        on_started=None,
    ):
        from arkrogue.player.lua_runner import load_lua_script
        from arkrogue.player.sweep import (
            encode_params,
            grid_cases,
            aggregate_seed_runs,
            candidate_key,
            rank_key,
            ranking_metrics,
            annotate_neighbors,
        )
        from arkrogue.player.research_store import canonical_params_sha256

        scripts = {}
        selections = []
        jobs = []
        for candidate, selected, params, path, label in grid_cases(
            spec, grid, default_script=script_path
        ):
            if path not in scripts:
                scripts[path] = load_lua_script(path)
            script = scripts[path]
            frozen = self._frozen(dict(kind="spec", value=candidate))
            selections.append((selected, params, script["path"], label))
            jobs.append(
                (
                    frozen,
                    {
                        **script,
                        "params_json": encode_params(params),
                        "params_sha256": canonical_params_sha256(params),
                    },
                )
            )
        rows = []

        def selection(index, frozen):
            selected, params, path, label = selections[index]
            return dict(
                case=index + 1,
                seed=frozen["roguelike"]["seed"],
                candidate_key=candidate_key(
                    selected,
                    params,
                    script_id=path if len(scripts) > 1 else None,
                    label=label,
                ),
                script=path,
                label=label,
                params=params,
                operator_overrides=selected,
            )

        def failed(index, frozen, error):
            if on_error:
                on_error(index, frozen, error)
            rows.append(
                dict(
                    **selection(index, frozen),
                    **error,
                    config_match=False,
                    progress={"outcome": "error"},
                )
            )

        def collect(index, frozen, finished, report):
            fields = selection(index, frozen)
            params = fields["params"]
            report["params"] = params
            row = dict(
                **fields,
                **ranking_metrics(report),
                config_match=report.get("params_sha256")
                == canonical_params_sha256(params),
                progress=report["progress"],
                pid=report["pid"],
                session=report["session"],
                report=str(Path(finished["record"]).with_suffix(".lua.json")),
            )
            if on_result:
                on_result(row, frozen, report)
            rows.append(row)

        self.run_lua_batch(
            jobs,
            collect,
            pid=pid,
            speed_scale=speed_scale,
            clock_mode=clock_mode,
            client_clock=client_clock,
            runtime_config=runtime_config,
            runtime_options=runtime_options,
            prepare=prepare,
            on_started=on_started,
            workers=workers,
            pids=pids,
            use_residents=use_residents,
            on_error=failed,
        )
        rows.sort(key=lambda r: r["case"])
        annotate_neighbors(rows)
        if len(grid.get("seeds", [])) > 1:
            rows = aggregate_seed_runs(rows)
        return sorted(rows, key=rank_key)

    def run_lua_batch(
        self,
        jobs,
        collect,
        *,
        workers=1,
        pid=None,
        pids=None,
        use_residents=False,
        speed_scale=None,
        clock_mode=None,
        client_clock=None,
        runtime_config=None,
        runtime_options=None,
        prepare=None,
        on_started=None,
        on_error=None,
        postprocess=None,
    ):
        from arkrogue.player.pool import run_lua_pool

        opts, resolved_speed = self._resolve_runtime(
            headless=True,
            speed_scale=speed_scale,
            default_det_speed=16.0,
            clock_mode=clock_mode,
            client_clock=client_clock,
            runtime_config=runtime_config,
            runtime_options=runtime_options,
        )
        return run_lua_pool(
            self,
            jobs,
            collect,
            workers=workers,
            pid=pid,
            pids=pids,
            use_residents=use_residents,
            speed_scale=resolved_speed,
            runtime_options=opts,
            prepare=prepare,
            on_started=on_started,
            on_error=on_error,
            postprocess=postprocess,
        )

    def replay_axis(self, frozen, context, *, publish, timeout):
        self._run(
            _battle_request(None, frozen),
            publish=publish,
            resident=False,
            axis=context,
            battle_timeout=timeout,
            control=False,
        )

    def freeze_normal(self, identifier, operators, *, hard=False, seed=0):
        from arkrogue.core.state_access import state_lease
        from arkrogue.player.normal import normal_input
        from arkrogue.spec.compiler import compile_roster

        with state_lease(self.state, shared=True):
            version = self._version()
            stage = self.stage_catalog().resolve(identifier, hard=hard)
            common = self._catalogs.catalog_common(version)
            return normal_input(
                stage,
                compile_roster(operators, common),
                seed,
                material_version=version.material_version,
                manifest_sha256=version.manifest_sha256,
                catalog_sha256=common.sha256,
            )

    def run_normal(
        self,
        identifier,
        operators,
        *,
        hard=False,
        seed=0,
        script_path=None,
        publish=None,
        **flags,
    ):
        from arkrogue.player.lua_runner import load_lua_script, read_lua_report

        frozen = self.freeze_normal(identifier, operators, hard=hard, seed=seed)
        request = {"kind": "normal", "value": frozen}
        if script_path is not None:
            request["lua_script"] = load_lua_script(script_path)
        if flags.get("headless"):
            flags.setdefault("battle_timeout", 600)

        def dispatch(event):
            if event["event"] == "finished" and "lua_script" in request:
                read_lua_report(event, frozen, request["lua_script"])
                event = {
                    **event,
                    "report": str(Path(event["record"]).with_suffix(".lua.json")),
                }
            if publish:
                publish(event)

        self._run(request, publish=dispatch, resident=False, **flags)

    def run(
        self,
        spec=None,
        *,
        frozen=None,
        source_spec=None,
        publish=None,
        pause=False,
        **flags,
    ):
        if pause and not flags.get("control"):
            raise ValueError("--pause-on-start 需要 --enable-control")
        self._run(
            {**_battle_request(spec, frozen), "source_spec": source_spec},
            publish=publish,
            resident=False,
            pause=pause,
            **flags,
        )

    def serve(self, spec=None, *, frozen=None, topic_id=None, publish=None, **flags):
        request = (
            _battle_request(spec, frozen)
            if spec is not None or frozen is not None
            else None
        )
        self._run(request, publish=publish, resident=True, topic_id=topic_id, **flags)

    def start(self, spec=None, *, frozen=None, pid=None, source_spec=None):
        snapshot = self._frozen(_battle_request(spec, frozen))
        source = spec if spec is not None else source_spec
        return self.session(
            "start",
            pid=pid,
            kind="frozen",
            value=snapshot,
            **({"source_spec": source} if source is not None else {}),
        )

    def _archive_replay(self, path, frozen, spec):
        from arkrogue.core.layout import os_path
        from arkrogue.player.replay_bundle import make_replay_bundle, save_auto_replay
        from arkrogue.replay_context import build_session_guide

        ops = os_path(str(path) + ".ops.json")
        if not ops.is_file():
            return
        outcome = json.loads(os_path(path).read_bytes())["outcome"]
        if outcome not in ("win", "lose"):
            return
        replay = json.loads(ops.read_bytes())
        if spec is not None:
            spec = dict(spec, seed=frozen["roguelike"]["seed"])
        result = self._validated_request(
            _battle_request(spec, None if spec else frozen)
        )
        guide = build_session_guide(
            self, replay, spec=spec, frozen=frozen, summary=result["summary"]
        )
        bundle = make_replay_bundle(
            replay,
            frozen=frozen,
            spec=spec,
            guide=guide,
            topic_name=self._topic(frozen["roguelike"]["topic_id"]).NAME,
            outcome=outcome,
            profile=self._version().adapter_profile,
        )
        return save_auto_replay(self.state, bundle)

    def list_replays(self):
        from arkrogue.player.replay_bundle import list_replays

        return list_replays(self.state)

    def get_replay(self, bucket, replay_id=None):
        from arkrogue.player.replay_bundle import load_replay

        return load_replay(self.state, bucket, replay_id)

    def save_permanent_replay(self, bundle, *, name=None):
        from arkrogue.player.replay_bundle import save_permanent_replay

        return save_permanent_replay(self.state, bundle, name=name)

    def promote_auto_replay(self, auto_id=None, *, name=None):
        from arkrogue.player.replay_bundle import promote_auto_replay

        return promote_auto_replay(self.state, auto_id, name=name)

    def rename_permanent_replay(self, replay_id, name):
        from arkrogue.player.replay_bundle import rename_permanent_replay

        return rename_permanent_replay(self.state, replay_id, name)

    def delete_replay(self, bucket, replay_id):
        from arkrogue.player.replay_bundle import delete_replay

        return delete_replay(self.state, bucket, replay_id)

    def render_replay_guide(self, bundle):
        from arkrogue.player.replay_bundle import (
            validate_replay_bundle,
            format_guide_filename,
        )
        from arkrogue.player.replay_guide import (
            build_replay_guide,
            render_replay_guide_markdown,
        )

        validate_replay_bundle(bundle)
        if "guide" not in bundle:
            try:
                guide = build_replay_guide(
                    bundle["replay"], spec=bundle["spec"], frozen=bundle["frozen"]
                )
            except (KeyError, TypeError, AttributeError, IndexError) as error:
                raise ValueError(
                    "回放配置无法还原操作轴，请核对主题选项和编队"
                ) from error
            bundle = dict(bundle, guide=guide)
        return dict(
            guide=bundle["guide"],
            markdown=render_replay_guide_markdown(bundle),
            filename=format_guide_filename(bundle),
        )

    def _compile_replay(self, bundle):
        from arkrogue.player.replay_bundle import (
            validate_replay_bundle,
            check_replay_compatibility,
        )

        validate_replay_bundle(bundle)
        result = self._validated_request(
            _battle_request(bundle["spec"], bundle["frozen"])
        )
        frozen = result["battle_input"]
        warnings = check_replay_compatibility(bundle, frozen, self._version())
        return frozen, result["summary"], warnings

    def inspect_replay(self, bundle):
        from arkrogue.replay_context import build_session_guide

        frozen, summary, warnings = self._compile_replay(bundle)
        if "guide" not in bundle:
            spec = bundle["spec"]
            guide = build_session_guide(
                self,
                bundle["replay"],
                spec=spec,
                frozen=frozen,
                summary=summary,
            )
            bundle = dict(bundle, guide=guide)
        return dict(self.render_replay_guide(bundle), warnings=warnings)

    def start_replay(self, bundle, *, pid=None):
        frozen, _, warnings = self._compile_replay(bundle)
        result = self.session(
            "start", pid=pid, kind="frozen", value=frozen, replay=bundle["replay"]
        )
        return dict(result, warnings=warnings)

    def run_replay(self, bundle, *, publish=None, **flags):
        frozen, _, warnings = self._compile_replay(bundle)
        for warning in warnings:
            self.progress(warning)
        self._run(
            dict(kind="frozen", value=frozen, replay=bundle["replay"]),
            publish=publish,
            resident=False,
            **flags,
        )

    def session(self, action="status", *, pid=None, all_sessions=False, **data):
        if all_sessions:
            from arkrogue.player.resident import list_resident_sessions

            if action != "quit" or pid is not None:
                raise ValueError("--all 仅用于 session quit，且不能与 --pid 同用")
            results = []
            for item in list_resident_sessions(self.state):
                target = item["pid"]
                try:
                    results.append(
                        dict(pid=target, result=self.session("quit", pid=target))
                    )
                except (OSError, RuntimeError, ValueError) as error:
                    results.append(dict(pid=target, error=str(error)))
            return {"sessions": results}
        if action not in {"status", "start", "end", "restart", "quit"}:
            raise ValueError("未知会话操作")
        pid = pid if pid is not None else discover_resident_pid(self.state)
        send = submit
        if send is None:
            from arkrogue.player.resident import submit as send

        return send(self.state, pid, {"operation": action, **data})

    def observe(self, action="snapshot", *args, pid=None, **options):
        if action not in {"snapshot", "units", "cards", "devices", "waves", "events"}:
            raise ValueError("未知观察操作")
        return self._session_client(pid, action, args, options)

    def control(self, action, *args, pid=None, **options):
        if action not in {
            "map",
            "state",
            "pause",
            "resume",
            "speed",
            "step",
            "deploy",
            "skill",
            "withdraw",
            "wait_until",
            "diagnostics",
        }:
            raise ValueError("未知战斗控制操作")
        return self._session_client(pid, action, args, options)

    def _session_client(self, pid, action, args, options):
        from arkrogue.player.session_client import BattleSessionClient

        pid = pid if pid is not None else discover_resident_pid(self.state)
        return getattr(BattleSessionClient(pid), action)(*args, **options)

    def _run(
        self,
        request,
        *,
        publish,
        resident,
        pause=False,
        topic_id=None,
        axis=None,
        batch=None,
        battle_timeout=None,
        on_started=None,
        task_id=None,
        **flags,
    ):
        from arkrogue.assets.conversion.store import close_conversion_session
        from arkrogue.assets.deploy.unity_runtime import resolve_unity_runtime
        from arkrogue.assets.planning.mode_spec import NORMAL_MODE, battle_resource_mode
        from arkrogue.assets.planning.planner import close_planning_cache
        from arkrogue.core.state_access import state_lease, acquire_runtime_slot
        from arkrogue.materials.verification import FileVerifier
        from arkrogue.player.resident import ResidentEndpoint

        publish = publish or (lambda value: None)
        flags = dict(flags)
        runtime_config = flags.pop("runtime_config", None)
        clock_mode = flags.pop("clock_mode", None)
        if flags.get("runtime_options") is None:
            opts, resolved_speed = self._resolve_runtime(
                headless=bool(flags.get("headless", False)),
                speed_scale=flags.get("speed_scale"),
                default_det_speed=1.0,
                clock_mode=clock_mode,
                client_clock=flags.get("client_clock"),
                runtime_config=runtime_config,
                enable_diagnostics=bool(flags.get("diagnostics", False)),
            )
            flags["runtime_options"] = opts
            flags["speed_scale"] = resolved_speed
            flags["client_clock"] = opts.client_clock

        with (
            state_lease(self.state, shared=True),
            acquire_runtime_slot(self.state) as slot,
        ):
            version = self._version()
            if request is not None:
                frozen = self._frozen(request)
                actual_topic = battle_resource_mode(frozen)
                if topic_id is not None and topic_id != actual_topic:
                    raise ValueError("指定主题与战斗输入的主题不一致")
                topic_id = actual_topic
                if request["kind"] == "spec":
                    request = {**request, "source_spec": request["value"]}
                if request["kind"] != "normal":
                    request = {**request, "kind": "frozen", "value": frozen}
            elif topic_id != NORMAL_MODE:
                topic_id = self._topic(topic_id, version=version).ID
            with FileVerifier(self.state) as verifier:
                unity = resolve_unity_runtime(
                    self.state, allow_download=False, verifier=verifier
                )
            resources = self._resources(unity, slot_index=slot.index)
            caches = (
                {"planning_cache": {}, "conversion_session": {}} if resident else {}
            )
            try:
                with self._host(
                    resources,
                    version,
                    topic_id=topic_id,
                    runtime_directory=slot.directory,
                    **flags,
                ) as host:
                    if axis is not None:
                        player = slot.directory / "ArkRoguePlayer.exe"
                        with player.open("rb") as stream:
                            axis["identity"]["player_build_sha256"] = (
                                hashlib.file_digest(stream, "sha256").hexdigest()
                            )
                        axis["identity"]["pid"] = host.snapshot()["pid"]

                    captures = (
                        {} if not flags.get("headless") and batch is None else None
                    )

                    def start(value):
                        return self._start(
                            host,
                            resources,
                            version,
                            value,
                            topic_id,
                            axis=axis,
                            captures=captures,
                            **caches,
                        )

                    if batch is not None:
                        return batch(start, host.refresh)
                    accepted = start(request) if request is not None else None
                    if accepted is not None and on_started is not None:
                        on_started(accepted)
                    pid = host.snapshot()["pid"]
                    with ResidentEndpoint(
                        self.state,
                        pid,
                        host,
                        start if resident else None,
                        topic_id=topic_id,
                        task_id=task_id,
                    ) as endpoint:
                        try:
                            self._wait(
                                host,
                                endpoint,
                                accepted,
                                resident,
                                publish,
                                pause=pause,
                                review=flags.get("review", False),
                                captures=captures,
                                battle_timeout=battle_timeout,
                            )
                        except BaseException:
                            if axis is not None:
                                status = host.snapshot()
                                session = axis["identity"].get("session")
                                if (
                                    session is not None
                                    and status.get("last_record_session") == session
                                    and status.get("last_record")
                                ):
                                    publish(
                                        {
                                            "event": "finished",
                                            "session": session,
                                            "record": status["last_record"],
                                        }
                                    )
                            raise
            finally:
                try:
                    if resident:
                        try:
                            close_conversion_session(caches["conversion_session"])
                        finally:
                            close_planning_cache(caches["planning_cache"])
                finally:
                    resources.close()

    def _wait(
        self,
        host,
        endpoint,
        accepted,
        resident,
        publish,
        *,
        pause,
        review,
        captures=None,
        battle_timeout=None,
    ):
        from arkrogue.player.protocol import PlayerState
        from arkrogue.player.session_client import BattleSessionClient

        pid = endpoint.pid
        session = accepted["session"] if accepted else None
        announced = False
        deadline = time.monotonic() + 180
        battle_deadline = time.monotonic() + battle_timeout if battle_timeout else None
        if resident:
            publish(
                {"event": "listening", "pid": pid, "state": host.snapshot()["state"]}
            )
        while not endpoint.closing:
            status = host.refresh(confirm_failure=not review)
            current = status["state"]
            if endpoint.restart_from is not None:
                previous = endpoint.restart_from
                endpoint.restart_from = None
                if captures and previous in captures:
                    captures[previous + 1] = captures[previous]
                if not resident:
                    session = previous + 1
            if captures and status.get("last_record"):
                archived = status.get("last_record_session")
                if archived in captures:
                    frozen, source = captures.pop(archived)
                    try:
                        self._archive_replay(status["last_record"], frozen, source)
                    except Exception as error:
                        self.progress(f"战斗已归档，自动保存回放失败：{error}")
            if current == PlayerState.Failed or (current == "stopped" and not resident):
                raise host.failure(
                    status.get("request_error") or "Player 在归档前停止",
                    code="player.battle_failed",
                    phase="battle",
                )
            if current == "stopped":
                return
            if not resident and not announced and current == PlayerState.Running:
                if pause:
                    client = BattleSessionClient(pid)
                    if not client.state().get("is_playing"):
                        endpoint.poll()
                        if time.monotonic() > deadline:
                            raise TimeoutError("等待原版战斗进入可操作状态超时")
                        continue
                    client.pause()
                publish({"event": "ready", "pid": pid, "session": session})
                announced = True
            if (
                not resident
                and current == PlayerState.EnvironmentReady
                and status.get("last_record_session") == session
            ):
                publish(
                    {
                        "event": "finished",
                        "pid": pid,
                        "session": session,
                        "record": status["last_record"],
                    }
                )
                return
            if not resident and not announced and time.monotonic() > deadline:
                raise TimeoutError("等待本场战斗开始超时")
            if battle_deadline is not None and time.monotonic() > battle_deadline:
                raise TimeoutError("等待战斗归档超时")
            endpoint.poll(status)


def _battle_request(spec, frozen):
    if (spec is None) == (frozen is None):
        raise ValueError("须提供一份战斗规格或冻结输入")
    return (
        {"kind": "frozen", "value": frozen}
        if frozen is not None
        else {"kind": "spec", "value": spec}
    )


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


def _check_frozen_schema(value):
    if not isinstance(value, dict) or value.get("schema") != BATTLE_INPUT_SCHEMA:
        raise DomainError(
            "冻结入口需要 arkrogue-battle-input-v1",
            code="cli.frozen_schema",
            path="/schema",
        )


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
    started = time.perf_counter()
    result = resolve(
        frozen.battle_input.read(),
        lambda value: resources.plan_battle(
            version,
            value,
            progress=progress,
            preparation_timings=loading_seconds,
            conversion_session=conversion_session,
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
