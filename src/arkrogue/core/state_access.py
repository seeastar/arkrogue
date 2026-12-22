"""Coordinate state readers, maintenance and Player slots."""

from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import threading
from dataclasses import dataclass
import time
from .layout import ResourceLayout


class Overlapped(c.Structure):
    _fields_ = [
        ("internal", c.c_size_t),
        ("high", c.c_size_t),
        ("offset", c.c_uint64),
        ("event", w.HANDLE),
    ]


class FileIdentity(c.Structure):
    _fields_ = [
        ("attributes", w.DWORD),
        ("created", w.FILETIME),
        ("accessed", w.FILETIME),
        ("written", w.FILETIME),
        ("volume", w.DWORD),
        ("size_high", w.DWORD),
        ("size_low", w.DWORD),
        ("links", w.DWORD),
        ("index_high", w.DWORD),
        ("index_low", w.DWORD),
    ]


_leases = {}
_guard = threading.RLock()


def kernel():
    api = c.WinDLL("kernel32", use_last_error=True)
    api.CreateFileW.argtypes = [
        w.LPCWSTR,
        w.DWORD,
        w.DWORD,
        c.c_void_p,
        w.DWORD,
        w.DWORD,
        w.HANDLE,
    ]
    api.CreateFileW.restype = w.HANDLE
    api.CloseHandle.argtypes = [w.HANDLE]
    api.GetFileInformationByHandle.argtypes = [w.HANDLE, c.POINTER(FileIdentity)]
    api.SetHandleInformation.argtypes = [w.HANDLE, w.DWORD, w.DWORD]
    api.LockFileEx.argtypes = [
        w.HANDLE,
        w.DWORD,
        w.DWORD,
        w.DWORD,
        w.DWORD,
        c.POINTER(Overlapped),
    ]
    api.UnlockFileEx.argtypes = [
        w.HANDLE,
        w.DWORD,
        w.DWORD,
        w.DWORD,
        c.POINTER(Overlapped),
    ]
    return api


def identity(api, handle):
    info = FileIdentity()
    if not api.GetFileInformationByHandle(handle, c.byref(info)):
        raise c.WinError(c.get_last_error())
    return info.volume, info.index_high, info.index_low


def process_running(pid):
    api = c.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    api.OpenProcess.restype = w.HANDLE
    api.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    api.CloseHandle.argtypes = [w.HANDLE]
    handle = api.OpenProcess(0x100000, False, pid)
    if not handle:
        return c.get_last_error() != 87
    try:
        return api.WaitForSingleObject(handle, 0) != 0
    finally:
        api.CloseHandle(handle)


def _open_lock(api, path, shared, timeout, *, state=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Byte locks belong to the opening process. Share restrictions also
    # protect inherited handles after that process closes its own copy.
    access = 0x80000000 if state and shared else 0xC0000000
    handle = api.CreateFileW(str(path), access, 1 if state else 7, None, 4, 0x80, None)
    if handle == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    deadline = time.monotonic() + timeout
    try:
        while not api.LockFileEx(
            handle, 1 if shared else 3, 0, 1, 0, c.byref(Overlapped())
        ):
            error = c.get_last_error()
            if error != 33:
                raise c.WinError(error)
            if time.monotonic() >= deadline:
                raise TimeoutError(f"文件正在使用：{path}")
            time.sleep(0.025)
        return handle
    except BaseException:
        api.CloseHandle(handle)
        raise


def _release(api, handle):
    api.UnlockFileEx(handle, 0, 1, 0, c.byref(Overlapped()))
    api.CloseHandle(handle)


@contextmanager
def file_lock(path, *, timeout=120.0):
    api = kernel()
    handle = _open_lock(api, Path(path), False, timeout)
    try:
        yield
    finally:
        _release(api, handle)


@dataclass(frozen=True)
class RuntimeSlot:
    index: int
    directory: Path


@contextmanager
def acquire_runtime_slot(state, *, max_slots=16):
    layout = ResourceLayout(Path(state))
    api = kernel()
    for index in range(max_slots):
        try:
            handle = _open_lock(
                api, layout.runtime_root / f".slot-{index}.lock", False, 0
            )
        except TimeoutError:
            continue
        try:
            yield RuntimeSlot(index, layout.runtime_slot(index))
        finally:
            _release(api, handle)
        return
    raise RuntimeError(f"全部 {max_slots} 个 Player 运行槽位正在使用")


class StateLease:
    def __init__(self, root, *, shared=False):
        self.shared = shared
        self.root = Path(root).resolve()
        self.api = kernel()
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / ".ark-player.lock"
        inherited = os.environ.get("ARKROGUE_STATE_LEASE_HANDLE")
        if (
            inherited
            and Path(os.environ.get("ARKROGUE_STATE_ROOT", "")).resolve() == self.root
        ):
            self.shared = os.environ.get("ARKROGUE_STATE_SHARED") == "1"
            if self.shared and not shared:
                raise OSError("共享租约不能升级为独占租约")
            self.handle = int(inherited)
            probe = self.api.CreateFileW(str(path), 0x80000000, 7, None, 3, 0x80, None)
            if probe == c.c_void_p(-1).value:
                raise c.WinError(c.get_last_error())
            try:
                if identity(self.api, self.handle) != identity(self.api, probe):
                    raise ValueError("继承的数据目录租约身份不符")
            finally:
                self.api.CloseHandle(probe)
            if not self.api.SetHandleInformation(self.handle, 1, 0):
                raise c.WinError(c.get_last_error())
        else:
            try:
                self.handle = _open_lock(self.api, path, shared, 0, state=True)
            except OSError:
                raise OSError(
                    "用户数据目录正在被另一个实例使用，或目录不可写：" + str(self.root)
                )

    def close(self):
        if self.handle is not None:
            self.api.CloseHandle(self.handle)
            self.handle = None


def preparation_lease(root):
    """Standalone conversions need exclusive access. Managed writes already hold the cache lock."""
    key = (str(Path(root).resolve()).casefold(), threading.get_ident())
    with _guard:
        return state_lease(root, shared=key in _leases)


@contextmanager
def state_lease(root, *, shared=False):
    key = (str(Path(root).resolve()).casefold(), threading.get_ident())
    with _guard:
        entry = _leases.get(key)
        if entry is None:
            entry = [StateLease(root, shared=shared), 0]
            _leases[key] = entry
        if entry[0].shared and not shared:
            raise OSError("共享租约不能升级为独占租约")
        entry[1] += 1
    try:
        yield entry[0]
    finally:
        with _guard:
            entry[1] -= 1
            if entry[1] == 0:
                entry[0].close()
                del _leases[key]


@contextmanager
def inherited_lease(root, *, shared=False):
    """Only the lease handle is inherited by a managed child process."""
    with state_lease(root, shared=shared) as lease, _guard:
        if not lease.api.SetHandleInformation(lease.handle, 1, 1):
            raise c.WinError(c.get_last_error())
        startup = subprocess.STARTUPINFO()
        startup.lpAttributeList = {"handle_list": [lease.handle]}
        try:
            yield (
                startup,
                {
                    "ARKROGUE_STATE_SHARED": str(int(lease.shared)),
                    "ARKROGUE_STATE_ROOT": str(lease.root),
                    "ARKROGUE_STATE_LEASE_HANDLE": str(lease.handle),
                },
            )
        finally:
            lease.api.SetHandleInformation(lease.handle, 1, 0)
