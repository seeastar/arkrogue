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

1. **Prepare & extract**: Install the Microsoft Visual C++ x64 runtime, let your local Arknights PC client finish its hot update, and extract the [Windows x64 portable package](https://github.com/seeastar/arkrogue/releases/tag/v0.2.0-rc.1).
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
- **CLI & AI / automation integration**: Full CLI workflow, AI Skill authoring, and experimental battle-timeline verification.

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

For a validated stage, use a [strategy task](docs/guide/cli.md#攻略任务) to compare Lua tactics, inspect events and verify a clear. Start with `./arkr.cmd new pot6 --spec battle.json --goal win --allow delay`. Run `./arkr.cmd try pot6 --script plan.lua --params base.json` to start a battle. Use `./arkr.cmd resume pot6` to inspect progress offline.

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
