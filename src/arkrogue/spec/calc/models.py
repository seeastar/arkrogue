"""Continuous-time estimates. Frame numbers round up to the next usable frame."""

from math import ceil, floor, isfinite


def _frame(seconds):
    return ceil(seconds * 30 - 1e-9)


def attack_interval(
    base_attack_time, attack_speed=100.0, *, interval_add=0.0, aspd_add=0.0
):
    return max(
        0.067,
        (base_attack_time + interval_add) * 100 / max(10, attack_speed + aspd_add),
    )


def hit_damage(
    atk,
    *,
    damage_type="physical",
    target_def=0.0,
    target_res=0.0,
    atk_add=0.0,
    flat_atk=0.0,
    atk_scale=1.0,
    def_ignore=0.0,
    def_ignore_pct=0.0,
    res_ignore=0.0,
    res_ignore_pct=0.0,
    fragil=1.0,
    dmg_taken_mul=1.0,
):
    """Fractional bonuses and penetration. Apply flat ignore before percentage."""
    power = (atk * (1 + atk_add) + flat_atk) * atk_scale
    if damage_type == "physical":
        damage = power - max(0, target_def - def_ignore) * (1 - def_ignore_pct)
    elif damage_type in ("arts", "magic"):
        resistance = max(0, target_res - res_ignore) * (1 - res_ignore_pct)
        damage = power * (1 - resistance / 100)
    elif damage_type == "true":
        damage = power
    else:
        raise ValueError("unknown damage_type")
    return max(power * 0.05, damage) * fragil * dmg_taken_mul


def dps_summary(
    atk,
    base_attack_time,
    *,
    hits=1,
    window=None,
    target_hp=None,
    attack_speed=100,
    interval_add=0,
    aspd_add=0,
    **damage,
):
    """First hit after one full interval. All hits of an attack land together."""
    if not isinstance(hits, int) or hits < 1 or (window is not None and window < 0):
        raise ValueError("invalid hit count or window")
    interval = attack_interval(
        base_attack_time, attack_speed, interval_add=interval_add, aspd_add=aspd_add
    )
    single = hit_damage(atk, **damage)
    total = single * hits
    count = floor(window / interval + 1e-9) if window is not None else None
    return {
        "attack_interval": interval,
        "damage_per_hit": single,
        "damage_per_attack": total,
        "dps": total / interval,
        "attacks": count,
        "total_damage": count * total if count is not None else None,
        "ttk": ceil(target_hp / total) * interval
        if target_hp is not None and total > 0
        else None,
    }


def _rate(sources, field):
    if any(s["interval"] <= 0 or s[field] < 0 for s in sources):
        raise ValueError("expected positive intervals and non-negative amounts")
    return sum(s[field] / s["interval"] for s in sources)


def survival_check(hp, incoming_hits, *, heals=(), duration=None):
    """Average sustained rates with a separate worst-case opening volley."""
    if hp <= 0 or (duration is not None and duration < 0):
        raise ValueError("invalid hp or duration")
    incoming_hits, heals = list(incoming_hits), list(heals)
    incoming = _rate(incoming_hits, "damage_per_hit")
    healing = _rate(heals, "heal_per_hit")
    hits = [s["damage_per_hit"] for s in incoming_hits]
    volley = sum(hits)
    net = incoming - healing
    seconds = 0 if volley >= hp else hp / net if net > 0 else None
    return {
        "max_hit": max(hits, default=0),
        "volley": volley,
        "one_shot": max(hits, default=0) >= hp,
        "lethal_volley": volley >= hp,
        "incoming_dps": incoming,
        "hps": healing,
        "net_dps": net,
        "stable": seconds is None,
        "survive_seconds": seconds,
        "survives": None if duration is None else seconds is None or seconds > duration,
    }


def redeploy_cost(base_cost, deploy_count):
    if deploy_count < 1 or base_cost < 0:
        raise ValueError("expected positive deployment count and non-negative cost")
    return floor(base_cost * (1, 1.5, 2)[min(deploy_count, 3) - 1])


def simulate_cost_timeline(
    initial_cost, cost_increase_time, events, *, max_cost=99, character_limit=None
):
    """Process in input order. Failed actions consume no cost or deployment slots."""
    if cost_increase_time <= 0 or min(initial_cost, max_cost) < 0:
        raise ValueError("invalid cost settings")
    balance = min(initial_cost, max_cost)
    active, counts = {}, {}
    now = 0
    rows = []

    def ticks(t):
        return floor(t / cost_increase_time + 1e-9)

    for event in events:
        kind = event["type"]
        unit = event["id"] if kind in ("deploy", "retreat") else None
        at = event.get("at", now)
        if at < now:
            raise ValueError("events must be chronological")
        balance = min(max_cost, balance + ticks(at) - ticks(now))
        now = at
        row = {"type": kind, "id": unit, "feasible": True}
        if kind == "deploy":
            count = counts.get(unit, 0) + 1
            cost = redeploy_cost(event["cost"], count)
            missing = max(0, cost - balance)
            full = character_limit is not None and len(active) >= character_limit
            if unit in active or full or cost > max_cost:
                row.update(
                    feasible=False,
                    reason="already_deployed"
                    if unit in active
                    else "character_limit"
                    if full
                    else "max_cost",
                )
            elif missing:
                ready = (ticks(now) + ceil(missing)) * cost_increase_time
                if "at" in event:
                    row.update(
                        feasible=False,
                        reason="cost",
                        shortfall=missing,
                        wait_seconds=ready - now,
                        wait_frames=_frame(ready - now),
                    )
                else:
                    now = ready
                    balance = min(max_cost, balance + ceil(missing))
            if row["feasible"]:
                balance -= cost
                active[unit] = cost
                counts[unit] = count
                row["paid"] = cost
        elif kind == "retreat":
            if unit not in active:
                row.update(feasible=False, reason="not_deployed")
            else:
                paid = active.pop(unit)
                refund = event.get("refund", floor(paid / 2))
                row["refund"] = refund
                balance = min(max_cost, balance + refund)
        elif kind == "gain":
            balance = min(max_cost, balance + event["amount"])
        else:
            raise ValueError("unknown cost event")
        row.update(at=now, frame=_frame(now), balance=balance, deployed=len(active))
        rows.append(row)
    return {
        "feasible": all(r["feasible"] for r in rows),
        "events": rows,
        "balance": balance,
    }


def skill_windows(
    deploy_at,
    initial_sp,
    sp_cost,
    duration,
    *,
    sp_type="time",
    sp_rate=1.0,
    attack_interval_sec=None,
    horizon=180.0,
    wave_windows=(),
):
    """Activate on readiness, pause recovery while active. Wave intervals are half-open."""
    result = {"windows": [], "waves": [], "lower_bound": sp_type == "attack"}
    if sp_type in ("taken_damage", "passive"):
        return {**result, "reason": sp_type}
    if sp_type == "attack":
        if not attack_interval_sec or attack_interval_sec <= 0:
            raise ValueError("attack_interval_sec required")
        sp_rate = 1 / attack_interval_sec
    elif sp_type != "time":
        raise ValueError("unknown sp_type")
    if (
        not all(
            isfinite(n)
            for n in (deploy_at, initial_sp, sp_cost, duration, sp_rate, horizon)
        )
        or deploy_at < 0
        or initial_sp < 0
        or sp_rate <= 0
        or sp_cost <= 0
        or horizon < 0
    ):
        raise ValueError("expected positive SP cost and rate, and finite horizon")
    ready = deploy_at + max(0, sp_cost - initial_sp) / sp_rate
    if duration < 0:
        if ready <= horizon:
            result["windows"].append(
                {
                    "ready_at": ready,
                    "ready_frame": _frame(ready),
                    "active_end": None,
                    "active_end_frame": None,
                    "next_ready_at": None,
                    "next_ready_frame": None,
                }
            )
        next_after_horizon = ready
    else:
        while ready <= horizon:
            end = ready + duration
            following = end + sp_cost / sp_rate
            if following <= ready:
                raise ValueError("skill cycle too short")
            result["windows"].append(
                {
                    "ready_at": ready,
                    "ready_frame": _frame(ready),
                    "active_end": end,
                    "active_end_frame": _frame(end),
                    "next_ready_at": following,
                    "next_ready_frame": _frame(following),
                }
            )
            ready = following
        next_after_horizon = ready
    for start, stop in wave_windows:
        if start < 0 or stop < start or stop > horizon:
            raise ValueError("wave outside horizon or reversed")
        ready = next(
            (
                w["ready_at"]
                for w in result["windows"]
                if w["active_end"] is None
                or w["active_end"] > start
                or w["ready_at"] >= start
            ),
            next_after_horizon,
        )
        covered = ready <= start
        wait = max(0, ready - start)
        result["waves"].append(
            {
                "start": start,
                "start_frame": _frame(start),
                "end": stop,
                "end_frame": _frame(stop),
                "active_at_start": covered,
                "overlaps": covered or ready < stop,
                "wait_seconds": wait,
                "wait_frames": _frame(wait),
            }
        )
    return result
