"""Own the Player process handles, restricted environment and launch cleanup."""

from __future__ import annotations

from arkrogue.core.runtime_paths import STATE

import ctypes as c
from ctypes import wintypes as w
import os
import secrets
from pathlib import Path
import subprocess
import time
import uuid

from arkrogue.core.state_access import inherited_lease
from arkrogue.player.runtime_config import RuntimeOptions, resolve_runtime_options


class StartupInfo(c.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("reserved", w.LPWSTR),
        ("desktop", w.LPWSTR),
        ("title", w.LPWSTR),
        ("x", w.DWORD),
        ("y", w.DWORD),
        ("xsize", w.DWORD),
        ("ysize", w.DWORD),
        ("xchars", w.DWORD),
        ("ychars", w.DWORD),
        ("fill", w.DWORD),
        ("flags", w.DWORD),
        ("show", w.WORD),
        ("reserved2size", w.WORD),
        ("reserved2", c.c_void_p),
        ("input", w.HANDLE),
        ("output", w.HANDLE),
        ("error", w.HANDLE),
    ]


class StartupInfoEx(c.Structure):
    _fields_ = [("startup", StartupInfo), ("attributes", c.c_void_p)]


class ProcessInfo(c.Structure):
    _fields_ = [
        ("process", w.HANDLE),
        ("thread", w.HANDLE),
        ("pid", w.DWORD),
        ("thread_id", w.DWORD),
    ]


class JobBasic(c.Structure):
    _fields_ = [
        ("process_time", c.c_int64),
        ("job_time", c.c_int64),
        ("flags", w.DWORD),
        ("min_working", c.c_size_t),
        ("max_working", c.c_size_t),
        ("active_limit", w.DWORD),
        ("affinity", c.c_size_t),
        ("priority", w.DWORD),
        ("scheduling", w.DWORD),
    ]


class JobLimits(c.Structure):
    _fields_ = [
        ("basic", JobBasic),
        ("io", c.c_uint64 * 6),
        ("process_memory", c.c_size_t),
        ("job_memory", c.c_size_t),
        ("peak_process", c.c_size_t),
        ("peak_job", c.c_size_t),
    ]


def _apis():
    kernel = c.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "CreateJobObjectW": ([c.c_void_p, w.LPCWSTR], w.HANDLE),
        "SetInformationJobObject": ([w.HANDLE, c.c_int, c.c_void_p, w.DWORD], w.BOOL),
        "AssignProcessToJobObject": ([w.HANDLE, w.HANDLE], w.BOOL),
        "CreateProcessW": (
            [
                w.LPCWSTR,
                w.LPWSTR,
                c.c_void_p,
                c.c_void_p,
                w.BOOL,
                w.DWORD,
                c.c_void_p,
                w.LPCWSTR,
                c.c_void_p,
                c.POINTER(ProcessInfo),
            ],
            w.BOOL,
        ),
        "ResumeThread": ([w.HANDLE], w.DWORD),
        "WaitForSingleObject": ([w.HANDLE, w.DWORD], w.DWORD),
        "GetExitCodeProcess": ([w.HANDLE, c.POINTER(w.DWORD)], w.BOOL),
        "TerminateProcess": ([w.HANDLE, w.UINT], w.BOOL),
        "CloseHandle": ([w.HANDLE], w.BOOL),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    return kernel


def _check(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


def environment(directory, extra=None):
    inherited = (
        "SystemRoot",
        "WINDIR",
        "ProgramData",
        "ALLUSERSPROFILE",
        "SystemDrive",
        "ProgramFiles",
        "ProgramFiles(x86)",
        "CommonProgramFiles",
        "CommonProgramFiles(x86)",
        "CommonProgramW6432",
        "ProgramW6432",
        "OS",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "PROCESSOR_IDENTIFIER",
        "PROCESSOR_LEVEL",
        "PROCESSOR_REVISION",
        "USERNAME",
        "USERDOMAIN",
        "COMPUTERNAME",
        "COMSPEC",
        "SESSIONNAME",
        "PUBLIC",
        "ARKROGUE_MANUAL_TICK",
        "ARKROGUE_MANUAL_TICK_BUDGET",
        "ARKROGUE_DISABLE_FAST_GC",
        "ARKROGUE_CAPTURE_STEP_FRAMES",
    )
    values = {key: os.environ[key] for key in inherited if key in os.environ}
    profile = directory / "profile"
    for key, path in {
        "USERPROFILE": profile,
        "APPDATA": profile / "AppData/Roaming",
        "LOCALAPPDATA": profile / "AppData/Local",
        "TEMP": directory / "temp",
        "TMP": directory / "temp",
    }.items():
        path.mkdir(parents=True, exist_ok=True)
        values[key] = str(path)
    values.update(extra or {})
    values["HOMEDRIVE"], values["HOMEPATH"] = os.path.splitdrive(str(profile))
    values["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
    return c.create_unicode_buffer(
        "\0".join(f"{k}={v}" for k, v in sorted(values.items())) + "\0\0"
    )


class PlayerProcess:
    def __init__(
        self,
        state=STATE,
        *,
        runtime_directory=None,
        launches_directory=None,
        records_directory=None,
        enable_battle_commands: bool = False,
        enable_diagnostics: bool = False,
        authenticate_host: bool = True,
        headless: bool = False,
        speed_scale: float | None = None,
        client_clock: bool | None = None,
        runtime_options: RuntimeOptions | None = None,
        shared_lease: bool = True,
        no_graphics: bool = False,
    ):
        self.shared_lease = shared_lease
        self.state = Path(state)
        self.runtime_directory = (
            Path(runtime_directory)
            if runtime_directory is not None
            else self.state / "runtime/player"
        )
        self.launches_directory = (
            Path(launches_directory)
            if launches_directory is not None
            else self.state / "runtime/launcher"
        )
        self.records_directory = (
            Path(records_directory)
            if records_directory is not None
            else Path(state) / "records"
        )
        self.enable_battle_commands = bool(enable_battle_commands)
        self.enable_diagnostics = bool(enable_diagnostics)
        self.authenticate_host = bool(authenticate_host)
        self.headless = bool(headless)
        if runtime_options is not None:
            resolved_speed = 1.0 if speed_scale is None else float(speed_scale)
            if not 1.0 <= resolved_speed <= 100.0:
                raise ValueError("倍率须在 1 到 100 之间")
            if runtime_options.client_clock and resolved_speed != 1.0:
                raise ValueError("client_clock 模式仅支持 1 倍速（speed_scale=1）")
            self.runtime_options = runtime_options
            self.speed_scale = resolved_speed
        else:
            effective_client = client_clock
            if (
                effective_client is None
                and speed_scale is not None
                and float(speed_scale) != 1.0
            ):
                # Direct PlayerProcess(speed_scale=16) without explicit clock_mode uses deterministic.
                effective_client = False
            self.runtime_options, self.speed_scale = resolve_runtime_options(
                headless=self.headless,
                speed_scale=speed_scale,
                default_det_speed=1.0,
                client_clock=effective_client,
                enable_diagnostics=self.enable_diagnostics,
            )
        self.client_clock = self.runtime_options.client_clock
        self.no_graphics = no_graphics
        self.kernel = _apis()
        self.process = None
        self.job = None
        self.directory = None
        self.started_ns = None
        self.pipe_token = None

    @property
    def running(self):
        return self.process is not None

    @property
    def pid(self):
        return self.process.pid if self.process is not None else None

    def launch(self, snapshot, progress, checkpoint):
        if self.running:
            raise RuntimeError("Player 已运行，请在当前进程中提交下一场")
        checkpoint()
        executable = self.runtime_directory / "ArkRoguePlayer.exe"
        if not executable.is_file():
            raise FileNotFoundError("Player 尚未安装，请先完成 Player 构建与材料准备")
        self.directory = self.launches_directory / uuid.uuid4().hex
        self.directory.mkdir(parents=True)
        progress("正在启动 Player")
        self.started_ns = time.time_ns()
        try:
            self._spawn(executable, snapshot, checkpoint)
        except BaseException:
            self.release()
            raise

    def exit_code(self):
        if not self.running or not self.wait(0):
            return None
        code = w.DWORD()
        _check(self.kernel.GetExitCodeProcess(self.process.process, c.byref(code)))
        return code.value

    def wait(self, milliseconds):
        return (
            not self.running
            or self.kernel.WaitForSingleObject(self.process.process, milliseconds) == 0
        )

    def release(self):
        if self.job is not None:
            self.kernel.CloseHandle(self.job)
            self.job = None
        if self.process is not None:
            if not self.wait(5000):
                _check(self.kernel.TerminateProcess(self.process.process, 1))
                self.wait(5000)
            self.kernel.CloseHandle(self.process.process)
            self.process = None

    def graphics_initialization_failed(self):
        if self.started_ns is None:
            return False
        for name in ("engine.log", "arkrogue-startup.log"):
            path = self.runtime_directory / name
            try:
                info = path.stat()
                if info.st_mtime_ns < self.started_ns:
                    continue
                with path.open("rb") as stream:
                    stream.seek(max(0, info.st_size - 65536))
                    tail = stream.read().lower()
            except OSError:
                continue
            if any(
                marker in tail
                for marker in (
                    b"failed to initialize graphics",
                    b"failed to create graphics device",
                    b"cannot create gfxdevice",
                    b"null graphics device is not supported",
                )
            ):
                return True
        return False

    def _playback_arguments(self):
        args = []
        if self.headless:
            # Unity also interprets --headless as a request for a null graphics device.
            args.append("--headless" if self.no_graphics else "--hidden-window")
        args.extend(self.runtime_options.to_cli_args())
        if self.headless or self.speed_scale != 1:
            args.extend(["--speed-scale", str(self.speed_scale)])
        if self.headless:
            args.append("-batchmode")
            if self.no_graphics:
                return [*args, "-nographics"]
        return [
            *args,
            "-screen-width",
            "1600",
            "-screen-height",
            "900",
            "-screen-fullscreen",
            "0",
        ]

    def _spawn(self, executable, snapshot, checkpoint):
        self.pipe_token = secrets.token_hex(32) if self.authenticate_host else None
        checkpoint()
        self.job = _check(self.kernel.CreateJobObjectW(None, None))
        limits = JobLimits()
        limits.basic.flags = 0x2000 | 8
        limits.basic.active_limit = 1
        _check(
            self.kernel.SetInformationJobObject(
                self.job, 9, c.byref(limits), c.sizeof(limits)
            )
        )
        startup = StartupInfo()
        startup.cb = c.sizeof(startup)
        startup.flags = 1
        process = ProcessInfo()
        command = c.create_unicode_buffer(
            subprocess.list2cmdline(
                [
                    str(executable),
                    "-logFile",
                    str(executable.parent / "engine.log"),
                    *(
                        ["--battle-config", str(snapshot)]
                        if snapshot is not None
                        else ["--environment-only"]
                    ),
                    "--records",
                    str(self.records_directory),
                    *self._playback_arguments(),
                    *(
                        ["--enable-battle-commands"]
                        if self.enable_battle_commands
                        else []
                    ),
                    *(["--enable-diagnostics"] if self.enable_diagnostics else []),
                ]
            )
        )
        with inherited_lease(self.state, shared=self.shared_lease) as (
            inherited_startup,
            lease_environment,
        ):
            api = c.WinDLL("kernel32", use_last_error=True)
            api.InitializeProcThreadAttributeList.argtypes = [
                c.c_void_p,
                w.DWORD,
                w.DWORD,
                c.POINTER(c.c_size_t),
            ]
            api.UpdateProcThreadAttribute.argtypes = [
                c.c_void_p,
                w.DWORD,
                c.c_size_t,
                c.c_void_p,
                c.c_size_t,
                c.c_void_p,
                c.c_void_p,
            ]
            api.DeleteProcThreadAttributeList.argtypes = [c.c_void_p]
            length = c.c_size_t()
            api.InitializeProcThreadAttributeList(None, 1, 0, c.byref(length))
            attributes = c.create_string_buffer(length.value)
            _check(
                api.InitializeProcThreadAttributeList(attributes, 1, 0, c.byref(length))
            )
            extended = StartupInfoEx(startup, c.cast(attributes, c.c_void_p))
            extended.startup.cb = c.sizeof(extended)
            handles = (w.HANDLE * 1)(
                inherited_startup.lpAttributeList["handle_list"][0]
            )
            try:
                _check(
                    api.UpdateProcThreadAttribute(
                        attributes,
                        0,
                        0x20002,
                        handles,
                        c.sizeof(handles),
                        None,
                        None,
                    )
                )
                _check(
                    self.kernel.CreateProcessW(
                        str(executable),
                        command,
                        None,
                        None,
                        True,
                        4 | 0x400 | 0x80000,
                        environment(
                            self.directory,
                            {
                                **lease_environment,
                                "ARKROGUE_PLAYER_LAUNCH_ID": self.directory.name,
                                **(
                                    {
                                        "ARKROGUE_HOST_PID": str(os.getpid()),
                                        "ARKROGUE_PIPE_TOKEN": self.pipe_token,
                                    }
                                    if self.pipe_token is not None
                                    else {}
                                ),
                            },
                        ),
                        str(executable.parent),
                        c.byref(extended),
                        c.byref(process),
                    )
                )
            finally:
                api.DeleteProcThreadAttributeList(attributes)
        self.process = process
        try:
            _check(self.kernel.AssignProcessToJobObject(self.job, process.process))
            checkpoint()
            if self.kernel.ResumeThread(process.thread) == 0xFFFFFFFF:
                raise c.WinError(c.get_last_error())
        finally:
            self.kernel.CloseHandle(process.thread)
