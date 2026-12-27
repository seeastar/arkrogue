# ArkRogue

ArkRogue runs single Arknights Integrated Strategies battles in a standalone Player on Windows x64. Supported themes are IS6 and IS5 (experimental). Built around fixed input conditions (squad, operator stats, relics, and starting state), it is intended for exploring and verifying low-spec clear setups, strategy reviews, and execution margins on individual stages. Start the Player once with `serve`, then use `start` to run successive stages from the same theme in the same window, either manually or in read-only observation mode.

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
2. **First-time setup**: Open PowerShell in the extracted folder and run `./arkrogue.cmd setup` once (auto-detects official / Bilibili clients and fetches the verified standalone `unity-runtime-v1` archive; re-run once when upgrading from an older version to populate the IS5 catalog).
3. **Launch & play**: Double-click `arkrogue-ui.cmd` (or run `./arkrogue.cmd ui`), click **Start resident window** at the top, configure your stage and squad, and start playing. When a battle ends, switch stages immediately in the same window.

See [Browser Web UI](docs/guide/web-ui.md) for details.

![ArkRogue Browser Web UI](docs/assets/web-ui.jpg)

## Key features

- **Dual-theme single-battle support**: Full IS6 (Black Forest: difficulty, blackflow/weather, scraps, hunting variants, DLC1) plus experimental IS5 (Sui: grades 0–18, automatic high-grade map swaps, coppers & gilds, all 56 wraths, candle holders, sky zones, and developments).
- **Interactive map preview & variant diff**: Inspect full map tiles, devices, and box positions right in the stage picker, with clear diffs across map variants and high-grade replacements.
- **Fine-grained RNG control**: Hand-pick per-fragment random spawns (`random_spawns`), special enemy events, box layouts, random-target relic recipients, and fixed seeds for reproducible testing.
- **Per-operator stat tuning & live effect estimates**: Customize elite, level, potential, trust, skill mastery, and module level with live base-stat preview; the pre-battle panel automatically estimates dynamic bonuses (such as Chalice, Voucher, and layer/resource-scaled coppers).
- **Resident stage switching & JSON presets**: Reuse one standalone battle window across successive stages, save local browser presets, and import/export standard `arkrogue-spec-v1` JSON.
- **CLI, headless acceleration & AI integration**: Full CLI workflow, multi-instance headless execution, embedded Lua 5.4 tactic replay/verification, strategy tasks, and AI Skill authoring.

## Performance benchmark

Measured on AMD Ryzen 7 8845H (8C/16T, 32 GB RAM, Windows 11). Every run was verified to match the `1×` headed baseline in both outcome and exact logical frame count. Format is **effective speedup (frames/ms)** at the 30 FPS logical tick rate (`1×` real-time = `0.030 f/ms`); multi-instance rows report aggregate throughput; CPU (percentage of all 16 logical threads) and peak memory reflect the resident `ArkRoguePlayer.exe` process group.

**Idle run**: `ro6_n_1_2` (`hp=999`, empty Lua script to natural finish, 4,062 frames ≈ 135.4 s)

| Mode | Battle only | Cold start (load + battle + exit) | Cross-stage switch (resident) | CPU (avg / peak) | Peak RAM |
| --- | :---: | :---: | :---: | :---: | :---: |
| Single `1×` headed | `1.00× (0.030 f/ms)` | `0.84× (0.025 f/ms)` | `0.93× (0.028 f/ms)` | `7.2% / 24.2%` | `1.28 GiB` |
| Single `1×` headless | `1.00× (0.030 f/ms)` | `0.84× (0.025 f/ms)` | `0.93× (0.028 f/ms)` | `1.2% / 23.3%` | `1.26 GiB` |
| Single `100×` headless | `57.34× (1.720 f/ms)` | `5.12× (0.154 f/ms)` | `13.36× (0.401 f/ms)` | `4.1% / 13.1%` | `1.61 GiB` |
| 4× `100×` headless | `219.41× (6.582 f/ms)` | `16.02× (0.481 f/ms)` | `46.28× (1.388 f/ms)` | `15.8% / 52.3%` | `6.38 GiB` |
| 8× `100×` headless | `407.73× (12.232 f/ms)` | `26.38× (0.791 f/ms)` | `76.08× (2.282 f/ms)` | `29.4% / 96.5%` | `12.52 GiB` |

**Grade-16 combat**: `ro6_e_3_7` (4-operator zero-loss clear, 5,608 frames ≈ 186.9 s, 40 Lua actions)

| Mode | Battle only | Cold start (load + battle + exit) | Cross-stage switch (resident) | CPU (avg / peak) | Peak RAM |
| --- | :---: | :---: | :---: | :---: | :---: |
| Single `1×` headed | `1.00× (0.030 f/ms)` | `0.87× (0.026 f/ms)` | `0.95× (0.028 f/ms)` | `14.3% / 35.8%` | `1.61 GiB` |
| Single `1×` headless | `1.00× (0.030 f/ms)` | `0.88× (0.027 f/ms)` | `0.95× (0.028 f/ms)` | `3.0% / 15.8%` | `1.53 GiB` |
| Single `100×` headless | `9.31× (0.279 f/ms)` | `3.97× (0.119 f/ms)` | `7.36× (0.221 f/ms)` | `7.1% / 16.5%` | `1.78 GiB` |
| 4× `100×` headless | `34.57× (1.037 f/ms)` | `13.27× (0.398 f/ms)` | `24.01× (0.720 f/ms)` | `29.0% / 62.2%` | `6.99 GiB` |
| 8× `100×` headless | `56.78× (1.703 f/ms)` | `21.23× (0.637 f/ms)` | `39.22× (1.176 f/ms)` | `57.9% / 100.0%` | `13.81 GiB` |

**Key optimizations behind the speedup**:

- **Headless visual & audio culling**: Runs in a hidden window with the main battle camera disabled, skipping pure-visual Spine skeleton updates and audio playback (cutting average `1×` combat CPU from `14.3%` to `3.0%`).
- **Manual sliced ticking & battle-time GC suppression**: Advances logical ticks directly in native slices without waiting on render-frame pacing, while suppressing managed GC pauses during active battles.
- **Native direct calls & batched state reads**: Embedded Lua 5.4 invokes battle state/action primitives directly in native code, merging operator/enemy event capture and reusing per-frame queries.
- **Resident stage switching & multi-instance pool**: Reuses initialized Unity processes across stages to amortize cold-start overhead, and scales aggregate throughput across CPU cores with concurrent headless workers.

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
# High-speed headless replay with report and step guide output
./arkrogue.cmd lua run examples/ro6-e-3-7-3op-heyak/strategy.lua --spec examples/ro6-e-3-7-3op-heyak/spec.json --headless --speed-scale 100 --out .local/ro6-3op-report.json --guide-out .local/ro6-3op-guide.md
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

## License and Disclaimer

Project code is licensed under **AGPL-3.0-or-later** with an additional permission under section 7. See [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY.md](THIRD_PARTY.md).

ArkRogue is an independent community research tool made available free of charge, and is not an official product of Hypergryph. Its maintainers do not operate it commercially. Integrated Strategies centers on full run-level exploration and deck-building; this project is scoped to single-stage low-spec clear exploration and strategy verification under fixed inputs, and does not implement or plan to implement full IS runs, story stages, or other game modes as a substitute for playing the official game.

This repository and its releases contain no Arknights client files, game assets, or data snapshots. Use only a lawfully obtained client and do not distribute locally extracted game data. This project's license covers only its own code and grants no rights in Arknights or Unity; any commercial use or activity involving game content that violates rights holders' terms is solely the responsibility of the user. Rights holders with removal or compliance requests may contact the maintainers via [GitHub Issues](https://github.com/seeastar/arkrogue/issues) or the channels listed in [NOTICE](NOTICE).
