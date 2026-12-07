# ArkRogue

ArkRogue is a Windows x64 command-line tool for running independent Arknights Integrated Strategies battles using a locally installed, compatible PC client. The first supported theme is IS6. Invoke the CLI as `arkrogue` or `arkr`.

[中文](README.md) · [Usage](docs/guide/getting-started.md) · [Configuration](docs/guide/battle-spec.md) · [Player API](docs/integration/protocol-v1.md) · [Specification schema](schemas/cli/battle-spec.schema.json)

The CLI coordinates four engines for materials, battle specifications, assets, and the Player. [Documentation](docs/README.md) · [Architecture](ARCHITECTURE.md)

## Scope

The CLI runs one configurable battle at a time from an `arkrogue-spec-v1` JSON document or a frozen `battle-input` v1. A resident Player can run successive battles, and a separate observation channel exposes live state. Story stages, regular events, Contingency Contract, Reclamation Algorithm and a desktop application are outside the product scope.

Client discovery uses installed files. The running official process remains outside ArkRogue's operation. The independent Player reads local Arknights key preferences from the Windows registry.

## Quick start

Extract the Windows x64 portable package and open PowerShell in that directory. Prepare a PC client with its hot update installed and the Microsoft Visual C++ x64 runtime. On first `setup`, ArkRogue automatically downloads and verifies the hosted Unity `2021.3.39f1` runtime archive pinned in [profile.json](src/arkrogue/release/profile.json). You can also pass a local directory or ZIP with `--unity-runtime`, or build your own from the [Unity template](unity_player_template/README.md).

~~~powershell
./arkrogue.cmd setup --client "E:/Arknights Game"
./arkrogue.cmd catalog stages
./arkrogue.cmd validate examples/rogue6-normal.json
./arkrogue.cmd run examples/rogue6-normal.json
~~~

Pass `--unity-runtime <directory or ZIP>` for offline import, and use `--state <directory>` to choose where local materials, caches and battle records are stored.

## Building from source

The build requires Python 3.12, Windows x64 MSVC, the Windows SDK and MinHook 1.3.4. The LZ4AK decoder also requires the Rust Windows MSVC toolchain.

~~~powershell
python -m pip install --no-deps -r src/arkrogue/release/requirements.lock
python -m pip install --no-deps -e .
powershell.exe -NoProfile -File ./src/arkrogue/player/native/build.ps1 -MinHookDir "<minhook-1.3.4 directory>"
powershell.exe -NoProfile -File ./src/arkrogue/materials/formats/build_lz4ak.ps1
python -m arkrogue catalog topics
~~~

You can omit `-MinHookDir` if the MinHook source is in the default directory, `.local/installation/minhook/minhook-1.3.4`. In the portable package, use `dependencies/sources/minhook-1.3.4`. The default output is `.local/installation/player/ArkRoguePlayer.exe`. Use `-Python` and `-OutputDir` to select a Python interpreter and output directory. See the [build instructions](docs/development/build-and-release.md) for assembling the portable package and preparing the dependencies for reading local game data.

Project code is AGPL-3.0-or-later with additional permission under section 7. See [LICENSE](LICENSE), [NOTICE](NOTICE) and [THIRD_PARTY.md](THIRD_PARTY.md).
