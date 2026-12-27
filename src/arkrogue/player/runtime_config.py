"""Load, validate, resolve and fingerprint Player runtime optimization options."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from arkrogue.core.contracts import validate

RUNTIME_CONFIG_SCHEMA = "arkrogue-runtime-config-v1"
RUNTIME_CONFIG_CONTRACT = "cli/runtime-config.schema.json"
DEFAULT_RUNTIME_CONFIG_NAME = "runtime-config.json"
VALID_CLOCK_MODES = ("client", "deterministic")
VALID_SPINE_SKIPS = ("none", "mesh", "visual")


@dataclass(frozen=True)
class RuntimeOptions:
    clock_mode: str = "client"
    unlock_fps: bool = False
    skip_audio_middleware: bool = False
    spine_skip: str = "none"
    fast_gc: bool = False
    manual_tick: bool = False
    manual_tick_budget: int = 64

    def __post_init__(self) -> None:
        if self.clock_mode not in VALID_CLOCK_MODES:
            raise ValueError(f"不支持的时钟模式：{self.clock_mode!r}")
        if self.spine_skip not in VALID_SPINE_SKIPS:
            raise ValueError(f"不支持的 spine_skip 档位：{self.spine_skip!r}")
        if (
            type(self.manual_tick_budget) is not int
            or not 1 <= self.manual_tick_budget <= 256
        ):
            raise ValueError("manual_tick_budget 须为 1 至 256 的整数")
        if self.clock_mode == "client" and self.manual_tick:
            raise ValueError("client 时钟模式不支持 manual_tick")

    @property
    def client_clock(self) -> bool:
        return self.clock_mode == "client"

    def to_dict(self) -> dict:
        return {
            "clock_mode": self.clock_mode,
            "unlock_fps": self.unlock_fps,
            "skip_audio_middleware": self.skip_audio_middleware,
            "spine_skip": self.spine_skip,
            "fast_gc": self.fast_gc,
            "manual_tick": self.manual_tick,
            "manual_tick_budget": self.manual_tick_budget,
        }

    def fingerprint(self) -> str:
        payload = json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("ascii")
        return hashlib.sha256(payload).hexdigest()[:16]

    def to_cli_args(self) -> list[str]:
        return [
            "--client-clock" if self.client_clock else "--deterministic",
            "--unlock-fps" if self.unlock_fps else "--no-unlock-fps",
            "--skip-audio" if self.skip_audio_middleware else "--no-skip-audio",
            "--spine-skip",
            self.spine_skip,
            "--fast-gc" if self.fast_gc else "--no-fast-gc",
            "--manual-tick" if self.manual_tick else "--no-manual-tick",
            "--manual-tick-budget",
            str(self.manual_tick_budget),
        ]

    @classmethod
    def from_dict(cls, data: dict) -> RuntimeOptions:
        return cls(
            clock_mode=data.get("clock_mode", "client"),
            unlock_fps=bool(data.get("unlock_fps", False)),
            skip_audio_middleware=bool(data.get("skip_audio_middleware", False)),
            spine_skip=data.get("spine_skip", "none"),
            fast_gc=bool(data.get("fast_gc", False)),
            manual_tick=bool(data.get("manual_tick", False)),
            manual_tick_budget=int(data.get("manual_tick_budget", 64)),
        )


def load_runtime_config(
    state: Path | str | None = None,
    config_path: Path | str | None = None,
) -> dict:
    """Load explicit --runtime-config or optional <state>/runtime-config.json."""
    if config_path is not None:
        path = Path(config_path)
        if not path.is_file():
            raise FileNotFoundError(f"找不到运行优化配置文件：{path}")
    elif state is not None:
        path = Path(state) / DEFAULT_RUNTIME_CONFIG_NAME
        if not path.is_file():
            return {}
    else:
        return {}
    try:
        data = json.loads(path.read_bytes())
    except ValueError as error:
        raise ValueError(f"运行优化配置 JSON 无效（{path}）：{error}") from error
    validate(RUNTIME_CONFIG_CONTRACT, data)
    return data


def default_runtime_options(
    *,
    clock_mode: str = "client",
    headless: bool = False,
    speed_scale: float = 1.0,
    enable_diagnostics: bool = False,
) -> RuntimeOptions:
    """Compute empirically verified L0-safe defaults for a launch mode."""
    if clock_mode not in VALID_CLOCK_MODES:
        raise ValueError(f"不支持的时钟模式：{clock_mode!r}")
    if clock_mode == "client":
        return RuntimeOptions(
            clock_mode="client",
            unlock_fps=bool(headless),
            skip_audio_middleware=bool(headless and not enable_diagnostics),
            spine_skip="visual" if headless else "none",
            fast_gc=False,
            manual_tick=False,
            manual_tick_budget=64,
        )
    fast = bool(headless and float(speed_scale) > 1.0)
    return RuntimeOptions(
        clock_mode="deterministic",
        unlock_fps=False,
        skip_audio_middleware=bool(fast and not enable_diagnostics),
        spine_skip="visual" if fast else "none",
        fast_gc=fast,
        manual_tick=fast,
        manual_tick_budget=64,
    )


def resolve_runtime_options(
    *,
    state: Path | str | None = None,
    config_path: Path | str | None = None,
    raw_config: dict | None = None,
    headless: bool = False,
    speed_scale: float | None = None,
    default_det_speed: float = 1.0,
    clock_mode: str | None = None,
    client_clock: bool | None = None,
    enable_diagnostics: bool = False,
) -> tuple[RuntimeOptions, float]:
    """Resolve final (RuntimeOptions, speed_scale) with strict conflict checks.

    Precedence: built-in defaults < runtime-config file < explicit CLI/API overrides.
    """
    if raw_config is not None:
        validate(RUNTIME_CONFIG_CONTRACT, raw_config)
        config = raw_config
    else:
        config = load_runtime_config(state, config_path)

    if clock_mode is not None and client_clock is not None:
        expected = "client" if client_clock else "deterministic"
        if clock_mode != expected:
            raise ValueError("clock_mode 与 client_clock 参数冲突")
    if clock_mode is None and client_clock is not None:
        clock_mode = "client" if client_clock else "deterministic"
    effective_clock = (
        clock_mode if clock_mode is not None else config.get("clock_mode", "client")
    )
    if effective_clock not in VALID_CLOCK_MODES:
        raise ValueError(f"不支持的时钟模式：{effective_clock!r}")

    if speed_scale is None:
        resolved_speed = (
            1.0 if effective_clock == "client" else float(default_det_speed)
        )
    else:
        resolved_speed = float(speed_scale)
    if not 1.0 <= resolved_speed <= 100.0:
        raise ValueError("倍率须在 1 到 100 之间")
    if effective_clock == "client" and resolved_speed != 1.0:
        raise ValueError(
            "client 时钟模式不支持 --speed-scale > 1（无头模式已默认解锁帧率全速运行）；"
            "如需使用确定性倍速，请显式指定 --deterministic 或在 runtime-config 中设置 "
            '"clock_mode": "deterministic"'
        )

    defaults = default_runtime_options(
        clock_mode=effective_clock,
        headless=headless,
        speed_scale=resolved_speed,
        enable_diagnostics=enable_diagnostics,
    )

    if effective_clock == "client" and config.get("manual_tick") is True:
        raise ValueError("client 时钟模式与 manual_tick=true 冲突")

    unlock_fps = bool(config.get("unlock_fps", defaults.unlock_fps))
    skip_audio = (
        bool(config.get("skip_audio_middleware", defaults.skip_audio_middleware))
        if (headless and not enable_diagnostics)
        else False
    )
    spine_skip = config.get("spine_skip", defaults.spine_skip) if headless else "none"
    fast_gc = bool(config.get("fast_gc", defaults.fast_gc)) if headless else False
    manual_tick = (
        bool(config.get("manual_tick", defaults.manual_tick))
        if (effective_clock == "deterministic" and headless and resolved_speed > 1.0)
        else False
    )
    budget = int(config.get("manual_tick_budget", defaults.manual_tick_budget))

    options = RuntimeOptions(
        clock_mode=effective_clock,
        unlock_fps=unlock_fps,
        skip_audio_middleware=skip_audio,
        spine_skip=spine_skip,
        fast_gc=fast_gc,
        manual_tick=manual_tick,
        manual_tick_budget=budget,
    )
    return options, resolved_speed
