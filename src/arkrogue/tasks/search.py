"""Evaluate evidence before using it to guide a deterministic finite search."""

from itertools import islice
from math import isfinite

from .plan import _Interval


def _observations(rule, facts):
    """Return the metric and the first frame that violated an upper bound."""
    metric = rule["metric"]
    through = rule.get("through_frame")
    value = facts.get(metric)
    if through is None and "unit" not in rule:
        return (value if facts.get("normal") else None), None
    if value is None or (through is None and not facts.get("normal")):
        return None, None
    deaths = metric == "operator_deaths"
    events = facts.get("deaths" if deaths else "losses")
    if events is None:
        return None, None
    total = 0
    failed = None
    for row in sorted(events, key=lambda event: event.get("frame") or 0):
        frame = row.get("frame")
        if frame is None:
            return None, None
        if through is not None and frame > through:
            break
        if deaths:
            if row.get("category") != "operator_died" or (
                "unit" in rule and row.get("id") != rule["unit"]
            ):
                continue
            total += 1
        else:
            field = "delta_life" if metric == "permanent_loss" else "delta_temp"
            delta = row.get(field)
            if delta is None or row.get("source") == "snapshot_diff":
                return None, None
            total += max(0, -delta)
        if "max" in rule and total > rule["max"] and failed is None:
            failed = frame
    end = facts.get("end_frame")
    if through is not None and (end is None or end < through):
        # Cumulative loss and death counts cannot recover. The remaining window
        # is still unknown, even if an upper bound has already failed.
        return None, failed
    return total, failed


def _gap(rule, facts):
    value, failed = _observations(rule, facts)
    if failed is not None and "through_frame" in rule:
        # A failure exactly on the deadline is still a failure, with zero
        # frames of distance. Keep that distinct from meeting the condition.
        return True, rule["through_frame"] - failed
    if value is None or not isfinite(value):
        return None
    delta = value - rule["max"] if "max" in rule else rule["min"] - value
    return delta > 0, max(0, delta)


def _valid(plan, facts):
    if not facts.get("complete") or not facts.get("matched"):
        return False
    if facts.get("normal"):
        return True
    reason = (facts.get("aborted") or {}).get("reason")
    return (
        facts.get("stop_type") != "strategy"
        and plan.cutoff is not None
        and reason
        in (
            f"arkr:cutoff:{plan.cutoff}",
            f"arkr:permanent_loss:{plan.cutoff}",
        )
    )


def evaluate(plan, facts):
    """A known violation takes precedence over an unrelated missing value."""
    if not _valid(plan, facts):
        return None
    gaps = [_gap(rule, facts) for rule in plan.require]
    if any(gap and gap[0] for gap in gaps):
        return False
    return None if None in gaps else True


def rank(plan, group):
    """Rank complete groups by the worst seed for each declared priority."""
    if len(group) != len(plan.seeds) or not all(_valid(plan, f) for f in group):
        return None
    if any("seed" in f for f in group) and {f.get("seed") for f in group} != set(
        plan.seeds
    ):
        return None
    gaps = []
    for rule in plan.require:
        values = [_gap(rule, f) for f in group]
        if None in values:
            return None
        gaps.append(max(values))
    if any(failed for failed, _ in gaps):
        return (sum(failed for failed, _ in gaps), *gaps)
    priorities = []
    for rule in plan.order:
        values = [_observations(rule, f)[0] for f in group]
        if any(v is None or not isfinite(v) for v in values):
            return None
        priorities.append(max(values) if rule["direction"] == "min" else -min(values))
    return (0, *gaps, *priorities)


def instrument(plan, script):
    """Register before user triggers. Observe the complete requested frame."""
    if plan.cutoff is None:
        return script
    # BeforeTick sees the previous tick's recorded life. Only permanent
    # GetLifePoint is exposed by Lua. Never infer deaths or temporary loss.
    check = ""
    rule = plan.require[0]
    if (
        len(plan.require) == 1
        and not plan.order
        and rule["metric"] == "permanent_loss"
        and rule.get("max") == 0
    ):
        check = f"""
    local life = api.life_point()
    if last and life < last and api.frame() <= {rule["through_frame"]} then
        api.abort("arkr:permanent_loss:{plan.cutoff}")
    end
    last = life"""
    prefix = f"""do
  local last
  when("arkr:stage", function()
    if api.frame() > {plan.cutoff} then
        api.abort("arkr:cutoff:{plan.cutoff}")
    end{check}
    return false
  end, function() end)
end
"""
    return prefix + script.removeprefix("\ufeff")


def _indices(plan, number):
    values = []
    for d in reversed(plan.dimensions):
        number, index = divmod(number, d.size)
        values.append(index)
    return tuple(reversed(values))


def _coarse(plan, count):
    emitted = set()
    baseline = tuple(d.index(plan.base) for d in plan.dimensions)
    if None not in baseline and plan.candidate(baseline) == plan.base:
        emitted.add(baseline)
        yield baseline
    if count == plan.size:
        for i in range(count):
            point = _indices(plan, i)
            if point not in emitted:
                yield point
        return
    # Space samples across the flattened grid. When the step aligns with an
    # inner dimension, cycle that dimension to avoid fixing it by accident.
    remaining = count - len(emitted)
    for i in range(remaining):
        if len(emitted) == count:
            return
        point = _indices(plan, i * (plan.size - 1) // max(1, remaining - 1))
        if i and i < remaining - 1 and len(point) > 1:
            point = tuple(
                (j + i) % d.size if k else j
                for k, (j, d) in enumerate(zip(point, plan.dimensions))
            )
        if point not in emitted:
            emitted.add(point)
            yield point
    for i in range(plan.size):
        if len(emitted) == count:
            return
        point = _indices(plan, i)
        if point not in emitted:
            emitted.add(point)
            yield point


def _neighbors(d, index):
    if isinstance(d, _Interval):
        yield from (i for i in (index - 1, index + 1) if 0 <= i < d.size)
        return
    if all(
        len(row) == 1 and type(next(iter(row.values()))) in (int, float)
        for row in d.options
    ):
        ordered = sorted(range(d.size), key=lambda i: next(iter(d[i].values())))
        pos = ordered.index(index)
        for i in (pos - 1, pos + 1):
            if 0 <= i < d.size:
                yield ordered[i]
    else:
        yield from (i for i in range(d.size) if i != index)


def _local(plan, leaders, seen):
    for k, d in enumerate(plan.dimensions):
        for _, point in leaders:
            for index in _neighbors(d, point[k]):
                neighbor = point[:k] + (index,) + point[k + 1 :]
                if neighbor not in seen:
                    seen.add(neighbor)
                    yield neighbor


def batches(plan):
    """Caller reserves all missing seeds atomically before starting a candidate.

    Send groups in input order after each batch. Cache hits advance the same
    cursor, while the caller owns the durable count of actual submissions.
    """
    if not plan.search:
        for start in range(0, plan.size, 64):
            yield [
                plan.candidate(_indices(plan, i))
                for i in range(start, min(start + 64, plan.size))
            ]
        return "candidates_exhausted"
    rough = min(plan.size, max(1, plan.budget // (2 * len(plan.seeds))))
    seen = set()
    points = _coarse(plan, rough)
    leaders = []
    while True:
        previous = leaders[0][0] if leaders else None
        while batch := list(islice(points, 64)):
            seen.update(batch)
            groups = yield [plan.candidate(point) for point in batch]
            for point, group in zip(batch, groups, strict=True):
                key = rank(plan, group)
                if key is not None:
                    leaders.append((key, point))
            leaders.sort(key=lambda row: row[0])
            leaders = leaders[:2]
        if len(seen) == plan.size:
            return "candidates_exhausted"
        if not leaders or (
            len(plan.require) == 1
            and plan.require[0]["metric"] == "win"
            and leaders[0][0][0]
        ):
            return "insufficient_evidence"
        if previous is not None and leaders[0][0] >= previous:
            return "no_improvement"
        points = _local(plan, leaders.copy(), seen)
