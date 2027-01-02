"""Manage local versions, installed resources and Player hosts."""

from contextlib import contextmanager

from arkrogue.core.runtime_paths import resolve_runtime_paths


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
        raise FileNotFoundError("当前数据目录没有已启用的材料，请执行 arkrogue setup")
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
                raise ValueError("客户端版本不兼容：" + "；".join(assessment["issues"]))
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


def launch_detached_serve(self, arguments, *, count=1):
    from arkrogue.player.resident import launch_detached

    return launch_detached(self.state, arguments, count=count)


def discover_resident_pid(state):
    from arkrogue.player.resident import discover_resident_pid as discover

    return discover(state)
