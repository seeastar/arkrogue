"""Reuse content checks only for unchanged files in controlled local storage."""

from arkrogue.core.layout import ResourceLayout, logical_path, os_path
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat


def file_identity(stat):
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def file_stamp(path):
    path = path.resolve(strict=True)
    return str(path), file_identity(path.stat())


class FileVerifier:
    def __init__(self, state, *, force=False):
        self.state = Path(state).resolve()
        self.layout = ResourceLayout(self.state)
        self._roots = (
            self.layout.materials_root,
            self.layout.catalog_root,
            self.layout.stores,
            self.layout.runtime_root,
            self.layout.unity_runtime_root,
        )
        self._root_norms = tuple(os.path.normcase(str(root)) for root in self._roots)
        self._root_prefixes = tuple(
            norm if norm.endswith(os.sep) else norm + os.sep
            for norm in self._root_norms
        )
        self._within_cache: tuple[object, str, str] | None = None
        self.force = force
        self.checked_bytes = 0
        self.cache_hits = 0
        self.connection = None
        self._verified = {}
        self._cached = {}

    def __enter__(self):
        path = self.layout.verification
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.connection.execute("PRAGMA busy_timeout=30000")
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS verified("
            "path TEXT, algorithm TEXT, digest TEXT, identity TEXT NOT NULL, "
            "PRIMARY KEY(path,algorithm,digest)) WITHOUT ROWID"
        )
        if not self.force:
            self._cached = {
                (file_path, algorithm, digest): identity
                for file_path, algorithm, digest, identity in self.connection.execute(
                    "SELECT path, algorithm, digest, identity FROM verified"
                )
            }
        return self

    def __exit__(self, *args):
        self.connection.close()
        self.connection = None
        self._verified.clear()
        self._cached.clear()

    def _is_controlled(self, path_str: str) -> bool:
        norm = os.path.normcase(path_str)
        return norm.startswith(self._root_prefixes) or norm in self._root_norms

    def _is_within(self, path: Path, path_str: str, within) -> bool:
        if ".." in path_str and ".." in path.parts:
            return False
        cached = self._within_cache
        if cached is not None and cached[0] is within:
            within_norm, within_prefix = cached[1], cached[2]
        else:
            within_str = str(logical_path(within))
            if ".." in within_str:
                return path.is_relative_to(within)
            within_norm = os.path.normcase(within_str)
            within_prefix = (
                within_norm if within_norm.endswith(os.sep) else within_norm + os.sep
            )
            self._within_cache = (within, within_norm, within_prefix)
        norm = os.path.normcase(path_str)
        if norm == within_norm or norm.startswith(within_prefix):
            return True
        return path.is_relative_to(within)

    def _cached_identity(self, key):
        persisted = self._cached.get(key)
        if persisted is None or isinstance(persisted, tuple):
            return persisted
        try:
            parsed = tuple(json.loads(persisted))
        except (TypeError, ValueError):
            return None
        self._cached[key] = parsed
        return parsed

    def verify(
        self,
        path,
        size: int | None,
        expected,
        *,
        algorithm="sha256",
        force=False,
        within=None,
    ):
        io_path = os_path(path)
        path = logical_path(io_path)
        path_str = str(path)
        if within is not None and not self._is_within(path, path_str, within):
            raise ValueError("共享资源路径越界")
        key = (path_str, algorithm, expected)
        if (
            not force
            and not (".." in path_str and ".." in path.parts)
            and self._is_controlled(path_str)
        ):
            known = self._verified.get(key)
            persisted = self._cached_identity(key) if known is None else None
            if known is not None or persisted is not None:
                info = os.stat(io_path, follow_symlinks=False)
                identity = file_identity(info)
                # The canonical check below authenticated this exact filesystem object.
                if (
                    stat.S_ISREG(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    and info.st_ino
                    and (size is None or info.st_size == size)
                    and (known == identity or persisted == identity)
                ):
                    self._verified[key] = identity
                    self.cache_hits += 1
                    return
        io_path = io_path.resolve(strict=True)
        path = logical_path(io_path)
        path_str = str(path)
        if within is not None and not self._is_within(path, path_str, within):
            raise ValueError("共享资源路径越界")
        controlled = self._is_controlled(path_str)
        before = io_path.stat()
        if size is not None and before.st_size != size:
            raise ValueError("本地材料或缓存尺寸不符：" + path_str)
        identity = file_identity(before)
        key = (path_str, algorithm, expected)
        if controlled and not force and self._verified.get(key) == identity:
            self.cache_hits += 1
            return
        if controlled and not force and self._cached_identity(key) == identity:
            self._verified[key] = identity
            self.cache_hits += 1
            return
        with io_path.open("rb") as stream:
            actual = hashlib.file_digest(stream, algorithm).hexdigest()
        self.checked_bytes += before.st_size
        if file_identity(io_path.stat()) != identity or actual != expected:
            for cache in (self._verified, self._cached):
                for cached_key in tuple(cache):
                    if cached_key[0] == path_str:
                        del cache[cached_key]
            self.connection.execute("DELETE FROM verified WHERE path=?", (path_str,))
            raise ValueError("本地材料或缓存身份不符：" + path_str)
        if controlled:
            encoded = json.dumps(identity)
            self.connection.execute(
                "INSERT OR REPLACE INTO verified VALUES(?,?,?,?)", (*key, encoded)
            )
            self._verified[key] = identity
            self._cached[key] = identity

    def verify_many(self, items):
        """Verify each path using the persisted identities loaded on session entry."""
        result = {}
        for path, size, expected in items:
            try:
                self.verify(path, size, expected)
            except (OSError, ValueError):
                result[path] = False
            else:
                result[path] = True
        return result

    def metrics(self):
        return {
            "checked_bytes": self.checked_bytes,
            "verification_hits": self.cache_hits,
        }
