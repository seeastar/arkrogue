"""Public application interface for catalogs, battles and replays."""

import threading

from arkrogue.core.runtime_paths import resolve_runtime_paths

from . import battle, catalog, lua_ops, replays, runtime, validation
from .catalog import _preview_single_operator
from .runtime import discover_resident_pid
from .validation import prepare_battle_input

submit = None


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

    _resources = runtime._resources
    _version = runtime._version
    _resolve_runtime = runtime._resolve_runtime
    _host = runtime._host
    status = runtime.status
    setup = runtime.setup
    ensure_catalogs_up_to_date = runtime.ensure_catalogs_up_to_date
    launch_detached_serve = runtime.launch_detached_serve

    discover_topics = catalog.discover_topics
    preview_stage = catalog.preview_stage
    stage_catalog = catalog.stage_catalog
    list_topics = catalog.list_topics
    _topic = catalog._topic
    describe_topic = catalog.describe_topic
    query_catalog = catalog.query_catalog
    entity_names = catalog.entity_names

    draft_spec = validation.draft_spec
    validate = validation.validate
    validate_request = validation.validate_request
    _validated_request = validation._validated_request
    _frozen = validation._frozen
    brief = validation.brief
    _brief_context = validation._brief_context
    _range = validation._range
    check_range = validation.check_range
    find_range = validation.find_range

    freeze_normal = battle.freeze_normal
    run_normal = battle.run_normal
    run = battle.run
    serve = battle.serve
    start = battle.start
    observe = battle.observe
    control = battle.control
    _run = battle._run
    _wait = battle._wait

    scout = lua_ops.scout
    run_lua = lua_ops.run_lua
    sweep_lua = lua_ops.sweep_lua
    run_lua_batch = lua_ops.run_lua_batch
    replay_axis = lua_ops.replay_axis

    _archive_replay = replays._archive_replay
    list_replays = replays.list_replays
    get_replay = replays.get_replay
    replay_filename = replays.replay_filename
    save_permanent_replay = replays.save_permanent_replay
    promote_auto_replay = replays.promote_auto_replay
    rename_permanent_replay = replays.rename_permanent_replay
    delete_replay = replays.delete_replay
    render_replay_guide = replays.render_replay_guide
    _compile_replay = replays._compile_replay
    inspect_replay = replays.inspect_replay
    start_replay = replays.start_replay
    run_replay = replays.run_replay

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
        return battle._start(
            self,
            prepare_battle_input,
            host,
            resources,
            version,
            request,
            topic_id,
            axis=axis,
            captures=captures,
            **caches,
        )

    def session(self, action="status", *, pid=None, all_sessions=False, **data):
        return battle.session(
            self,
            discover_resident_pid,
            submit,
            action,
            pid=pid,
            all_sessions=all_sessions,
            **data,
        )

    def _session_client(self, pid, action, args, options):
        return battle._session_client(
            self, discover_resident_pid, pid, action, args, options
        )

    def preview_operator_attributes(self, operators, *, topic_id=None, defaults=None):
        """Return display attributes for each operator independently of stage validation."""
        return catalog.preview_operator_attributes(
            self,
            _preview_single_operator,
            operators,
            topic_id=topic_id,
            defaults=defaults,
        )
