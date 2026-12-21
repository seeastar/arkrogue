"""Offline analysis of native Lua battle reports (v1 and v2)."""

from itertools import zip_longest
from math import dist
import re

_SCRIPT_EVENT_KINDS = frozenset({"script_action", "script_log"})
_DEPARTURE_CATEGORIES = (
    "operator_died",
    "operator_withdrawn",
    "token_or_trap_removed",
    "form_switch_or_reborn",
    "unknown",
)
_BLOCKING_INTEGRITY_REASONS = frozenset(
    {
        "missing_terminal",
        "missing_terminal_snapshot",
        "action_after_duration",
        "hit_after_duration",
        "event_after_duration",
        "recorder_error",
        "combat_error",
        "missing_duration",
        "truncated_sections",
    }
)


def _unique_preserve(items):
    seen = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def evaluate_integrity(report: dict) -> dict:
    """Verify timeline, terminal evidence and recorder diagnostics without mutating input."""
    outcome = report.get("outcome")
    reported_duration = report.get("duration_frames")
    if reported_duration is not None:
        reported_duration = int(reported_duration)
    battle_end_frame = report.get("battle_end_frame")
    if battle_end_frame is not None:
        battle_end_frame = int(battle_end_frame)
    terminal_summary = report.get("terminal_summary")
    events = report.get("events") or ()
    axis = report.get("executed_axis") or ()
    snapshots = report.get("snapshots") or ()
    combat_stats = report.get("combat_stats") or ()
    rec_diag = report.get("recorder_diagnostics") or {}

    last_snapshot_frame = max(
        (int(s["frame"]) for s in snapshots if s.get("frame") is not None),
        default=None,
    )
    last_regular_event_frame = max(
        (
            int(e["frame"])
            for e in events
            if e.get("kind") not in _SCRIPT_EVENT_KINDS and e.get("frame") is not None
        ),
        default=None,
    )
    last_action_frame = max(
        (int(a["frame"]) for a in axis if a.get("frame") is not None),
        default=None,
    )
    max_observed_hit_frame = max(
        (
            int(hit["frame"])
            for unit in combat_stats
            for hit in (unit.get("recent_hits") or ())
            if hit.get("frame") is not None
        ),
        default=None,
    )

    has_terminal_snapshot = any(s.get("tag") == "terminal" for s in snapshots)
    has_terminal_summary = (
        isinstance(terminal_summary, dict) and terminal_summary.get("frame") is not None
    )
    terminal_present = has_terminal_snapshot or has_terminal_summary
    effective_end = (
        battle_end_frame if battle_end_frame is not None else reported_duration
    )

    reasons = []
    affected = []

    if reported_duration is None:
        reasons.append("missing_duration")
        affected.extend(["duration_frames", "actions_per_minute"])

    if outcome in ("win", "lose"):
        if not terminal_present:
            reasons.append("missing_terminal")
            affected.extend(
                [
                    "survived",
                    "zero_loss_satisfied",
                    "goal_losses",
                    "died_unit_count",
                    "leaked_count",
                ]
            )
        elif not has_terminal_snapshot:
            reasons.append("missing_terminal_snapshot")
            affected.extend(["survived", "unit_lifecycle"])

    if effective_end is not None:
        if last_action_frame is not None and last_action_frame > effective_end:
            reasons.append("action_after_duration")
            affected.extend(["duration_frames", "actions_per_minute"])
        if (
            max_observed_hit_frame is not None
            and max_observed_hit_frame > effective_end
        ):
            reasons.append("hit_after_duration")
            affected.extend(
                [
                    "duration_frames",
                    "actions_per_minute",
                    "survived",
                    "zero_loss_satisfied",
                    "goal_losses",
                    "died_unit_count",
                    "leaked_count",
                ]
            )
        if (
            last_regular_event_frame is not None
            and last_regular_event_frame > effective_end
        ):
            reasons.append("event_after_duration")
            affected.extend(["duration_frames", "actions_per_minute", "survived"])

    if int(rec_diag.get("error_count") or 0) > 0 or rec_diag.get("first_error"):
        reasons.append("recorder_error")
        affected.extend(
            [
                "survived",
                "zero_loss_satisfied",
                "goal_losses",
                "died_unit_count",
                "leaked_count",
            ]
        )

    if report.get("combat_error"):
        reasons.append("combat_error")
        affected.extend(
            ["damage_dealt", "damage_taken", "healing_done", "top_damage_unit"]
        )

    truncated = set(rec_diag.get("truncated_sections") or ())
    if "attack_trace" in truncated:
        affected.append("attack_trace")
    if truncated - {"attack_trace"}:
        reasons.append("truncated_sections")
        affected.extend(["events", "snapshots"])

    reasons = _unique_preserve(reasons)
    affected = _unique_preserve(affected)

    missing_ranges = []
    if any(r in _BLOCKING_INTEGRITY_REASONS for r in reasons):
        status = "incomplete"
        observed_candidates = [
            f for f in (last_regular_event_frame, last_snapshot_frame) if f is not None
        ]
        ceiling_candidates = [
            f
            for f in (effective_end, last_action_frame, max_observed_hit_frame)
            if f is not None
        ]
        if observed_candidates and ceiling_candidates:
            last_obs = max(observed_candidates)
            ceiling = max(ceiling_candidates)
            if ceiling > last_obs:
                missing_ranges.append([last_obs + 1, ceiling])
        elif ceiling_candidates and not observed_candidates:
            missing_ranges.append([0, max(ceiling_candidates)])
    elif outcome in ("win", "lose") and terminal_present and effective_end is not None:
        status = "complete"
    elif (
        outcome in ("aborted", "script_error", "user_ended")
        and effective_end is not None
    ):
        status = "complete"
    else:
        status = "unknown"

    return {
        "status": status,
        "reported_duration_frames": reported_duration,
        "battle_end_frame": battle_end_frame,
        "last_snapshot_frame": last_snapshot_frame,
        "last_regular_event_frame": last_regular_event_frame,
        "last_action_frame": last_action_frame,
        "max_observed_hit_frame": max_observed_hit_frame,
        "terminal_present": terminal_present,
        "missing_ranges": missing_ranges,
        "reasons": reasons,
        "affected_metrics": affected,
    }


def _life_points_by_frame(report: dict) -> list[dict]:
    """Build ordered (frame, life_point, temp_life_point, tag) observations."""
    rows = []
    for snap in report.get("snapshots") or ():
        state = snap.get("state") or {}
        if "life_point" not in state or state["life_point"] is None:
            continue
        frame = int(snap.get("frame") or 0)
        temp = state.get("temp_life_point")
        rows.append(
            {
                "frame": frame,
                "life_point": int(state["life_point"]),
                "temp_life_point": int(temp) if temp is not None else 0,
                "tag": snap.get("tag") or "",
            }
        )
    summary = report.get("terminal_summary")
    if isinstance(summary, dict) and summary.get("life_point") is not None:
        temp = summary.get("temp_life_point")
        rows.append(
            {
                "frame": int(summary["frame"]),
                "life_point": int(summary["life_point"]),
                "temp_life_point": int(temp) if temp is not None else 0,
                "tag": "terminal_summary",
            }
        )
    # Keep deterministic ordering within the same frame.
    rows.sort(
        key=lambda item: (
            item["frame"],
            1 if item["tag"] in ("terminal", "terminal_summary") else 0,
        )
    )
    return rows


def analyze_goal_losses(
    report: dict,
    *,
    integrity: dict | None = None,
    allow_temp_loss: bool = False,
) -> dict:
    """Compute permanent/temp life losses and distinguish no-loss exits."""
    integrity = integrity or evaluate_integrity(report)
    events = report.get("events") or ()
    policy = "no_permanent_loss" if allow_temp_loss else "no_permanent_or_temp_loss"
    native_life_events = [e for e in events if e.get("kind") == "life_point_changed"]
    leak_events = [e for e in events if e.get("kind") == "enemy_leaked"]
    obs = _life_points_by_frame(report)

    loss_events = []
    permanent_loss = 0
    temp_loss = 0
    recovered_perm = 0
    recovered_temp = 0
    net_perm = None
    net_temp = None
    has_life_timeline = bool(native_life_events or obs)

    if native_life_events:
        first = native_life_events[0]
        last = native_life_events[-1]
        for ev in native_life_events:
            dl = int(ev.get("delta_life") or 0)
            dt = int(ev.get("delta_temp") or 0)
            if dl < 0:
                permanent_loss += -dl
            elif dl > 0:
                recovered_perm += dl
            if dt < 0:
                temp_loss += -dt
            elif dt > 0:
                recovered_temp += dt
            loss_events.append(
                {
                    "source": "native_event",
                    "frame": int(ev.get("frame") or 0),
                    "before_life": ev.get("before_life"),
                    "after_life": ev.get("after_life"),
                    "before_temp": ev.get("before_temp"),
                    "after_temp": ev.get("after_temp"),
                    "delta_life": dl,
                    "delta_temp": dt,
                    "same_frame_exited_enemies": list(
                        ev.get("same_frame_exited_enemies") or ()
                    ),
                }
            )
        if first.get("before_life") is not None and last.get("after_life") is not None:
            net_perm = int(last["after_life"]) - int(first["before_life"])
        if first.get("before_temp") is not None and last.get("after_temp") is not None:
            net_temp = int(last["after_temp"]) - int(first["before_temp"])
    elif obs:
        net_perm = obs[-1]["life_point"] - obs[0]["life_point"]
        net_temp = obs[-1]["temp_life_point"] - obs[0]["temp_life_point"]
        for prev, curr in zip(obs, obs[1:]):
            dl = curr["life_point"] - prev["life_point"]
            dt = curr["temp_life_point"] - prev["temp_life_point"]
            if dl == 0 and dt == 0:
                continue
            if dl < 0:
                permanent_loss += -dl
            elif dl > 0:
                recovered_perm += dl
            if dt < 0:
                temp_loss += -dt
            elif dt > 0:
                recovered_temp += dt
            same_window_exits = [
                {
                    "frame": int(e.get("frame") or 0),
                    "instance_uid": e.get("instance_uid"),
                    "id": e.get("id"),
                }
                for e in leak_events
                if prev["frame"] <= int(e.get("frame") or 0) <= curr["frame"]
            ]
            loss_events.append(
                {
                    "source": "snapshot_diff",
                    "frame": curr["frame"],
                    "frame_from": prev["frame"],
                    "before_life": prev["life_point"],
                    "after_life": curr["life_point"],
                    "before_temp": prev["temp_life_point"],
                    "after_temp": curr["temp_life_point"],
                    "delta_life": dl,
                    "delta_temp": dt,
                    "same_frame_exited_enemies": same_window_exits,
                }
            )
    elif integrity["status"] == "complete":
        # Complete report without life changes or snapshots defaults to no observed net delta.
        net_perm = 0
        net_temp = 0

    no_loss_exit_count = 0
    unverified_exit = False
    life_change_frames = {
        int(e.get("frame") or 0): e
        for e in native_life_events
        if int(e.get("delta_life") or 0) < 0 or int(e.get("delta_temp") or 0) < 0
    }
    for ev in leak_events:
        classification = _classify_enemy_exit(
            ev, obs, native_life_events, life_change_frames, integrity
        )
        if classification == "no_loss_exit":
            no_loss_exit_count += 1
        elif classification == "unverified_exit":
            unverified_exit = True

    if integrity["status"] != "complete":
        zero_loss_satisfied = None
    elif not has_life_timeline and leak_events:
        zero_loss_satisfied = None
    elif unverified_exit:
        zero_loss_satisfied = None
    elif permanent_loss > 0:
        zero_loss_satisfied = False
    elif not allow_temp_loss and temp_loss > 0:
        zero_loss_satisfied = False
    else:
        zero_loss_satisfied = True

    return {
        "permanent_loss_total": permanent_loss
        if has_life_timeline or integrity["status"] == "complete"
        else None,
        "temp_loss_total": temp_loss
        if has_life_timeline or integrity["status"] == "complete"
        else None,
        "net_permanent_change": net_perm,
        "net_temp_change": net_temp,
        "recovered_permanent_total": recovered_perm
        if has_life_timeline or integrity["status"] == "complete"
        else None,
        "recovered_temp_total": recovered_temp
        if has_life_timeline or integrity["status"] == "complete"
        else None,
        "no_loss_exit_count": no_loss_exit_count,
        "zero_loss_satisfied": zero_loss_satisfied,
        "zero_loss_policy": policy,
        "events": loss_events,
    }


def _in_missing_ranges(frame: int, integrity: dict) -> bool:
    for pair in integrity.get("missing_ranges") or ():
        if len(pair) == 2 and pair[0] <= frame <= pair[1]:
            return True
    return False


def _classify_enemy_exit(ev, obs, native_life_events, life_change_frames, integrity):
    """Classify a single enemy_leaked event as no_loss_exit, loss_exit or unverified_exit."""
    frame = int(ev.get("frame") or 0)
    uid = ev.get("instance_uid")
    if ev.get("no_life_loss") is True:
        return "no_loss_exit"
    if native_life_events:
        # 1. Prefer exact attribution via same_frame_exited_enemies on any loss event.
        for change in life_change_frames.values():
            exited = change.get("same_frame_exited_enemies") or ()
            if uid is not None and any(
                item.get("instance_uid") == uid for item in exited
            ):
                return "loss_exit"
        # 2. Match same frame or +1 tick (e.g. exit hook recorded right before next AfterTick).
        for probe in (frame, frame + 1):
            change = life_change_frames.get(probe)
            if change is None:
                continue
            exited = change.get("same_frame_exited_enemies") or ()
            if (
                not exited
                or uid is None
                or any(item.get("instance_uid") == uid for item in exited)
            ):
                return "loss_exit"
        # 3. On incomplete reports, do not assert no_loss_exit if the frame lacks later life observation.
        if integrity["status"] != "complete":
            if _in_missing_ranges(frame, integrity):
                return "unverified_exit"
            latest_life_frame = max(
                [
                    *(int(e.get("frame") or 0) for e in native_life_events),
                    *(row["frame"] for row in obs),
                ],
                default=-1,
            )
            if frame >= latest_life_frame:
                return "unverified_exit"
        return "no_loss_exit"
    # Native v2 exit may embed life_point_before / life_point_after on the event itself.
    if (
        ev.get("life_point_before") is not None
        and ev.get("life_point_after") is not None
    ):
        temp_before = int(ev.get("temp_life_point_before") or 0)
        temp_after = int(ev.get("temp_life_point_after") or 0)
        if (
            int(ev["life_point_after"]) >= int(ev["life_point_before"])
            and temp_after >= temp_before
        ):
            return "no_loss_exit"
        return "loss_exit"
    # v1 fallback: compare adjacent life observations bracketing the exit frame.
    before = next((row for row in reversed(obs) if row["frame"] <= frame), None)
    after = next((row for row in obs if row["frame"] > frame), None)
    if before is not None and after is not None:
        if (
            after["life_point"] < before["life_point"]
            or after["temp_life_point"] < before["temp_life_point"]
        ):
            return "loss_exit"
        return "no_loss_exit"
    if integrity["status"] == "complete" and obs:
        # Complete report ended without a life drop after this exit.
        return "no_loss_exit"
    return "unverified_exit"


def _build_unit_meta(report: dict) -> dict[int, dict]:
    """Collect (kind, owner_uid, card_uid) from events and snapshots for v1/v2 compatibility."""
    meta: dict[int, dict] = {}
    for ev in report.get("events") or ():
        uid = ev.get("instance_uid")
        if uid is None:
            continue
        uid = int(uid)
        entry = meta.setdefault(uid, {})
        for key in ("kind", "owner_uid", "card_uid", "owner_card_uid", "id"):
            if key == "kind":
                val = ev.get("unit_kind")
                if val is not None:
                    entry.setdefault("unit_kind", val)
            elif ev.get(key) is not None:
                entry.setdefault(key, ev[key])
    for snap in report.get("snapshots") or ():
        for char in (snap.get("state") or {}).get("characters") or ():
            uid = char.get("instance_uid")
            if uid is None:
                continue
            uid = int(uid)
            entry = meta.setdefault(uid, {})
            if char.get("kind") is not None:
                entry["unit_kind"] = char["kind"]
            for key in ("owner_uid", "card_uid", "owner_card_uid", "id"):
                if char.get(key) is not None:
                    entry.setdefault(key, char[key])
    return meta


def _infer_unit_kind(unit_id: str, meta_entry: dict) -> str:
    kind = meta_entry.get("unit_kind")
    if kind in ("operator", "token", "trap"):
        return kind
    if unit_id.startswith("token_"):
        return "token"
    if unit_id.startswith("trap_"):
        return "trap"
    if unit_id.startswith("char_"):
        return "operator"
    return "unknown"


def _classify_departure_event(
    *,
    unit_id: str,
    uid: int,
    frame: int,
    end_kind: str,
    finish_reason,
    by_script: bool,
    meta_entry: dict,
    deployed_by_id: dict[str, list[tuple[int, int]]],
) -> tuple[str, bool]:
    """Return (category, is_normal_to_collapse)."""
    unit_kind = _infer_unit_kind(unit_id, meta_entry)
    same_id_redeploy = any(
        other_uid != uid and abs(dep_frame - frame) <= 2
        for dep_frame, other_uid in deployed_by_id.get(unit_id, ())
    )
    if (
        end_kind == "unit_removed"
        and (finish_reason == 11 or same_id_redeploy)
        and not (unit_kind in ("token", "trap") and finish_reason == 5)
    ):
        if same_id_redeploy:
            return "form_switch_or_reborn", True
        if unit_kind in ("token", "trap"):
            return "token_or_trap_removed", True
        return "unknown", False
    if unit_kind in ("token", "trap"):
        # Natural expiration/destruction or explicit withdraw/form-switch can collapse;
        # unexpected merge/replacement removals (e.g. finish_reason=5) stay visible.
        is_normal = (
            by_script
            or end_kind == "unit_died"
            or (end_kind == "unit_removed" and finish_reason in (6, 11))
        )
        return "token_or_trap_removed", is_normal
    if by_script or (end_kind == "unit_withdrawn" and finish_reason in (4, None)):
        return "operator_withdrawn", True
    if unit_kind == "operator" and end_kind == "unit_died":
        return "operator_died", False
    if end_kind == "unit_died":
        return "unknown", False
    return "unknown", False


def classify_departures(report: dict, names: dict | None = None) -> dict:
    """Count departures across semantic categories."""
    summary = {key: 0 for key in _DEPARTURE_CATEGORIES}
    analysis = _analyze_core(report, names=names)
    for row in analysis["unit_lifecycle"]:
        cat = row.get("departure_category")
        if cat in summary:
            summary[cat] += 1
    return summary


def _analyze_core(report: dict, names: dict | None = None) -> dict:
    names = names or {}
    events = report.get("events") or ()
    axis = report.get("executed_axis") or ()
    integrity = evaluate_integrity(report)
    unit_meta = _build_unit_meta(report)
    obs = _life_points_by_frame(report)
    native_life_events = [e for e in events if e.get("kind") == "life_point_changed"]
    life_change_frames = {
        int(e.get("frame") or 0): e
        for e in native_life_events
        if int(e.get("delta_life") or 0) < 0 or int(e.get("delta_temp") or 0) < 0
    }

    withdraw_frames: dict[int, list[int]] = {}
    for act in axis:
        if act.get("kind") == "withdraw" and act.get("instance_uid"):
            withdraw_frames.setdefault(int(act["instance_uid"]), []).append(
                int(act["frame"])
            )

    deployed_by_id: dict[str, list[tuple[int, int]]] = {}
    for ev in events:
        if ev.get("kind") == "unit_deployed" and ev.get("instance_uid") is not None:
            deployed_by_id.setdefault(ev.get("id") or "", []).append(
                (int(ev.get("frame") or 0), int(ev["instance_uid"]))
            )

    def _matched_script_withdraw(uid: int, frame: int) -> bool:
        return any(abs(frame - f) <= 2 for f in withdraw_frames.get(uid, ()))

    def _nearby_action(frame: int) -> dict | None:
        best = None
        for act in axis:
            af = int(act["frame"])
            if frame - 15 <= af <= frame:
                best = act
        if best is None:
            return None
        return {
            "frame": best["frame"],
            "kind": best["kind"],
            "target_id": best["target_id"],
            "instance_uid": best.get("instance_uid"),
            "reason": best.get("reason") or "",
        }

    lifecycle_by_uid: dict[int, dict] = {}
    lifecycle: list[dict] = []
    anomalies: list[dict] = []
    departure_summary = {key: 0 for key in _DEPARTURE_CATEGORIES}

    for event in events:
        kind = event.get("kind")
        frame = int(event.get("frame") or 0)
        if kind == "unit_deployed":
            uid = int(event["instance_uid"])
            unit_id = event["id"]
            if uid not in lifecycle_by_uid:
                meta = unit_meta.get(uid, {})
                row = {
                    "instance_uid": uid,
                    "id": unit_id,
                    "name": names.get(unit_id, unit_id),
                    "unit_kind": _infer_unit_kind(unit_id, meta),
                    "owner_uid": meta.get("owner_uid"),
                    "card_uid": meta.get("card_uid"),
                    "deployed_frame": frame,
                    "ended_frame": None,
                    "end_kind": None,
                    "finish_reason": None,
                    "departure_category": None,
                    "by_script": False,
                    "survived": True,
                }
                lifecycle_by_uid[uid] = row
                lifecycle.append(row)
        elif kind in ("unit_withdrawn", "unit_removed", "unit_died"):
            uid = int(event["instance_uid"])
            unit_id = event["id"]
            reason = event.get("finish_reason")
            meta = unit_meta.get(uid, {})
            by_script = (
                kind == "unit_withdrawn"
                and reason in (4, None)
                and _matched_script_withdraw(uid, frame)
            )
            category, is_normal = _classify_departure_event(
                unit_id=unit_id,
                uid=uid,
                frame=frame,
                end_kind=kind,
                finish_reason=reason,
                by_script=by_script,
                meta_entry=meta,
                deployed_by_id=deployed_by_id,
            )
            departure_summary[category] += 1
            row = lifecycle_by_uid.get(uid)
            if row is None:
                row = {
                    "instance_uid": uid,
                    "id": unit_id,
                    "name": names.get(unit_id, unit_id),
                    "unit_kind": _infer_unit_kind(unit_id, meta),
                    "owner_uid": meta.get("owner_uid"),
                    "card_uid": meta.get("card_uid"),
                    "deployed_frame": None,
                    "ended_frame": frame,
                    "end_kind": kind,
                    "finish_reason": reason,
                    "departure_category": category,
                    "by_script": by_script,
                    "survived": False,
                }
                lifecycle_by_uid[uid] = row
                lifecycle.append(row)
            else:
                row["ended_frame"] = frame
                row["end_kind"] = kind
                row["finish_reason"] = reason
                row["departure_category"] = category
                row["by_script"] = by_script
                row["survived"] = False
            if not by_script:
                anomalies.append(
                    {
                        "frame": frame,
                        "kind": "unscripted_unit_departure",
                        "instance_uid": uid,
                        "id": unit_id,
                        "name": names.get(unit_id, unit_id),
                        "end_kind": kind,
                        "finish_reason": reason,
                        "unit_kind": _infer_unit_kind(unit_id, meta),
                        "owner_uid": meta.get("owner_uid"),
                        "category": category,
                        "normal": is_normal,
                        "nearby_script_action": _nearby_action(frame),
                    }
                )
        elif kind == "assertion_failed":
            anomalies.append(
                {
                    "frame": frame,
                    "kind": "assertion_failed",
                    "message": event.get("message") or "",
                    "category": "assertion_failed",
                    "normal": False,
                }
            )
        elif kind == "enemy_leaked":
            loss_cls = _classify_enemy_exit(
                event, obs, native_life_events, life_change_frames, integrity
            )
            anomalies.append(
                {
                    "frame": frame,
                    "kind": "enemy_leaked",
                    "instance_uid": event.get("instance_uid"),
                    "id": event.get("id"),
                    "hp": event.get("hp"),
                    "category": loss_cls,
                    "normal": loss_cls == "no_loss_exit",
                }
            )

    diag = report.get("failure_diagnosis") or {}
    for err in diag.get("action_errors") or ():
        anomalies.append(
            {
                "frame": int(err.get("frame") or 0),
                "kind": "action_error",
                "action_kind": err.get("kind"),
                "code": err.get("code"),
                "message": err.get("message") or "",
                "category": "action_error",
                "normal": False,
            }
        )

    if report.get("script_error"):
        anomalies.append(
            {
                "kind": "script_error",
                "category": "script_error",
                "normal": False,
                **report["script_error"],
            }
        )
    anomalies.sort(key=lambda item: item["frame"])
    return {
        "unit_lifecycle": lifecycle,
        "anomalies": anomalies,
        "progress": _progress(report, anomalies, unit_meta),
        "integrity": integrity,
        "departure_summary": departure_summary,
    }


def analyze_lua_report(
    report: dict,
    names: dict | None = None,
    *,
    allow_temp_loss: bool = False,
) -> dict:
    """Compute per-unit lifecycle, anomalies, integrity, goal losses and departure stats."""
    core = _analyze_core(report, names=names)
    goal_losses = analyze_goal_losses(
        report,
        integrity=core["integrity"],
        allow_temp_loss=allow_temp_loss,
    )
    return {
        **core,
        "goal_losses": goal_losses,
    }


def _incidents(report, kind):
    events = [e for e in report.get("events", ()) if e.get("kind") == kind]
    key = "died_units" if kind == "unit_died" else "leaked_enemies"
    return events or (report.get("failure_diagnosis") or {}).get(key, [])


def _pick(row, *keys):
    return {key: row[key] for key in keys if key in row}


def action_metrics(actions, meta=None):
    meta = meta or {}
    counts = {"operator": 0, "token": 0, "trap": 0, "unknown": 0}
    frames = []
    for action in actions:
        kind = _infer_unit_kind(
            action.get("target_id") or "", meta.get(action.get("instance_uid"), {})
        )
        counts[kind] += 1
        frames.append(action["frame"])
    frames.sort()
    left = peak = 0
    for right, frame in enumerate(frames):
        while frame - frames[left] >= 300:
            left += 1
        peak = max(peak, right - left + 1)
    return {
        "operator_action_count": counts["operator"],
        "token_action_count": counts["token"] + counts["trap"],
        "peak_actions_10s": peak,
    }


def _progress(report, anomalies, meta):
    leaks = _incidents(report, "enemy_leaked")
    deaths = _incidents(report, "unit_died")
    diagnosis = report.get("failure_diagnosis") or {}
    death_kinds = [
        _infer_unit_kind(e.get("id") or "", meta.get(e.get("instance_uid"), {}))
        for e in deaths
    ]
    significant = [a for a in anomalies if not a.get("normal")]
    first_candidates = significant
    if not report.get("events"):
        first_candidates = [*significant, *leaks, *deaths]
    result = {
        "outcome": report.get("outcome"),
        "duration_frames": report.get("duration_frames", 0),
        **action_metrics(report.get("executed_axis", []), meta),
        "loss_exit_count": sum(a.get("category") == "loss_exit" for a in anomalies),
        "no_loss_exit_count": sum(
            a.get("category") == "no_loss_exit" for a in anomalies
        ),
        "operator_death_count": death_kinds.count("operator"),
        "token_death_count": sum(k in ("token", "trap") for k in death_kinds),
        "leaked_count": len(leaks),
        "leaked_total_hp": sum(row.get("hp") or 0 for row in leaks),
        "died_unit_count": len(deaths),
        "action_error_count": len(diagnosis.get("action_errors", [])),
        "assertion_failed_count": sum(
            a["kind"] == "assertion_failed" for a in anomalies
        ),
        "action_count": len(report.get("executed_axis", [])),
        "first_anomaly_frame": min(
            (a["frame"] for a in first_candidates if a.get("frame") is not None),
            default=None,
        ),
    }
    if "combat_stats" in report:
        units = [u for u in report["combat_stats"] if u["friendly"]]
        for key in ("damage_dealt", "damage_taken"):
            result[key] = sum(u[key]["total"] for u in units)
        result["healing_done"] = sum(u["healing_done"] for u in units)
        if result["damage_dealt"]:
            best = max(units, key=lambda u: u["damage_dealt"]["total"])
            result["top_damage_unit"] = {
                **_pick(best, "id", "instance_uid"),
                "damage": best["damage_dealt"]["total"],
                "share": round(
                    best["damage_dealt"]["total"] / result["damage_dealt"], 4
                ),
            }
    return result


def progress(report):
    return analyze_lua_report(report)["progress"]


def _snapshot(snap):
    state = snap["state"]
    return {
        **_pick(snap, "frame", "tag"),
        "sampling_source": "exact_frame",
        **_pick(
            state,
            "life_point",
            "temp_life_point",
            "cost",
            "active_wave",
            "remaining_enemies",
        ),
    }


def _unit(unit):
    return _pick(
        unit,
        "instance_uid",
        "id",
        "kind",
        "owner_uid",
        "row",
        "col",
        "hp",
        "max_hp",
        "skill_state",
        "can_trigger_skill",
    )


def _units(snap):
    state = snap["state"]
    for side in ("characters", "enemies"):
        yield from state.get(side, [])


def _context(snap, side, uid, origin, frame):
    if snap is None:
        return None
    subject = next(
        (u for u in snap["state"].get(side, []) if u["instance_uid"] == uid), None
    )
    center = subject or origin
    result = {**_snapshot(snap), "subject": _unit(subject) if subject else None}
    if snap["frame"] != frame:
        result["sampling_source"] = "nearest_snapshot"
    for team in ("characters", "enemies"):
        nearby = []
        for unit in snap["state"].get(team, []):
            if unit is subject:
                continue
            row = _unit(unit)
            if center:
                for keys in (("world_x", "world_y"), ("row", "col")):
                    if all(u.get(k) is not None for u in (center, unit) for k in keys):
                        row["distance"] = round(
                            dist([center[k] for k in keys], [unit[k] for k in keys]), 2
                        )
                        break
            nearby.append(row)
        result[team] = sorted(nearby, key=lambda u: u.get("distance", float("inf")))[:5]
    return result


def _diagnose(report, event, friendly):
    frame, uid = event["frame"], event["instance_uid"]
    side = "characters" if friendly else "enemies"
    snapshots = sorted(report.get("snapshots", []), key=lambda s: s["frame"])
    before = next((s for s in reversed(snapshots) if s["frame"] < frame), None)
    after = next((s for s in snapshots if s["frame"] > frame), None)
    same = [s for s in snapshots if s["frame"] == frame]
    tags = {"unit_died"} if friendly else {"before_exit", "at_exit", "life_lost"}
    at = next((s for s in same if s.get("tag") in tags), next(iter(same), None))
    origin = next(
        (
            u
            for snap in (at, before)
            if snap
            for u in snap["state"].get(side, [])
            if u["instance_uid"] == uid
        ),
        None,
    )
    return {
        "event": event,
        "before": _context(before, side, uid, origin, frame),
        "at": _context(at, side, uid, origin, frame),
        "after": _context(after, side, uid, origin, frame),
        "actions": [
            a for a in report.get("executed_axis", []) if abs(a["frame"] - frame) <= 90
        ],
        "combat_stats": next(
            (
                u
                for u in report.get("combat_stats", [])
                if u["instance_uid"] == uid and u["friendly"] == friendly
            ),
            None,
        ),
    }


def _sample(snaps, frame):
    snap = min(snaps, key=lambda s: (abs(s["frame"] - frame), s["frame"]), default=None)
    if snap is None:
        return {"sampling_source": "unavailable", "requested_frame": frame}
    result = {**_snapshot(snap), "requested_frame": frame}
    if snap["frame"] != frame:
        result["sampling_source"] = "nearest_snapshot"
    return result


def _totals(units, team, names):
    result = {
        key: sum(u.get(key, 0) for u in units)
        for key in (
            "healing_done",
            "kills",
            "skill_activation_count",
            "skill_active_frames",
        )
    }
    for key in ("damage_dealt", "damage_taken"):
        damage = {
            kind: sum(u[key].get(kind, 0) for u in units)
            for kind in ("physical", "arts", "true", "elemental", "unknown", "total")
        }
        damage["share"] = round(damage["total"] / team[key], 4) if team[key] else 0
        result[key] = damage
    targets = {}
    for unit in units:
        for hit in unit.get("damage_by_target", []):
            key = hit["id"]
            targets[key] = targets.get(key, 0) + hit["amount"]
    result["top_targets"] = [
        {"id": key, "name": names.get(key, key), "amount": amount}
        for key, amount in sorted(targets.items(), key=lambda item: -item[1])[:3]
    ]
    return result


def summarize_roster_roles(report, lifecycle, names=None, anomalies=None):
    """Group observed instances by operator and resolve summons through their owners."""
    names = names or {}
    if anomalies is None:
        anomalies = _analyze_core(report)["anomalies"]
    friendly = {
        u["instance_uid"]: u for u in report.get("combat_stats", []) if u["friendly"]
    }
    team = {
        key: sum(u[key]["total"] for u in friendly.values())
        for key in ("damage_dealt", "damage_taken")
    }
    instances = {u["instance_uid"]: u for u in lifecycle}
    for uid, unit in friendly.items():
        instances.setdefault(
            uid,
            {
                "id": unit["id"],
                "instance_uid": uid,
                "unit_kind": _infer_unit_kind(unit["id"], {}),
            },
        )
    operators = {}
    tokens = {}
    for uid, unit in instances.items():
        key = unit["id"]
        stats = friendly.get(uid)
        summoned = unit["unit_kind"] in ("token", "trap")
        owner = unit
        if summoned:
            token = tokens.setdefault(
                key,
                {
                    "id": key,
                    "name": names.get(key, key),
                    "count": 0,
                    "survived": 0,
                    "damage_taken": 0,
                },
            )
            token["count"] += 1
            token["survived"] += int(unit.get("survived", False))
            if stats:
                token["damage_taken"] += stats["damage_taken"]["total"]
            seen = set()
            while (
                owner
                and owner["unit_kind"] in ("token", "trap")
                and owner["instance_uid"] not in seen
            ):
                seen.add(owner["instance_uid"])
                owner = instances.get(owner.get("owner_uid"))
        if not owner or owner["unit_kind"] != "operator":
            continue
        key = owner["id"]
        role = operators.setdefault(
            key,
            {
                "id": key,
                "name": names.get(key, owner.get("name", key)),
                "body": [],
                "tokens": [],
                "deaths": [],
            },
        )
        if stats:
            role["tokens" if summoned else "body"].append(stats)
        if not summoned and unit.get("end_kind") == "unit_died":
            frame = unit["ended_frame"]
            hit = next(
                (
                    h
                    for h in reversed((stats or {}).get("recent_hits", []))
                    if h["frame"] == frame
                ),
                None,
            )
            death = {"frame": frame, "instance_uid": uid}
            if hit:
                death.update(
                    hit,
                    source_name=names.get(hit.get("source_id"), hit.get("source_id")),
                )
            role["deaths"].append(death)
    for role in operators.values():
        role["total"] = role["body"] + role["tokens"]
        for key in ("body", "tokens", "total"):
            role[key] = _totals(role[key], team, names)

    enemies = {}

    def enemy(unit):
        key = unit["id"]
        row = enemies.setdefault(
            key,
            {
                "id": key,
                "name": names.get(key, key),
                "uids": set(),
                "damage_taken": 0,
                "damage_dealt": 0,
                "kills": 0,
                "loss_exit_count": 0,
                "no_loss_exit_count": 0,
            },
        )
        if unit.get("instance_uid") is not None:
            row["uids"].add(unit["instance_uid"])
        return row

    for unit in report.get("combat_stats", []):
        if not unit["friendly"]:
            row = enemy(unit)
            for key in ("damage_taken", "damage_dealt"):
                row[key] += unit[key]["total"]
            row["kills"] += unit.get("kills", 0)
    for event in report.get("events", []):
        if event.get("kind") in ("enemy_spawned", "enemy_died") and event.get("id"):
            enemy(event)
    for event in anomalies:
        if event.get("kind") == "enemy_leaked":
            row = enemy(event)
            if event["category"] in ("loss_exit", "no_loss_exit"):
                row[event["category"] + "_count"] += 1
    for row in enemies.values():
        row["count"] = len(row.pop("uids"))
    return {
        "roster_roles": list(operators.values()),
        "token_summary": list(tokens.values()),
        "enemy_summary": sorted(enemies.values(), key=lambda e: -e["damage_dealt"]),
    }


def inspect_report(
    report,
    focus="summary",
    *,
    names=None,
    include_normal=False,
    fields=None,
    limit=None,
    offset=0,
):
    if offset < 0 or (limit is not None and limit < 1):
        raise ValueError("offset 必须非负，limit 必须为正数")
    data = _inspect(report, focus, include_normal, names)
    if fields is not None:
        keys = [k.strip() for k in fields.split(",")]
        if any(k not in data for k in keys):
            raise ValueError("可选字段为 " + ", ".join(data))
        data = {k: data[k] for k in keys}
    if limit is not None or offset:
        totals = {}
        for key, rows in data.items():
            if isinstance(rows, list) and key not in (
                "requested_range",
                "available_range",
                "missing_ranges",
            ):
                totals[key] = len(rows)
                data[key] = rows[offset : None if limit is None else offset + limit]
        data["pagination"] = {"offset": offset, "limit": limit, "totals": totals}
    return data


def _inspect(report, focus, include_normal, names):
    if focus == "summary":
        names = {
            **{
                u["id"]: u["name"]
                for u in report.get("unit_lifecycle", [])
                if u.get("name")
            },
            **(names or {}),
        }
        analysis = analyze_lua_report(report, names=names)
        integrity = analysis["integrity"]
        frames = analysis["progress"]["duration_frames"]
        count = analysis["progress"]["action_count"]
        apm = (
            round(1800 * count / frames, 2)
            if frames and integrity["status"] == "complete"
            else None
        )
        all_anomalies = analysis["anomalies"]
        visible_anomalies = (
            all_anomalies
            if include_normal
            else [row for row in all_anomalies if not row.get("normal")]
        )
        collapsed = len(all_anomalies) - len(visible_anomalies)
        return {
            **analysis,
            **summarize_roster_roles(
                report, analysis["unit_lifecycle"], names, analysis["anomalies"]
            ),
            "anomalies": visible_anomalies,
            "normal_collapsed_count": collapsed,
            "total_anomaly_count": len(all_anomalies),
            **_pick(
                report,
                "aborted",
                "terminal_summary",
                "recorder_diagnostics",
                "experiment_id",
            ),
            "unit_lifecycle": analysis["unit_lifecycle"]
            or report.get("unit_lifecycle", []),
            "pending_coroutines": (report.get("failure_diagnosis") or {}).get(
                "pending_coroutines", []
            ),
            "actions_per_minute": apm,
        }
    if focus in ("death", "leak"):
        kind = "unit_died" if focus == "death" else "enemy_leaked"
        return {
            "incidents": [
                _diagnose(report, event, focus == "death")
                for event in _incidents(report, kind)
            ]
        }
    events, actions, snaps = (
        report.get("events", []),
        report.get("executed_axis", []),
        report.get("snapshots", []),
    )
    if focus.startswith("unit:") and focus[5:]:
        key = focus[5:]

        def matches(row):
            return key in (
                row.get("id"),
                row.get("target_id"),
                str(row.get("instance_uid", "")),
            )

        return {
            "unit_lifecycle": [
                u for u in analyze_lua_report(report)["unit_lifecycle"] if matches(u)
            ],
            "combat_stats": [u for u in report.get("combat_stats", []) if matches(u)],
            "attack_trace": [u for u in report.get("attack_trace", []) if matches(u)],
            "events": [e for e in events if matches(e)],
            "actions": [a for a in actions if matches(a)],
            "snapshots": [
                {**_snapshot(s), **_unit(u)}
                for s in snaps
                for u in _units(s)
                if matches(u)
            ],
        }
    integrity = evaluate_integrity(report)
    changes = analyze_goal_losses(report, integrity=integrity)["events"]
    if focus == "life":
        return {
            "integrity": integrity,
            "life": [
                {
                    **change,
                    "state": _sample(snaps, change["frame"]),
                    "actions": [
                        a
                        for a in actions
                        if change.get("frame_from", change["frame"]) - 90
                        <= a["frame"]
                        <= change["frame"]
                    ],
                    "events": [
                        e
                        for e in events
                        if change.get("frame_from", change["frame"]) - 90
                        <= e["frame"]
                        <= change["frame"]
                    ],
                }
                for change in changes
            ],
        }
    metadata = {}
    if focus == "timeline":
        start, end = 0, float("inf")
    elif match := re.fullmatch(r"(window|seconds):(\d+)-(\d+)", focus):
        factor = 30 if match[1] == "seconds" else 1
        start, end = int(match[2]) * factor, int(match[3]) * factor
        if start > end:
            raise ValueError("起始帧必须小于或等于结束帧")
        observed = [
            integrity[k]
            for k in (
                "last_snapshot_frame",
                "last_regular_event_frame",
                "battle_end_frame",
            )
        ]
        observed.append(
            (report.get("recorder_diagnostics") or {}).get("last_tick_frame")
        )
        ceiling = max((f for f in observed if f is not None), default=-1)
        missing = [
            [max(start, a), min(end, b)]
            for a, b in integrity["missing_ranges"]
            if a <= end and b >= start
        ]
        if end > ceiling:
            gap = [max(start, ceiling + 1), end]
            if missing and gap[0] <= missing[-1][1] + 1:
                missing[-1][1] = end
            else:
                missing.append(gap)
        metadata = {
            "requested_range": [start, end],
            "available_range": [start, min(end, ceiling)] if start <= ceiling else None,
            "missing_ranges": missing,
            "integrity": integrity,
            "start_state": _sample(snaps, start),
            "end_state": _sample(snaps, end),
        }
    else:
        raise ValueError(
            "请选择 summary、death、leak、life、timeline、unit:标识、seconds:起止秒数或 window:起始帧-结束帧"
        )
    return {
        **metadata,
        "attack_trace": [
            e for e in report.get("attack_trace", []) if start <= e["frame"] <= end
        ],
        "life": [e for e in changes if start <= e["frame"] <= end],
        "events": [e for e in events if start <= e["frame"] <= end],
        "actions": [a for a in actions if start <= a["frame"] <= end],
        "snapshots": [_snapshot(s) for s in snaps if start <= s["frame"] <= end],
    }


def _divergence(a, b):
    # Runtime UIDs can shift across runs. Compare commands and coordinates.
    keys = ("frame", "phase", "kind", "target_id", "row", "col", "direction", "extra")
    for left, right in zip_longest(a, b):
        if left is None or right is None or _pick(left, *keys) != _pick(right, *keys):
            return {
                "frame": min(row["frame"] for row in (left, right) if row),
                "a": left,
                "b": right,
            }
    return None


def _by_id(report, lifecycle):
    units = {}
    for u in lifecycle:
        row = units.setdefault(u["id"], {"instances": 0, "survived": 0})
        row["instances"] += 1
        row["survived"] += int(u["survived"])
    for u in report.get("combat_stats", []):
        if u["friendly"]:
            row = units.setdefault(u["id"], {})
            for field in ("damage_dealt", "damage_taken"):
                row[field] = row.get(field, 0) + u[field]["total"]
    return units


def _direction(a, b):
    if a["outcome"] != b["outcome"]:
        if b["outcome"] == "win":
            return "improved"
        if a["outcome"] == "win":
            return "regressed"
        return "mixed"
    signs = set()
    for field in (
        "loss_exit_count",
        "operator_death_count",
        "action_error_count",
        "assertion_failed_count",
        "action_count",
        "first_anomaly_frame",
    ):
        left, right = a[field], b[field]
        if left == right:
            continue
        if field == "first_anomaly_frame":
            better = right is None or (left is not None and right > left)
        else:
            better = right < left
        signs.add("improved" if better else "regressed")
    return signs.pop() if len(signs) == 1 else "mixed"


def diff_reports(a, b):
    left, right = inspect_report(a), inspect_report(b)
    first, second = left["progress"], right["progress"]
    before, after = (
        _by_id(a, left["unit_lifecycle"]),
        _by_id(b, right["unit_lifecycle"]),
    )
    return {
        "direction": _direction(first, second),
        "a": first,
        "b": second,
        "integrity": {"a": left["integrity"], "b": right["integrity"]},
        "delta": {
            k: second[k] - v
            for k, v in first.items()
            if isinstance(v, (int, float)) and isinstance(second.get(k), (int, float))
        },
        "first_divergence": _divergence(
            a.get("executed_axis", []), b.get("executed_axis", [])
        ),
        "unit_changes": [
            {"id": key, "a": before.get(key), "b": after.get(key)}
            for key in sorted(before.keys() | after.keys())
            if before.get(key) != after.get(key)
        ],
    }
