# ArkRogue

ArkRogue runs single Arknights Integrated Strategies battles in a standalone Player on Windows x64. All six themes are built in. Support for IS1 through IS5 is experimental. Fix the squad, operator stats, relics, and starting conditions to test low-spec clears, review strategies, or observe battles. Start the Player once with `serve`, then use `start` to run successive stages from the same theme in the same window.

[中文](README.md) · [Web UI](docs/guide/web-ui.md) · [Two-battle walkthrough](docs/guide/getting-started.md) · [Client compatibility](docs/guide/client-compatibility.md) · [Battle configuration](docs/guide/battle-spec.md) · [Documentation](docs/README.md)

> [!NOTE]
> **Isolation and Safety Boundaries**
> - **Read-only client access**: Reads local Arknights PC client files and Windows registry key preferences strictly read-only, without modifying the official client directory.
> - **No official process or memory access**: Runs single battles offline in a standalone Player process; never injects into, attaches to, or reads/writes any running official game process or memory.
> - **No account or server interaction**: Requires no game login, never connects to official game servers, and never reads, writes, or affects official account progress.
> - **Data isolation**: Extracted material copies, caches, and battle records are written solely to this project's separate state directory.

## 3-step quick start (Browser UI)

ArkRogue ships with a zero-dependency local browser UI for selecting stages, operator stats, squads, relics, and theme options with live validation and hot stage switching:

1. **Prepare & extract**: Install the Microsoft Visual C++ x64 runtime, let your local Arknights PC client finish its hot update, and extract the [Windows x64 portable package](https://github.com/seeastar/arkrogue/releases/tag/v0.3.0-rc.1).
2. **First-time setup / hot-update sync**: Double-click `arkrogue-setup.cmd` (or run `./arkrogue.cmd setup` in PowerShell) to auto-detect official / Bilibili clients and fetch the verified standalone `unity-runtime-v1` archive; after an official game hot update or ArkRogue upgrade, close any resident window and re-run it once to refresh materials.
3. **Launch & play**: Double-click `arkrogue-ui.cmd` (or run `./arkrogue.cmd ui`), click **Start resident window** at the top, configure your stage and squad, and start playing. When a battle ends, switch stages immediately in the same window.

See [Browser Web UI](docs/guide/web-ui.md) for details.

| Stage picker, variant diff & box preview | Operators & stat tuning |
| :---: | :---: |
| ![Stage picker, emergency/DLC1 diff, and map box preview](docs/assets/web-ui-stage.png) | ![Operators and stat tuning](docs/assets/web-ui-operators.png) |
| **Squads, relics & advanced options** | **Action replay (save, share & reproduce)** |
| ![Squads, relics, and advanced options](docs/assets/web-ui-relics.png) | ![Action replay dialog](docs/assets/web-ui-replay.jpg) |

## Key features

- **Six themes** — Configure difficulty, development nodes, squads, and relics. Theme options include hallucinations in IS1, light and dice in IS2, collapsal paradigms in IS3, ideas in IS4, seasonal effects in IS5, and weather and parts in IS6. See [theme rules and examples](docs/guide/battle-spec.md#主题规则与示例) for coverage.
- **Interactive map preview & variant diff**: Inspect full map tiles, devices, and box positions right in the stage picker, with clear diffs across map variants and high-grade replacements.
- **Fine-grained RNG control**: Hand-pick per-fragment random spawns (`random_spawns`), special enemy events, box layouts, random-target relic recipients, and fixed seeds for reproducible testing.
- **Per-operator stat tuning & live effect estimates**: Customize elite, level, potential, trust, skill mastery, and module level with live base-stat preview; the pre-battle panel automatically estimates dynamic bonuses (such as Chalice, Voucher, and layer/resource-scaled coppers).
- **Save, share & reproduce IS stages and actions**: Automatically keeps recent manual runs with permanent pinning; inspect or export Markdown action timelines, load any run's full pre-battle setup back into the UI, or export/import a single `.replay.json` bundle to share and replay exact setups and actions across machines after compatibility checks (shared between Web UI and CLI; see [action replays](docs/guide/web-ui.md#操作回放)).
- **Resident stage switching & JSON presets**: Reuse one standalone battle window across successive stages, save local browser presets, and import/export standard `arkrogue-spec-v1` JSON.
- **CLI, headless acceleration & AI integration**: Full CLI workflow, multi-instance headless execution, embedded Lua 5.4 tactic replay/verification, strategy tasks, and AI Skill authoring.

## Headless acceleration & performance summary

ArkRogue supports high-fidelity headless culling, unlocked frame pacing, resident stage switching, and multi-instance concurrency (all independently configurable via [runtime configuration](docs/guide/runtime-config.md)). Measured on AMD Ryzen 7 8845H (8C/16T, 32 GB RAM, Windows 11) against the `1×` real-time baseline of `30 frames/s`:

- **Default `client` mode (full Unity client loop, exact frame-for-frame parity)**: Battle-only throughput reaches `107–525 frames/s` on a single headless instance (Grade-16 combat / idle run, `3.6×–17.5×`), and `507–2,345 frames/s` across 8 instances (`16.9×–78.2×`).
- **Explicit `--deterministic` mode (sliced ticking for large sweeps)**: Reaches `286–1,584 frames/s` (`9.6×–52.8×`) on a single instance and `1,588–11,187 frames/s` (`52.9×–372.9×`) across 8 instances; final clears should still be verified under default `client` mode.

For the full benchmark tables (cold start, cross-stage switching, CPU/RAM usage) and optimization details, see [Runtime configuration · Performance benchmarks](docs/guide/runtime-config.md#性能实测参考).

## CLI quick reference

If you prefer the command line or automation scripts, run from the extracted directory:

~~~powershell
./arkrogue.cmd setup
./arkrogue.cmd serve --topic rogue_6 --detach
./arkrogue.cmd session status --json
# Wait until state_name is EnvironmentReady, then submit stages in the same window
./arkrogue.cmd start examples/rogue6-normal.json
./arkrogue.cmd session quit
~~~

For a one-off battle without a resident session, run `./arkrogue.cmd run examples/rogue6-normal.json` (IS5 example: `examples/rogue5-normal.json`). Pass `--state` consistently if using a custom state directory.

### Catalog discovery & drafting

Run `./arkrogue.cmd catalog topics` to list built-in themes and `./arkrogue.cmd status --json` to see which catalogs are available in the current state directory. Replace `rogue_6` in `./arkrogue.cmd catalog topic --topic rogue_6 --json` with the desired theme ID to inspect its schema and catalog extensions.

~~~powershell
./arkrogue.cmd catalog stages --topic rogue_6 --query 猎犬病原
./arkrogue.cmd catalog operators --query 维什戴尔
./arkrogue.cmd draft --topic rogue_6 --stage ro6_n_1_2 --op 维什戴尔:3 --out battle.json --validate
./arkrogue.cmd validate battle.json
~~~

See [Battle configuration](docs/guide/battle-spec.md) · [CLI reference](docs/guide/cli.md) for full details.

### CLI strategy workflows & Lua tactics

Beyond manual play, the CLI provides an end-to-end toolkit for exploring and verifying single-stage clears:

- **Offline pre-battle analysis**: `brief` (map, waves, and stat panels), `range` (offline tile coverage search), and `calc` (DPS, survival, DP, and skill timing estimates).
- **Scouting & embedded Lua 5.4 execution**: `scout` records empty-run contact frames; `lua run` executes sandboxed tactic scripts in the native Player and exports human-readable step guides.
- **Report inspection & verification**: `lua inspect` / `diff` diagnose runs and divergences, `lua sweep` runs concurrent headless parameter sweeps, and `lua verify` checks standard-render and ±N-frame jitter stability.
- **Strategy task archive**: `new` / `try` / `search` / `show` / `verify` / `export` / `resume` track candidates and evidence per task (`./arkr.cmd resume <task>` works offline).

An AI-generated 3-operator clear example for IS6 Grade-16 emergency `ro6_e_3_7` is included in [examples/ro6-e-3-7-3op-heyak/](examples/ro6-e-3-7-3op-heyak/README.md) (Ho'olheyak + Wang + `char_1052_kalts2`, 0 permanent loss, 0 deaths). Because it manually overrides the dual spike-box layout (`trap_322_shrbox`), it may not be reproducible under the same RNG seed in the official game and is provided solely as an AI workflow demonstration:

~~~powershell
# High-speed headless deterministic replay with report and step guide output
./arkrogue.cmd lua run examples/ro6-e-3-7-3op-heyak/strategy.lua --spec examples/ro6-e-3-7-3op-heyak/spec.json --headless --deterministic --speed-scale 100 --out .local/ro6-3op-report.json --guide-out .local/ro6-3op-guide.md
# 1x headed standard-render playback
./arkrogue.cmd lua run examples/ro6-e-3-7-3op-heyak/strategy.lua --spec examples/ro6-e-3-7-3op-heyak/spec.json --speed-scale 1
~~~

See [CLI reference · Strategy tasks](docs/guide/cli.md#攻略任务) and [AI Skill guide](skills/arkrogue/SKILL.md) for details.

## Connect your own tools

- [Local UI integration](docs/integration/automation.md#自己做上层-ui): a desktop app or a local backend for a web UI can call the CLI to explore the catalog, validate a setup, start a battle, and display its state.
- [Install the AI Skill](docs/integration/automation.md#安装-ai-skill) to draft a setup using your catalog. For example: “Prepare and validate `ro6_n_1_2` with Wiš’adel (维什戴尔) using skill 3. Ask about missing details that affect the battle. Do not start it.”
- [Experimental battle timelines](docs/development/battle-axis.md) verify authored deployment sequences separately from a resident session.

The CLI is available as `arkrogue` or `arkr`. It also accepts a frozen `arkrogue-battle-input-v1` document. It does not simulate an entire IS run, support story stages or other game modes, or ship a standalone desktop app (the built-in UI is served in a local browser). [Player API](docs/integration/protocol-v1.md) · [Specification schema](schemas/cli/battle-spec.schema.json) · [Architecture](ARCHITECTURE.md)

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

## Acknowledgements

- [ArkFramework](https://github.com/wuyu8512/ArkFramework) and [SimPool](https://github.com/xiqwqxi/SimPool): inspired several runtime optimization ideas in this project.

## License and Disclaimer

Project code is licensed under **AGPL-3.0-or-later** with an additional permission under section 7. See [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY.md](THIRD_PARTY.md).

ArkRogue is an independent community research tool made available free of charge, and is not an official product of Hypergryph. Its maintainers do not operate it commercially. Integrated Strategies centers on full run-level exploration and deck-building; this project is scoped to single-stage low-spec clear exploration and strategy verification under fixed inputs, and does not implement or plan to implement full IS runs, story stages, or other game modes as a substitute for playing the official game.

This repository and its releases contain no Arknights client files, game assets, or data snapshots. Use only a lawfully obtained client and do not distribute locally extracted game data. This project's license covers only its own code and grants no rights in Arknights or Unity; any commercial use or activity involving game content that violates rights holders' terms is solely the responsibility of the user. Rights holders with removal or compliance requests may contact the maintainers via [GitHub Issues](https://github.com/seeastar/arkrogue/issues) or the channels listed in [NOTICE](NOTICE).
