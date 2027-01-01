# ArkRogue

ArkRogue runs single Arknights Integrated Strategies battles in a standalone Player on Windows x64. Supported themes are IS6, plus IS2, IS3, IS4, and IS5 (experimental). Built around fixed input conditions (squad, operator stats, relics, and starting state), it is intended for exploring and verifying low-spec clear setups, strategy reviews, and execution margins on individual stages. Start the Player once with `serve`, then use `start` to run successive stages from the same theme in the same window, either manually or in read-only observation mode.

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

![ArkRogue Browser Web UI](docs/assets/web-ui.jpg)

## Key features

- **Five-theme single-battle support**: Full IS6 (Black Forest: difficulty, blackflow/weather, scraps, hunting variants, DLC1) plus experimental IS2 (Mizuki), IS3 (Sami), IS4 (Sarkaz), and IS5 (Sui) covering grades, relic/map hidden-group linkage, theme mechanics, and development trees.
- **Interactive map preview & variant diff**: Inspect full map tiles, devices, and box positions right in the stage picker, with clear diffs across map variants and high-grade replacements.
- **Fine-grained RNG control**: Hand-pick per-fragment random spawns (`random_spawns`), special enemy events, box layouts, random-target relic recipients, and fixed seeds for reproducible testing.
- **Per-operator stat tuning & live effect estimates**: Customize elite, level, potential, trust, skill mastery, and module level with live base-stat preview; the pre-battle panel automatically estimates dynamic bonuses (such as Chalice, Voucher, and layer/resource-scaled coppers).
- **Resident stage switching & JSON presets**: Reuse one standalone battle window across successive stages, save local browser presets, and import/export standard `arkrogue-spec-v1` JSON.
- **CLI, headless acceleration & AI integration**: Full CLI workflow, multi-instance headless execution, embedded Lua 5.4 tactic replay/verification, strategy tasks, and AI Skill authoring.

## Performance benchmark

Measured on AMD Ryzen 7 8845H (8C/16T, 32 GB RAM, Windows 11). The default **`client` mode** runs the full Unity client loop, and single-instance `1×` headed, `1×` headless, and unlocked headless runs match in both outcome and exact logical frame count; explicit **`--deterministic` mode** enables the game's built-in deterministic branch for high-throughput grid sweeps (final clears should be verified under default `client`). Format is **effective speedup (frames/ms)** at the 30 FPS logical tick rate (`1×` real-time = `0.030 f/ms`); multi-instance rows report aggregate throughput; CPU (percentage of all 16 logical threads) and peak memory reflect the resident `ArkRoguePlayer.exe` process group.

**Idle run**: `ro6_n_1_2` (`hp=999`, empty Lua script to natural finish; `client` 4,061 frames / `deterministic` 4,062 frames ≈ 135.4 s)

| Mode | Battle only | Cold start (load + battle + exit) | Cross-stage switch (resident) | CPU (avg / peak) | Peak RAM |
| --- | :---: | :---: | :---: | :---: | :---: |
| Single `1×` headed (`client`) | `1.00× (0.030 f/ms)` | `0.85× (0.025 f/ms)` | `0.92× (0.028 f/ms)` | `2.5% / 17.3%` | `1.28 GiB` |
| Single `1×` headless (`client`) | `1.00× (0.030 f/ms)` | `0.85× (0.026 f/ms)` | `0.93× (0.028 f/ms)` | `1.3% / 17.0%` | `1.27 GiB` |
| Single unlocked headless (`client` default) | `17.49× (0.525 f/ms)` | `4.68× (0.140 f/ms)` | `9.42× (0.283 f/ms)` | `7.1% / 18.6%` | `1.38 GiB` |
| 4× unlocked headless (`client` default) | `54.64× (1.639 f/ms)` | `13.23× (0.397 f/ms)` | `29.99× (0.900 f/ms)` | `27.0% / 50.0%` | `5.56 GiB` |
| 8× unlocked headless (`client` default) | `78.18× (2.345 f/ms)` | `21.38× (0.641 f/ms)` | `42.10× (1.263 f/ms)` | `46.2% / 83.3%` | `11.11 GiB` |
| Single `100×` headless (`deterministic`) | `52.81× (1.584 f/ms)` | `5.17× (0.155 f/ms)` | `12.17× (0.365 f/ms)` | `3.6% / 12.5%` | `1.60 GiB` |
| 4× `100×` headless (`deterministic`) | `210.01× (6.300 f/ms)` | `16.29× (0.489 f/ms)` | `43.19× (1.296 f/ms)` | `15.4% / 53.7%` | `6.35 GiB` |
| 8× `100×` headless (`deterministic`) | `372.90× (11.187 f/ms)` | `26.02× (0.781 f/ms)` | `72.86× (2.186 f/ms)` | `29.8% / 88.3%` | `12.62 GiB` |

**Grade-16 combat**: `ro6_e_3_7` (4-operator clear; `client` 5,449 frames ≈ 181.6 s / `deterministic` 5,608 frames ≈ 186.9 s, 40 Lua actions)

| Mode | Battle only | Cold start (load + battle + exit) | Cross-stage switch (resident) | CPU (avg / peak) | Peak RAM |
| --- | :---: | :---: | :---: | :---: | :---: |
| Single `1×` headed (`client`) | `0.99× (0.030 f/ms)` | `0.87× (0.026 f/ms)` | `0.93× (0.028 f/ms)` | `7.3% / 18.4%` | `1.54 GiB` |
| Single `1×` headless (`client`) | `1.00× (0.030 f/ms)` | `0.88× (0.026 f/ms)` | `0.94× (0.028 f/ms)` | `3.1% / 14.1%` | `1.46 GiB` |
| Single unlocked headless (`client` default) | `3.58× (0.107 f/ms)` | `2.48× (0.074 f/ms)` | `3.02× (0.090 f/ms)` | `8.4% / 17.5%` | `1.57 GiB` |
| 4× unlocked headless (`client` default) | `11.13× (0.334 f/ms)` | `7.65× (0.229 f/ms)` | `9.95× (0.299 f/ms)` | `34.8% / 77.7%` | `6.15 GiB` |
| 8× unlocked headless (`client` default) | `16.92× (0.507 f/ms)` | `11.76× (0.353 f/ms)` | `15.07× (0.452 f/ms)` | `62.5% / 100.0%` | `12.37 GiB` |
| Single `100×` headless (`deterministic`) | `9.55× (0.286 f/ms)` | `4.08× (0.122 f/ms)` | `6.85× (0.206 f/ms)` | `7.4% / 15.2%` | `1.75 GiB` |
| 4× `100×` headless (`deterministic`) | `32.11× (0.963 f/ms)` | `13.29× (0.399 f/ms)` | `22.34× (0.670 f/ms)` | `31.6% / 50.8%` | `6.97 GiB` |
| 8× `100×` headless (`deterministic`) | `52.94× (1.588 f/ms)` | `20.82× (0.625 f/ms)` | `37.21× (1.116 f/ms)` | `62.0% / 95.4%` | `13.87 GiB` |

**Key optimizations behind the speedup** (each toggleable via [runtime configuration](docs/guide/runtime-config.md)):

- **High-fidelity headless culling & unlocked FPS (default `client` mode)**: Runs in a hidden window with all cameras disabled, skips audio middleware plus Spine mesh and pure-visual timelines (preserving all bone geometry and events; cutting average `1×` combat CPU from `7.3%` to `3.1%`), and unlocks frame rate pacing over the full fixed-step 60 Hz Unity loop.
- **Deterministic sliced ticking & battle-time GC suppression (explicit `--deterministic`)**: Advances logical ticks directly in native slices without render-frame pacing while suppressing managed GC pauses during active battles for maximum sweep throughput.
- **Native direct calls & batched state reads**: Embedded Lua 5.4 invokes battle state/action primitives directly in native code, merging operator/enemy event capture and reusing per-frame queries.
- **Resident stage switching & multi-instance pool**: Reuses initialized Unity processes across stages to amortize cold-start overhead, isolates pools by runtime-option fingerprint, and scales aggregate throughput across CPU cores.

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

Use `./arkrogue.cmd catalog topics` to list available themes and `./arkrogue.cmd catalog topic --topic rogue_6 --json` (or `--topic rogue_5`) for theme schemas and extension catalogs. See [IS6 rules](docs/development/topics/rogue-6.md) and [IS5 rules](docs/development/topics/rogue-5.md).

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
