"""Task-facing, offline observations from original and enriched Lua records."""

from collections import defaultdict

from .report_analysis import analyze_lua_report, evaluate_integrity


def _analysis(report):
    if not all(
        k in report for k in ("goal_losses", "anomalies", "progress", "unit_lifecycle")
    ):
        derived = analyze_lua_report(report)
        report = {**derived, **report}
    integrity = evaluate_integrity(report)
    previous = report.get("integrity") or {}
    if previous.get("status") in ("incomplete", "unknown") or previous.get(
        "missing_ranges"
    ):
        integrity = previous
    return {**report, "integrity": integrity}


def _deaths(report):
    seen = set()
    for event in report["anomalies"]:
        if event.get("category") == "operator_died":
            key = (event.get("instance_uid"), event.get("id"), event["frame"])
            if key not in seen:
                seen.add(key)
                yield event


def _lost(event):
    return (event.get("delta_life") or 0) < 0 or (event.get("delta_temp") or 0) < 0


def _life(report, complete):
    timeline = report["goal_losses"]["events"]
    values = {"losses": timeline}
    changes = [
        e for e in report.get("events", ()) if e.get("kind") == "life_point_changed"
    ]
    states = [snap.get("state") or {} for snap in report.get("snapshots", ())]
    if report.get("terminal_summary"):
        states.append(report["terminal_summary"])
    for name, key in (("permanent", "life"), ("temporary", "temp")):
        delta = "delta_" + key
        field = "life_point" if key == "life" else "temp_life_point"
        # The legacy snapshot reader substitutes zero for missing temporary HP.
        # Preserve that distinction when deciding which totals can be reported.
        if changes:
            recorded = all(e.get(delta) is not None for e in changes)
        else:
            recorded = any(state.get(field) is not None for state in states)
            if timeline:
                recorded = recorded and all(
                    state.get(field) is not None
                    for state in states
                    if state.get("life_point") is not None
                )
        supported = (
            complete
            and recorded
            and all(
                e.get(delta) is not None and e.get("frame") is not None
                for e in timeline
            )
        )
        if any(
            e.get("category") == "unverified_exit"
            or (not timeline and e.get("category") == "loss_exit")
            for e in report["anomalies"]
        ):
            supported = False
        values[name + "_loss"] = (
            sum(-e[delta] for e in timeline if e[delta] < 0) if supported else None
        )
        values[name + "_recovered"] = (
            sum(e[delta] for e in timeline if e[delta] > 0) if supported else None
        )
        values["first_" + name + "_loss"] = (
            min((e["frame"] for e in timeline if e[delta] < 0), default=None)
            if supported
            else None
        )
    values["first_loss"] = min(
        (
            x
            for x in (values["first_permanent_loss"], values["first_temporary_loss"])
            if x is not None
        ),
        default=None,
    )
    return values


def facts(report):
    """Retain observed events even if a gap prevents a total or a verdict."""
    report = _analysis(report)
    integrity = report["integrity"]
    complete = integrity["status"] == "complete" and not integrity.get("missing_ranges")
    normal = report.get("outcome") in ("win", "lose")
    win = report["outcome"] == "win" if normal else None
    events_known = complete and isinstance(report.get("events"), list)
    axis_known = complete and isinstance(report.get("executed_axis"), list)
    life = _life(report, events_known)
    deaths = list(_deaths(report))
    anomalies = report["anomalies"]
    exits = [e for e in anomalies if e.get("kind") == "enemy_leaked"]
    errors = [
        e
        for e in anomalies
        if e.get("category") in ("action_error", "assertion_failed", "script_error")
    ]
    # A clean win emits a null diagnosis. A missing field has no such meaning.
    errors_known = events_known and (
        (win and "failure_diagnosis" in report and report["failure_diagnosis"] is None)
        or isinstance(
            (report.get("failure_diagnosis") or {}).get("action_errors"), list
        )
    )
    progress = report["progress"]
    terminal = report.get("terminal_summary") or {}
    strict = None
    if normal and None not in (life["permanent_loss"], life["temporary_loss"]):
        strict = win and life["permanent_loss"] == life["temporary_loss"] == 0
    result = {
        **life,
        "matched": report.get("config_match"),
        "complete": complete,
        "integrity": integrity["status"],
        "missing_ranges": integrity.get("missing_ranges", []),
        "normal": normal,
        "outcome": report.get("outcome"),
        "win": win,
        "strict_zero_loss": strict,
        "aborted": report.get("aborted"),
        "end_frame": next(
            (
                frame
                for frame in (
                    (report.get("aborted") or {}).get("frame"),
                    report.get("battle_end_frame"),
                    report.get("duration_frames"),
                )
                if frame is not None
            ),
            None,
        ),
        "remaining_enemies": terminal.get("remaining_enemies"),
        "deaths": deaths,
        "operator_deaths": len(deaths) if events_known else None,
        "loss_exits": sum(e["category"] == "loss_exit" for e in exits)
        if events_known
        else None,
        "no_loss_exits": sum(e["category"] == "no_loss_exit" for e in exits)
        if events_known
        else None,
        "unverified_exits": sum(e["category"] == "unverified_exit" for e in exits)
        if events_known
        else None,
        "errors": len(errors) if errors_known else None,
        "first_error": errors[0] if errors else None,
        "assertions": progress.get("assertion_failed_count") if events_known else None,
        "actions": progress.get("action_count") if axis_known else None,
        "peak_actions": progress.get("peak_actions_10s") if axis_known else None,
        "operator_actions": progress.get("operator_action_count")
        if axis_known
        else None,
        "token_actions": progress.get("token_action_count") if axis_known else None,
        "damage_dealt": progress.get("damage_dealt") if complete else None,
        "healing_done": progress.get("healing_done") if complete else None,
    }
    result["availability"] = {
        key: "incomplete" if not complete else "not_recorded"
        for key, value in result.items()
        if value is None
    }
    for key in ("permanent_loss", "temporary_loss"):
        if result[key] == 0:
            result["availability"]["first_" + key] = "not_applicable"
    if result["permanent_loss"] == result["temporary_loss"] == 0:
        result["availability"]["first_loss"] = "not_applicable"
    if result["errors"] == 0:
        result["availability"]["first_error"] = "not_applicable"
    if normal:
        result["availability"]["aborted"] = "not_applicable"
    return result


def _samples(report):
    for snap in report.get("snapshots", ()):
        state = snap.get("state") or {}
        for group in ("characters", "enemies", "devices"):
            for unit in state.get(group, ()):
                if (
                    unit.get("finish_reason") != 0
                    or not (unit.get("max_hp") or 0) > 0
                    or unit.get("hp") is None
                ):
                    continue
                yield {
                    "id": unit.get("id"),
                    "instance_uid": unit.get("instance_uid"),
                    "frame": snap["frame"],
                    "hp": unit["hp"],
                    "max_hp": unit["max_hp"],
                    "hp_ratio": unit["hp"] / unit["max_hp"],
                }


def _unit_stats(report, frames, below):
    samples = defaultdict(list)
    for row in _samples(report):
        if frames is None or frames[0] <= row["frame"] <= frames[1]:
            samples[row["instance_uid"]].append(row)
    lifecycle = {row["instance_uid"]: row for row in report["unit_lifecycle"]}
    combat = {row["instance_uid"]: row for row in report.get("combat_stats", ())}
    for uid in sorted(samples.keys() | lifecycle.keys() | combat.keys()):
        record = combat.get(uid, {})
        life = lifecycle.get(uid, {})
        observed = samples[uid]
        lowest = min(observed, key=lambda row: row["hp_ratio"], default={})
        if (
            frames
            and not observed
            and not any(
                frame is not None and frames[0] <= frame <= frames[1]
                for frame in (life.get("deployed_frame"), life.get("ended_frame"))
            )
        ):
            continue
        result = {
            **life,
            "instance_uid": uid,
            "id": record.get("id") or life.get("id") or lowest.get("id"),
            "samples": len(observed),
            "min_observed_hp_ratio": lowest.get("hp_ratio"),
            "min_observed_frame": lowest.get("frame"),
        }
        if below is not None:
            result["first_observed_below"] = min(
                (r["frame"] for r in observed if r["hp_ratio"] < below), default=None
            )
        if not frames:
            for key in (
                "friendly",
                "damage_dealt",
                "damage_taken",
                "healing_done",
                "skill_active_frames",
                "skill_activation_count",
                "damage_taken_by",
            ):
                value = record.get(key)
                result[key] = (
                    value.get("total")
                    if isinstance(value, dict)
                    and key in ("damage_dealt", "damage_taken")
                    else value
                )
        yield result


def _exits(report):
    observed = defaultdict(list)
    for row in _samples(report):
        observed[row["instance_uid"]].append(row)
    for event in report["anomalies"]:
        if event.get("kind") != "enemy_leaked":
            continue
        prior = max(
            (
                r
                for r in observed[event.get("instance_uid")]
                if r["frame"] <= event["frame"]
            ),
            key=lambda row: row["frame"],
            default={},
        )
        maximum = prior.get("max_hp")
        yield {
            **event,
            "max_hp": maximum,
            "max_hp_frame": prior.get("frame"),
            "hp_ratio": event["hp"] / maximum
            if maximum and event.get("hp") is not None
            else None,
        }


def _events(report, event, frames, below):
    if event == "unit":
        return list(_unit_stats(report, frames, below))
    if event == "hp":
        return list(_samples(report))
    if event == "cost":
        return [
            {"frame": s["frame"], "cost": s["state"]["cost"]}
            for s in report.get("snapshots", ())
            if (s.get("state") or {}).get("cost") is not None
        ]
    if event == "exit":
        return list(_exits(report))
    if event == "hit":
        return [
            {**hit, "id": unit.get("id"), "instance_uid": unit.get("instance_uid")}
            for unit in report.get("combat_stats", ())
            for hit in unit.get("recent_hits", ())
        ]
    if event == "trace":
        return report.get("attack_trace", [])
    if event == "death":
        hits = {
            u["instance_uid"]: u.get("recent_hits", ())
            for u in report.get("combat_stats", ())
        }
        return [
            {
                **d,
                "last_observed_hit": max(
                    (
                        h
                        for h in hits.get(d.get("instance_uid"), ())
                        if h["frame"] <= d["frame"]
                    ),
                    key=lambda h: h["frame"],
                    default=None,
                ),
            }
            for d in _deaths(report)
        ]
    if event in ("first-loss", "loss"):
        losses = [e for e in report["goal_losses"]["events"] if _lost(e)]
        if event == "first-loss":
            first = set()
            for key in ("delta_life", "delta_temp"):
                first.add(
                    min(
                        (x["frame"] for x in losses if (x.get(key) or 0) < 0),
                        default=None,
                    )
                )
            return [e for e in losses if e["frame"] in first]
        return losses
    if event == "error":
        return [
            e
            for e in report["anomalies"]
            if e.get("category") in ("action_error", "assertion_failed", "script_error")
        ]
    if event == "action":
        return report.get("executed_axis", [])
    if event == "deploy":
        costs = _events(report, "cost", None, None)
        return [
            {
                **e,
                "cost_before_sample": max(
                    (s for s in costs if s["frame"] < e["frame"]),
                    key=lambda r: r["frame"],
                    default=None,
                ),
                "cost_after_sample": min(
                    (s for s in costs if s["frame"] > e["frame"]),
                    key=lambda r: r["frame"],
                    default=None,
                ),
            }
            for e in report.get("events", ())
            if e["kind"] == "unit_deployed"
        ]
    kinds = {
        "skill": ("skill_started", "skill_ended"),
        "withdraw": ("unit_withdrawn",),
    }
    if event in kinds:
        return [e for e in report.get("events", ()) if e["kind"] in kinds[event]]
    if event != "all":
        raise ValueError(f"未知事件类型 {event}")
    return [
        *(
            e
            for e in report.get("events", ())
            if e["kind"]
            not in (
                "script_action",
                "script_log",
                "unit_died",
                "unit_removed",
                "enemy_leaked",
                "assertion_failed",
            )
        ),
        *report.get("executed_axis", ()),
        *report["anomalies"],
    ]


def query(
    report,
    *,
    event=None,
    frames=None,
    unit=None,
    instance=None,
    limit=20,
    offset=0,
    below=None,
):
    """Read a page of events. Frame bounds are inclusive and refer to logical ticks."""
    if limit <= 0 or offset < 0:
        raise ValueError("查询数量须为正数，偏移量不能为负")
    if frames is not None and not 0 <= frames[0] <= frames[1]:
        raise ValueError("请按起止顺序提供非负帧号")
    if below is not None and not 0 <= below <= 1:
        raise ValueError("生命比例须在 0 到 1 之间")
    report = _analysis(report)
    event = event or (
        "unit" if unit or instance is not None or below is not None else "all"
    )
    if below is not None and event != "unit":
        raise ValueError("--below 只适用于单位统计")

    def matches(row):
        return (unit is None or unit == (row.get("id") or row.get("target_id"))) and (
            instance is None or row.get("instance_uid") == int(instance)
        )

    events = _events(report, event, frames, below)
    rows = [
        row
        for row in events
        if (frames is None or event == "unit" or frames[0] <= row["frame"] <= frames[1])
        and (
            matches(row)
            or any(matches(x) for x in row.get("same_frame_exited_enemies", ()))
        )
    ]
    rows.sort(key=lambda row: row.get("frame", 0))
    page = rows[offset : offset + limit]
    source = {
        "unit": "unit_lifecycle,combat_stats,snapshots",
        "hp": "snapshots",
        "cost": "snapshots",
        "exit": "anomalies,snapshots",
        "death": "anomalies,combat_stats.recent_hits",
        "first-loss": "goal_losses.events",
        "loss": "goal_losses.events",
        "hit": "combat_stats.recent_hits",
        "trace": "attack_trace",
        "error": "anomalies",
        "action": "executed_axis",
        "deploy": "events,snapshots",
        "all": "events,executed_axis,anomalies",
    }.get(event, "events")
    status = "known" if report["integrity"]["status"] == "complete" else "incomplete"
    if not events and (
        not any(key.split(".")[0] in report for key in source.split(","))
        or event in ("hp", "cost")
        or (
            event in ("loss", "first-loss")
            and not any(
                (s.get("state") or {}).get("life_point") is not None
                for s in report.get("snapshots", ())
            )
            and (report.get("terminal_summary") or {}).get("life_point") is None
        )
    ):
        status = "not_recorded"
    if event == "trace" and "attack_trace" in (
        report.get("recorder_diagnostics") or {}
    ).get("truncated_sections", ()):
        status = "incomplete"
    return {
        "schema": "arkrogue-query-v1",
        "event": event,
        "source": source,
        "frames": frames,
        "availability": status,
        "total": len(rows),
        "offset": offset,
        "omitted": len(rows) - len(page),
        "items": page,
    }
