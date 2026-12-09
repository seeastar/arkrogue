# ArkRogue

ArkRogue runs Arknights Integrated Strategies battles in a standalone Player on Windows x64. The supported theme is IS6. Start the Player once with `serve`, then use `start` to play successive stages from the same theme in the same window. Each battle has its own squad, operator stats, relics, and starting conditions. You can play by hand or observe the battle through the CLI.

[中文](README.md) · [Two-battle walkthrough](docs/guide/getting-started.md) · [Client compatibility](docs/guide/client-compatibility.md) · [Battle configuration](docs/guide/battle-spec.md) · [Documentation](docs/README.md)

## Start a resident session

Install the Microsoft Visual C++ x64 runtime and let your local Arknights PC client finish its hot update. Extract the [Windows x64 portable package](https://github.com/seeastar/arkrogue/releases/tag/v0.1.0-alpha.1) and open PowerShell in that directory. Run these commands in order:

~~~powershell
./arkrogue.cmd setup
./arkrogue.cmd serve --detach
./arkrogue.cmd session status --json
~~~

By default, `setup` checks common installation paths for the mainland official and Bilibili clients. If you already use a custom `--state` directory, keep using it for every command. Note the Player PID in the `listening` event. Once `state_name` reads `EnvironmentReady`, submit the first battle:

~~~powershell
./arkrogue.cmd start examples/rogue6-normal.json
./arkrogue.cmd session status --json
~~~

When the state is `Running`, play in the standalone window. After the battle ends and the state returns to `EnvironmentReady`, use `start` with another configuration to switch stages. Use `./arkrogue.cmd session quit` when done. For a single battle without a resident session, use `./arkrogue.cmd run examples/rogue6-normal.json` instead, with no resident session open.

## Connect your own tools

- [Local UI integration](docs/integration/automation.md#自己做上层-ui): a desktop app or a local backend for a web UI can call the CLI to explore the catalog, validate a setup, start a battle, and display its state.
- [Install the AI Skill](docs/integration/automation.md#安装-ai-skill) to draft a setup using your catalog. For example: “Prepare and validate `ro6_n_1_2` with Wiš’adel (维什戴尔) using skill 3. Ask about missing details that affect the battle. Do not start it.”
- [Experimental battle timelines](docs/development/battle-axis.md) verify authored deployment sequences separately from a resident session. These require a source build that includes the feature; the linked `v0.1.0-alpha.1` package predates it.

The CLI is available as `arkrogue` or `arkr`. It also accepts a frozen `arkrogue-battle-input-v1` document. It reads local game installation files and key preferences from the Windows registry without connecting to the running official game. It does not simulate an entire IS run, support story stages or other game modes, or include a desktop management UI. [Player API](docs/integration/protocol-v1.md) · [Specification schema](schemas/cli/battle-spec.schema.json) · [Architecture](ARCHITECTURE.md)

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
