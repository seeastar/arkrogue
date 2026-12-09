"""从独立的本机接口查询 Player 或按游标订阅战斗事件。"""

import time

from arkrogue.core.contracts import validate

from .control import _call_pipe
from .protocol import OBSERVATION_SCHEMA


class ObservationError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ObserverClient:
    """Read a single Player's snapshots and ordered events without a control lease."""

    def __init__(self, pid: int, transport=_call_pipe):
        if type(pid) is not int or pid <= 0:
            raise ValueError("Player pid 必须为正整数")
        self.pid = pid
        self._pipe = rf"\\.\pipe\ArkRogueObserve.{pid}"
        self._transport = transport
        self._stream_id = None

    def _request(self, message: str, kind: str) -> dict:
        response = self._transport(self._pipe, message)
        if response.get("schema") != OBSERVATION_SCHEMA:
            raise ObservationError("schema_mismatch")
        validate(
            "player/observation.schema.json",
            response,
            code="player.observation_invalid",
        )
        if response["pid"] != self.pid:
            raise ObservationError("pid_mismatch")
        if self._stream_id is not None and response["stream_id"] != self._stream_id:
            raise ObservationError("stream_changed")
        self._stream_id = response["stream_id"]
        if response["kind"] == "error":
            raise ObservationError(response["code"])
        if response["kind"] != kind:
            raise ObservationError("unexpected_response")
        return response

    def snapshot(self) -> dict:
        return self._request("snapshot\n", "snapshot")

    @staticmethod
    def _target(collection, uid):
        if (
            collection not in ("character", "enemy")
            or type(uid) is not int
            or not 0 <= uid < 2**32
        ):
            raise ValueError("单位须指定 character/enemy 与本局实例 UID")

    def units(self, collection: str, offset: int = 0) -> dict:
        if collection not in ("character", "enemy"):
            raise ValueError("单位集合须为 character 或 enemy")
        if type(offset) is not int or not 0 <= offset < 2**31:
            raise ValueError("单位分页偏移无效")
        # v1.0's unit schema prohibits extra row keys. Negotiate the extended
        # projection on a separate wire verb; its legacy verb stays unchanged.
        try:
            page = self._request(f"unit-page {collection} {offset}\n", "units")
        except ObservationError as exc:
            if exc.code != "invalid_request":
                raise
            page = self._request(f"units {collection} {offset}\n", "units")
        if page["collection"] != collection or page["offset"] != offset:
            raise ObservationError("invalid_unit_page")
        return page

    def coherent_units(self, collection: str) -> list:
        """Read immutable data captured in one call, even if actions apply while paused.

        Captures up to 128 units of one side on demand. Older Players can only
        promise consistency for a single page. Never merge live offset pages.
        """
        if collection not in ("character", "enemy"):
            raise ValueError("单位集合须为 character 或 enemy")
        try:
            page = self._request(f"capture-units {collection}\n", "units")
        except ObservationError as exc:
            if exc.code != "invalid_request":
                raise
            page = self.units(collection)
            if page["next_offset"] is not None:
                raise ObservationError("coherent_snapshot_unavailable") from exc
        token = page.get("snapshot_id")
        identity = (page["session"], page["frame"], page["total"], token)
        rows, seen, offset = [], set(), 0
        while True:
            if (
                page["session"],
                page["frame"],
                page["total"],
                page.get("snapshot_id"),
            ) != identity:
                raise ObservationError("snapshot_changed")
            if page["collection"] != collection or page["offset"] != offset:
                raise ObservationError("invalid_unit_page")
            for unit in page["units"]:
                uid = unit["instance_uid"]
                if unit["collection"] != collection or uid in seen:
                    raise ObservationError("invalid_unit_page")
                seen.add(uid)
                rows.append(unit)
            next_offset = page["next_offset"]
            if next_offset is None:
                return rows
            if not token or not offset < next_offset < page["total"]:
                raise ObservationError("invalid_unit_page")
            offset = next_offset
            page = self._request(
                f"unit-snapshot {collection} {token} {offset}\n", "units"
            )

    def unit(self, collection: str, uid: int) -> dict:
        self._target(collection, uid)
        page = self._request(f"unit {collection} {uid}\n", "units")
        if (
            page.get("lookup_uid") != uid
            or page["collection"] != collection
            or len(page["units"]) > 1
            or any(
                row["instance_uid"] != uid or row["collection"] != collection
                for row in page["units"]
            )
        ):
            raise ObservationError("invalid_unit_page")
        return page

    def _evidence(self, command, collection, uid):
        from .target_evidence import explain_target

        self._target(collection, uid)
        result = self._request(f"{command} {collection} {uid}\n", "target_evidence")
        if result["instance_uid"] != uid or result["collection"] != collection:
            raise ObservationError("target_mismatch")
        try:
            summary = explain_target(result)
        except ValueError as exc:
            raise ObservationError("invalid_target_history") from exc
        return {**result, "attribution": summary}

    def track(self, collection: str, uid: int) -> dict:
        """Opt in to bounded observations of one current instance in this session."""
        return self._evidence("track", collection, uid)

    def evidence(self, collection: str, uid: int) -> dict:
        return self._evidence("evidence", collection, uid)

    def waves(self) -> dict:
        return self._request("waves\n", "waves")

    def events(self, after: int = 0) -> dict:
        if type(after) is not int or not 0 <= after < 2**64:
            raise ValueError("观察游标无效")
        page = self._request(f"events {after}\n", "events")
        cursor = after
        if page["gap"]:
            cursor = page["oldest_sequence"] - 1
            if cursor <= after:
                raise ObservationError("invalid_event_page")
        for event in page["events"]:
            cursor += 1
            if event["sequence"] != cursor:
                raise ObservationError("invalid_event_page")
        if (
            page["next_cursor"] != cursor
            or cursor > page["latest_sequence"]
            or (not page["events"] and cursor < page["latest_sequence"])
        ):
            raise ObservationError("invalid_event_page")
        return page

    def subscribe(self, after: int = 0, *, poll_interval: float = 0.25):
        """Yield pages with events, including the gap flag when older events were evicted."""
        while True:
            page = self.events(after)
            after = page["next_cursor"]
            if page["events"] or page["gap"]:
                yield page
            if after == page["latest_sequence"]:
                time.sleep(poll_interval)
