"""API controller bridging HTTP requests to the public ArkRogue facade."""

import threading

from arkrogue.core.errors import DomainError


ALLOWED_SESSION_ACTIONS = frozenset({"end", "restart", "quit"})


def _parse_optional_int(value, *, name):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError(f"{name} 必须为整数")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdecimal():
        return int(value.strip())
    raise ValueError(f"{name} 必须为正整数")


def _parse_bool(value, *, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise ValueError("开关参数必须为布尔值")


def _extract_map_preview(full_stage):
    from arkrogue.materials.catalog.battle_details import extract_map_preview

    details = (full_stage or {}).get("details")
    if not isinstance(details, dict):
        return None
    return extract_map_preview(details.get("geometry"))


def _default_launcher(state, arguments):
    from arkrogue.player.resident import launch_detached

    return launch_detached(state, arguments)


class UiController:
    """Thread-safe JSON API controller backed by the public ArkRogue facade."""

    def __init__(self, service, *, launcher=None):
        self._service = service
        self._launcher = launcher or _default_launcher
        self._catalog_lock = threading.RLock()
        self._battle_lock = threading.Lock()
        self._serve_lock = threading.Lock()

    @property
    def state(self):
        return self._service.state

    def close(self):
        with self._catalog_lock:
            self._service.close()

    def status(self):
        with self._catalog_lock:
            return self._service.status()

    def list_topics(self):
        with self._catalog_lock:
            return {"topics": self._service.list_topics()}

    def describe_topic(self, topic_id):
        with self._catalog_lock:
            return self._service.describe_topic(topic_id)

    def query_catalog(
        self,
        kind,
        *,
        identifier=None,
        topic_id=None,
        query=None,
        limit=None,
        full=False,
    ):
        parsed_limit = _parse_optional_int(limit, name="limit")
        with self._catalog_lock:
            data = self._service.query_catalog(
                kind,
                identifier,
                topic_id=topic_id or None,
                query=query or None,
                limit=parsed_limit,
                full=bool(full),
            )
            if (
                kind == "stage"
                and not full
                and isinstance(data, dict)
                and not data.get("map_preview")
            ):
                try:
                    full_stage = self._service.query_catalog(
                        "stage",
                        identifier,
                        topic_id=topic_id or None,
                        full=True,
                    )
                    preview = _extract_map_preview(full_stage)
                    if preview is not None:
                        data = {**data, "map_preview": preview}
                except (OSError, RuntimeError, ValueError):
                    pass
        return {"kind": kind, "data": data}

    def validate_spec(self, payload):
        if not isinstance(payload, dict):
            raise ValueError("请求体必须为 JSON 对象")
        spec = payload.get("spec", payload)
        if not isinstance(spec, dict):
            raise ValueError("spec 必须为 JSON 对象")
        strict = _parse_bool(payload.get("strict"), default=False)
        include_battle_input = _parse_bool(
            payload.get("include_battle_input"), default=False
        )
        with self._catalog_lock:
            result = self._service.validate(spec)
        rejected = not result["valid"] or (strict and bool(result["warnings"]))
        response = {
            key: value
            for key, value in result.items()
            if include_battle_input or key != "battle_input"
        }
        response["strict"] = strict
        response["rejected"] = rejected
        return response

    def preview_operator_attributes(self, payload):
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise ValueError("请求体必须为 JSON 对象")
        operators = payload.get("operators", [])
        if not isinstance(operators, list):
            raise ValueError("operators 必须为数组")
        defaults = payload.get("defaults")
        if defaults is not None and not isinstance(defaults, dict):
            raise ValueError("defaults 必须为 JSON 对象")
        topic_id = payload.get("topic_id")
        if topic_id is not None and (
            not isinstance(topic_id, str) or not topic_id.strip()
        ):
            raise ValueError("topic_id 必须为非空字符串")
        with self._catalog_lock:
            return self._service.preview_operator_attributes(
                operators,
                topic_id=topic_id.strip() if topic_id else None,
                defaults=defaults,
            )

    def serve(self, payload):
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise ValueError("请求体必须为 JSON 对象")
        topic_id = payload.get("topic_id")
        if topic_id is not None and (
            not isinstance(topic_id, str) or not topic_id.strip()
        ):
            raise ValueError("topic_id 必须为非空字符串")
        enable_control = _parse_bool(payload.get("enable_control"), default=False)
        enable_diagnostics = _parse_bool(
            payload.get("enable_diagnostics"), default=False
        )
        review_result = _parse_bool(payload.get("review_result"), default=False)

        arguments = ["serve"]
        if topic_id:
            arguments.extend(["--topic", topic_id.strip()])
        if enable_control:
            arguments.append("--enable-control")
        if enable_diagnostics:
            arguments.append("--enable-diagnostics")
        if review_result:
            arguments.append("--review-result")

        if not self._serve_lock.acquire(blocking=False):
            raise DomainError(
                "常驻 Player 正在启动中，请稍候",
                code="ui.serve_in_progress",
                phase="serve",
                recovery="等待当前启动完成后再操作。",
            )
        try:
            return self._launcher(self._service.state, arguments)
        finally:
            self._serve_lock.release()

    def session_status(self, *, pid=None):
        parsed_pid = _parse_optional_int(pid, name="pid")
        return self._service.session("status", pid=parsed_pid)

    def session_action(self, action, payload=None):
        if action not in ALLOWED_SESSION_ACTIONS:
            raise ValueError(f"不支持的会话动作：{action}")
        payload = payload or {}
        if not isinstance(payload, dict):
            raise ValueError("请求体必须为 JSON 对象")
        parsed_pid = _parse_optional_int(payload.get("pid"), name="pid")
        with self._battle_lock:
            return self._service.session(action, pid=parsed_pid)

    def list_replays(self):
        return self._service.list_replays()

    def get_replay(self, bucket, replay_id, *, guide=False):
        from arkrogue.player.replay_bundle import format_replay_filename

        bundle = self._service.get_replay(bucket, replay_id)
        if guide:
            return self._service.render_replay_guide(bundle)
        return {"bundle": bundle, "filename": format_replay_filename(bundle)}

    def replay_action(self, action, payload):
        if not isinstance(payload, dict):
            raise ValueError("请求体必须为 JSON 对象")
        replay_id = payload.get("id")
        name = payload.get("name")
        bucket = payload.get("bucket")
        if name is not None and not isinstance(name, str):
            raise ValueError("回放名称必须为字符串")
        if replay_id is not None and (not isinstance(replay_id, str) or not replay_id):
            raise ValueError("回放编号必须为非空字符串")
        if "bundle" in payload:
            bundle = payload["bundle"]
            if (
                not isinstance(bundle, dict)
                or replay_id is not None
                or bucket is not None
            ):
                raise ValueError("请单独提供回放包对象")
        elif action == "save" and bucket in (None, "auto"):
            return self._service.promote_auto_replay(replay_id, name=name)
        else:
            if bucket not in ("auto", "saved") or not replay_id:
                raise ValueError("请指定回放库和回放编号")
            if action == "delete":
                return self._service.delete_replay(bucket, replay_id)
            if action == "rename" and bucket == "saved" and name and name.strip():
                return self._service.rename_permanent_replay(replay_id, name.strip())
            if action not in ("inspect", "start"):
                raise ValueError("请检查回放库和操作参数")
            bundle = self._service.get_replay(bucket, replay_id)

        if action == "save":
            return self._service.save_permanent_replay(bundle, name=name)
        if action == "inspect":
            with self._catalog_lock:
                return self._service.inspect_replay(bundle)
        if action == "start":
            pid = _parse_optional_int(payload.get("pid"), name="pid")
            with self._battle_lock, self._catalog_lock:
                return self._service.start_replay(bundle, pid=pid)
        raise ValueError("不支持的回放操作")

    def start_battle(self, payload):
        if not isinstance(payload, dict):
            raise ValueError("请求体必须为 JSON 对象")
        spec = payload.get("spec")
        if not isinstance(spec, dict):
            raise ValueError("请提供待开战的 spec 对象")
        strict = _parse_bool(payload.get("strict"), default=False)
        parsed_pid = _parse_optional_int(payload.get("pid"), name="pid")
        with self._catalog_lock:
            validation = self._service.validate(spec)
        rejected = not validation["valid"] or (strict and bool(validation["warnings"]))
        if rejected:
            report = {
                key: value for key, value in validation.items() if key != "battle_input"
            }
            report["strict"] = strict
            report["rejected"] = True
            return 422, {"rejected": True, "validation": report}
        with self._battle_lock:
            accepted = self._service.start(
                frozen=validation["battle_input"], pid=parsed_pid, source_spec=spec
            )
        summary_validation = {
            key: value for key, value in validation.items() if key != "battle_input"
        }
        return 200, {
            "rejected": False,
            "accepted": accepted,
            "validation": summary_validation,
        }
