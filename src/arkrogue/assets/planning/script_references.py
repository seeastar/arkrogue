"""Resolve static MonoScript identities from their exact serialized references."""

from arkrogue.core.layout import os_path

from pathlib import Path


class ScriptResolver:
    """Keep script identities scoped to one fixed material and resource index."""

    def __init__(
        self,
        unity,
        index,
        materials,
        *,
        reader_factory=None,
        references=None,
        script_cache=None,
    ):
        self.unity, self.index, self.materials = unity, index, materials
        self.reader_factory = reader_factory
        self.references = references
        self._script_cache = script_cache
        self.scripts = {}
        self._file_bundles: dict[str, set[int]] = {}
        self._closures: dict[int, tuple[list[int], set[int]]] = {}
        self._in_degrees = None

    def _get_in_degrees(self):
        if self._in_degrees is None:
            degrees = getattr(self.index, "bundle_in_degrees", None)
            if degrees is None:
                counts: dict[int, int] = {}
                for deps in getattr(self.index, "dependencies", {}).values():
                    for dependency in deps:
                        counts[dependency] = counts.get(dependency, 0) + 1
                degrees = counts
            self._in_degrees = degrees
        return self._in_degrees

    def _index_bundle_files(self, bundle_id, entries):
        for file_name, _ in entries:
            self._file_bundles.setdefault(file_name, set()).add(bundle_id)

    def _closure(self, bundle_id):
        cached = self._closures.get(bundle_id)
        if cached is None:
            ordered = self.index.closure({bundle_id})
            cached = (ordered, set(ordered))
            self._closures[bundle_id] = cached
        return cached

    def read_bundle(self, bundle_id):
        cached = self.scripts.get(bundle_id)
        if cached is not None:
            return cached
        name = self.index.bundles[bundle_id]["name"]
        source = self.materials.bundle(name)
        digest = source["sha256"]
        cache_key = (digest, name)
        if (
            self._script_cache is not None
            and digest is not None
            and cache_key in self._script_cache
        ):
            entries = self._script_cache[cache_key]
            self.scripts[bundle_id] = entries
            self._index_bundle_files(bundle_id, entries)
            return entries

        def load_rows():
            if self.unity is None and self.reader_factory is not None:
                self.unity = self.reader_factory()
            environment = self.unity.load(os_path(Path(source["path"])).read_bytes())
            return [
                [obj.assets_file.name, obj.path_id, obj.read_typetree()]
                for obj in environment.objects
                if obj.type.name == "MonoScript"
            ]

        if self.references is not None and digest is not None:
            rows = self.references.resolve("mono_scripts_v1", [digest], load_rows)
        else:
            rows = load_rows()

        entries = {
            (file_name, path_id): {
                "data": data,
                "bundle_sha256": digest,
                "bundle_name": name,
            }
            for file_name, path_id, data in rows
        }
        self.scripts[bundle_id] = entries
        if self._script_cache is not None and digest is not None:
            self._script_cache[cache_key] = entries
        self._index_bundle_files(bundle_id, entries)
        return entries

    def resolve(self, owner, pointer, bundle_id):
        path_id = pointer["m_PathID"]
        file_id = pointer["m_FileID"]
        if not 0 <= file_id <= len(owner.externals):
            raise ValueError("MonoScript serialized file reference is out of bounds")
        file_name = (
            owner.name
            if file_id == 0
            else owner.externals[file_id - 1].path.rsplit("/", 1)[-1]
        )
        reference = {"file": file_name, "path_id": path_id}
        key = (file_name, path_id)
        if file_id == 0:
            return {**reference, "resolved": self.read_bundle(bundle_id).get(key)}
        ordered, closure_set = self._closure(bundle_id)
        known_bundles = self._file_bundles.get(file_name)
        if known_bundles:
            for dependency in sorted(known_bundles):
                if dependency in closure_set:
                    result = self.scripts[dependency].get(key)
                    if result is not None:
                        return {**reference, "resolved": result}
        for dependency in ordered:
            if dependency in self.scripts and (
                not known_bundles or dependency not in known_bundles
            ):
                result = self.scripts[dependency].get(key)
                if result is not None:
                    return {**reference, "resolved": result}
        in_degrees = self._get_in_degrees()
        pending = [dep for dep in ordered if dep not in self.scripts]
        pending.sort(key=lambda dep: (-in_degrees.get(dep, 0), dep))
        for dependency in pending:
            result = self.read_bundle(dependency).get(key)
            if result is not None:
                return {**reference, "resolved": result}
        return {**reference, "resolved": None}
