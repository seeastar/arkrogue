"""Validate and enumerate only the parameter combinations authorized for this task."""

from dataclasses import dataclass
from fractions import Fraction
import json
from math import prod, ulp
import re

from arkrogue.core.contracts import validate


def _canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )


def _scalar(value):
    value = value.strip()
    if not value:
        raise ValueError("参数值不能为空")
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        if value.startswith(("[", "{", '"')):
            raise ValueError("复杂参数请使用 --plan") from None
        return value
    if isinstance(parsed, (dict, list)):
        raise ValueError("复杂参数请使用 --plan")
    _canonical(parsed)
    return parsed


def _assignments(options):
    fields = {}
    for assignment in options:
        key, sep, value = assignment.partition("=")
        if not sep or len(key.split()) != 1 or key.strip() != key or key in fields:
            raise ValueError(f"需要不重复的 参数名=值：{assignment}")
        fields[key] = value
    return fields


@dataclass(frozen=True)
class _Interval:
    """Use scaled integers so decimal steps never drift at the upper bound."""

    key: str
    start: int
    step: int
    size: int
    scale: int

    def __getitem__(self, index):
        if not 0 <= index < self.size:
            raise IndexError(index)
        n = self.start + index * self.step
        return {self.key: n if self.scale == 1 else n / self.scale}

    def index(self, params):
        value = params.get(self.key)
        if type(value) not in (int, float):
            return None
        offset = Fraction(str(value)) * self.scale - self.start
        i = offset // self.step
        if 0 <= i < self.size and self[i][self.key] == value:
            return i
        return None


def _interval(key, text):
    number = r"([+-]?[0-9]+(?:\.[0-9]+)?)"
    parsed = re.fullmatch(rf"{number}\.\.{number}(?::{number})?", text)
    if not parsed:
        raise ValueError(f"{key} 需要 起点..终点[:步长]")
    a, b, s = parsed.groups()
    if not s and "." in a + b:
        raise ValueError("小数范围必须指定步长，例如 3.5..4.2:0.1")
    parts = a, b, s or "1"
    if any(len(v) > 24 for v in parts):
        raise ValueError(f"{key} 的范围超出数值精度")
    scale = 10 ** max(len(v.partition(".")[2]) for v in parts)
    start, end, step = (int(Fraction(v) * scale) for v in parts)
    if step <= 0 or end < start:
        raise ValueError(f"{key} 范围为空或步长非正数")
    if scale > 1 and step / scale < ulp(max(abs(start), abs(end)) / scale):
        raise ValueError(f"{key} 步长过小，无法区分相邻候选")
    return _Interval(key, start, step, (end - start) // step + 1, scale)


class _Choices:
    def __init__(self, changes):
        self.options = list({_canonical(row): row for row in changes}.values())
        self.size = len(self.options)

    def __getitem__(self, index):
        return self.options[index]

    def index(self, params):
        return next(
            (i for i, row in enumerate(self.options) if params | row == params), None
        )


@dataclass
class Plan:
    base: dict
    fixed: dict
    dimensions: list
    seeds: list[int]
    budget: int
    search: bool
    require: list[dict]
    order: list[dict]
    cutoff: int | None

    @property
    def size(self):
        return prod(d.size for d in self.dimensions)

    def candidate(self, indices):
        params = self.base | self.fixed
        for dimension, index in zip(self.dimensions, indices, strict=True):
            params.update(dimension[index])
        if len(_canonical(params).encode()) > 32768:
            raise ValueError("Lua 参数超过 32 KiB")
        return params

    def batches(self):
        from .search import batches

        return batches(self)


def _rules(raw, goal, allow_temp_loss, full, cutoff):
    if goal not in ("win", "zero-loss", "zero_loss"):
        raise ValueError(f"未知目标：{goal}")
    default = [{"metric": "win", "min": 1}]
    if goal != "win":
        default.append({"metric": "permanent_loss", "max": 0})
        if not allow_temp_loss:
            default.append({"metric": "temporary_loss", "max": 0})
    require = raw.get("require", default)
    order = raw.get("order", [])
    rules = require + order
    for rule in rules:
        metric = rule["metric"]
        if "unit" in rule and metric != "operator_deaths":
            raise ValueError("仅 operator_deaths 支持按干员编号筛选")
        if "through_frame" in rule and (
            metric not in ("permanent_loss", "temporary_loss", "operator_deaths")
            or type(rule["through_frame"]) is not int
        ):
            raise ValueError(f"{metric} 不支持该截止帧")
    if cutoff is not None and (
        type(cutoff) is not int or not 0 <= cutoff <= 2147483647 or full
    ):
        raise ValueError("截止帧应为非负整数，不能同时要求完整执行")
    if any("through_frame" not in rule for rule in rules):
        if cutoff is not None:
            raise ValueError("截止帧与整场指标冲突")
        return require, order, None
    latest = max(r["through_frame"] for r in rules)
    if cutoff is not None and cutoff < latest:
        raise ValueError("截止帧早于评价所需帧")
    return require, order, None if full else cutoff if cutoff is not None else latest


def make_plan(
    raw,
    *,
    base,
    allow,
    seed,
    goal,
    allow_temp_loss=False,
    search=False,
    vary=(),
    sets=(),
    seeds=None,
    budget=None,
    full=False,
    cutoff=None,
):
    if raw is None:
        raw = {"schema": "arkrogue-search-v1"}
    _canonical(raw)
    validate("cli/search-plan.schema.json", raw)
    if not isinstance(base, dict):
        raise ValueError("基础参数必须是 JSON 对象")
    _canonical(base)
    for key, value in (("seeds", seeds), ("budget", budget), ("cutoff", cutoff)):
        if key in raw and value is not None:
            raise ValueError(f"计划和命令重复指定 {key}")
    if "full" in raw and full:
        raise ValueError("计划和命令重复指定 full")
    seeds = raw.get("seeds", seeds)
    if isinstance(seeds, str):
        seeds = [int(x) for x in seeds.split(",")]
    if seeds is None:
        seeds = [seed]
    if (
        not isinstance(seeds, (list, tuple))
        or not seeds
        or any(type(s) is not int or not 0 <= s <= 2147483646 for s in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError("种子应为不重复的整数，范围 0 至 2147483646")
    fixed = raw.get("set", {}).copy()
    values = raw.get("vary", {}).copy()
    inline = _assignments(vary or ())
    overrides = _assignments(sets or ())
    if values.keys() & inline.keys() or fixed.keys() & overrides.keys():
        raise ValueError("计划和命令重复指定同一参数")
    fixed.update({k: _scalar(v) for k, v in overrides.items()})
    for key, v in inline.items():
        values[key] = v if ".." in v else [_scalar(x) for x in v.split(",")]
    cases = raw.get("cases", [])
    case_keys = {k for row in cases for k in row}
    if (values.keys() & fixed.keys()) or case_keys & (values.keys() | fixed.keys()):
        raise ValueError("set、vary、cases 不可同时修改同一参数")
    invalid = (values.keys() | fixed.keys() | case_keys) - set(allow or ())
    if invalid:
        raise ValueError(f"任务不允许调整参数：{', '.join(sorted(invalid))}")
    dimensions = []
    if cases:
        dimensions.append(
            _Choices(
                [
                    {
                        k: row.get(k, base.get(k))
                        for k in sorted(case_keys)
                        if k in row or k in base
                    }
                    for row in cases
                ]
            )
        )
    # Stored JSON is canonicalized. Rebuilding a round after interruption must
    # enumerate its independent dimensions in exactly the original order.
    for key, options in sorted(values.items()):
        if isinstance(options, str):
            dimensions.append(_interval(key, options))
        else:
            dimensions.append(_Choices([{key: v} for v in options]))
    require, order, cutoff = _rules(
        raw, goal, allow_temp_loss, raw.get("full", full), raw.get("cutoff", cutoff)
    )
    budget = raw.get("budget", budget)
    size = prod(d.size for d in dimensions)
    if budget is None:
        budget = (12 if search else size) * len(seeds)
    if type(budget) is not int or budget < 1:
        raise ValueError("预算必须是正整数")
    plan = Plan(
        base, fixed, dimensions, list(seeds), budget, search, require, order, cutoff
    )
    # Disjoint keys let us validate the largest explicit changes without
    # materializing their Cartesian product. Generated values are checked again.
    largest = []
    for dim in dimensions:
        options = (0, dim.size - 1) if isinstance(dim, _Interval) else range(dim.size)
        largest.append(max(options, key=lambda i: len(_canonical(dim[i]).encode())))
    plan.candidate(largest)
    return plan
