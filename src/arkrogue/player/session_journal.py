"""Bounded collection for interactive attempts, independent of original journals."""

from pathlib import Path
import json
import time

from .observe import ObserverClient
from .protocol import PlayerState
from .session_history import SessionHistory


class SessionJournal:
    """One local writer per host. A missing page never proves a negative."""

    def __init__(self, state, pid, *, observer=None):
        self.state = Path(state)
        self.pid = pid
        self.observer = observer or ObserverClient(pid)
        self.history = None
        self.frozen = None
        self.session = None
        self.cursor = 0
        self.digest = None
        self.next_sample = 0
        self.next_snapshot = 0
        self.observation_error = False
        self.latest = None
        self.ending = None
        self.restart = None
        self.active_seen = False

    def begin(self, frozen):
        if self.history is not None:
            raise RuntimeError("上一局留痕尚未结束，不能覆盖")
        self.history = SessionHistory.begin(self.state, pid=self.pid, frozen=frozen)
        self.frozen = frozen
        self.session = None
        self.digest = None
        self.ending = None
        self.observation_error = False
        self.next_sample = 0
        self.next_snapshot = 0
        self.restart = None
        self.active_seen = False

    def bind(self, response):
        if self.history is None:
            return
        session = response.get("session")
        if type(session) is not int or session <= 0:
            self.finish("start_unconfirmed")
            return
        digest = response.get("snapshot_sha256")
        self.history.bind(session, prepared_input_sha256=digest)
        self.session = session
        self.digest = digest

    def mark_restart(self):
        if self.session is not None and self.digest:
            self.restart = (self.frozen, self.session, self.digest)
            self.ending = "restart_requested"

    def observe(self, status, *, force=False):
        if self.history is None or self.session is None:
            return
        if not force and time.monotonic() < self.next_sample:
            return
        self.next_sample = time.monotonic() + 0.5
        try:
            page = self.observer.events(after=self.cursor)
        except (OSError, RuntimeError, ValueError):
            # Controller and game state do not depend on telemetry.
            if not self.observation_error:
                self.history.record("gap", {"reason": "observer_unavailable"})
                self.observation_error = True
        else:
            self.observation_error = False
            self.cursor = page["next_cursor"]
            if page["gap"]:
                self.history.record("gap", {"reason": "observer_cursor_lost"})
            for event in page["events"]:
                frame = event.get("frame")
                if event.get("session") == self.session:
                    self.history.record(
                        "event", event, frame=frame, session_id=self.session
                    )
            if force and self.cursor != page["latest_sequence"]:
                self.history.record("gap", {"reason": "terminal_observer_backlog"})
        if (
            status.get("session") != self.session
            or status.get("snapshot_sha256") != self.digest
        ):
            return
        if force or time.monotonic() >= self.next_snapshot:
            self.next_snapshot = time.monotonic() + 5
            self._snapshot()

    def _snapshot(self):
        try:
            snapshot = self.observer.snapshot()
        except (OSError, RuntimeError, ValueError):
            return
        frame = snapshot.get("frame")
        if snapshot.get("session") == self.session and isinstance(frame, dict):
            self.history.record(
                "snapshot",
                {"state": snapshot.get("state_name", snapshot.get("state")), **frame},
                frame=frame.get("number"),
                session_id=self.session,
            )

    def operation(self, command, intent):
        if self.history is None or self.session is None:
            return None
        self.history.record(
            "operation", {**intent, "command": command}, session_id=self.session
        )
        return self.history.attempt_id

    def receipt(self, response, *, attempt_id, command):
        if self.history is None or attempt_id != self.history.attempt_id:
            return False
        receipt = response.get("receipt")
        if not isinstance(receipt, dict):
            return False
        session = receipt.get("session")
        envelope_session = response.get("session", session)
        if (
            type(session) is not int
            or session != self.session
            or type(envelope_session) is not int
            or envelope_session != session
        ):
            return False
        frame = receipt.get("effect_frame")
        if frame is None:
            frame = receipt.get("accepted_frame")
        return self.history.record(
            "receipt",
            {**receipt, "command": command},
            frame=frame,
            session_id=self.session,
        )

    def descriptor(self):
        if self.history is None:
            return self.latest or {}
        return {
            "attempt_id": self.history.attempt_id,
            "session": self.session,
            "record_directory": str(self.history.directory),
        }

    def _original_outcome(self, status):
        if (
            type(self.session) is not int
            or status.get("last_record_session") != self.session
            or not isinstance(status.get("last_record"), str)
            or not self.digest
        ):
            return "unknown"
        try:
            record = Path(status["last_record"]).resolve(strict=True)
            if not record.is_relative_to((self.state / "records").resolve()):
                return "unknown"
            with record.open("rb") as stream:
                data = stream.read((4 << 20) + 1)
            if len(data) > 4 << 20:
                return "unknown"
            value = json.loads(data)
            if (
                not isinstance(value, dict)
                or value.get("schema") != "arkrogue-session-result-v1"
                or value.get("pid") != self.pid
                or value.get("session") != self.session
                or value.get("snapshot_sha256") != self.digest
            ):
                return "unknown"
            outcome = value.get("outcome")
            if outcome == "user_ended" or (
                outcome in {"win", "lose"}
                and value.get("presentation_complete") is True
            ):
                return outcome
            return "unknown"
        except (OSError, ValueError):
            return "unknown"

    def finish(self, reason, status=None):
        if self.history is None:
            return
        self.latest = self.descriptor()
        outcome = self._original_outcome(status) if status else "unknown"
        self.history.finish(reason, outcome=outcome)
        self.history = None

    def update(self, status):
        if self.restart is not None:
            frozen, session, digest = self.restart
            successor = status.get("session")
            if (
                type(successor) is int
                and successor > session
                and status.get("snapshot_sha256") == digest
            ):
                self.finish("restart_requested", status)
                self.begin(frozen)
                self.bind(status)
        if self.history is None or self.session is None:
            return
        complete = status.get("last_record_session") == self.session
        state = status.get("state")
        if state in (PlayerState.Ready, PlayerState.Running, PlayerState.Finished):
            self.active_seen = True
        if state == "stopped":
            self.finish(self.ending or "interrupted", status)
        else:
            self.observe(status, force=complete)
            if complete:
                self.finish(self.ending or "completed", status)
            elif (
                state == PlayerState.EnvironmentReady
                and status.get("session") == self.session
                and (self.active_seen or self.ending is not None)
                and not status.get("host_operation")
            ):
                self.finish(self.ending or "result_unavailable", status)
