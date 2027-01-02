# ArkRogue

ArkRogue 在 Windows x64 上用独立 Player 运行《明日方舟》集成战略单场战斗，内置全部六期主题。主题 1 至 5 目前为实验性支持。你可以固定编队、练度、藏品与入场状态，验证低配通关方案、复盘打法或观察战斗。用 `serve` 打开一次窗口，再用 `start` 连续提交同一主题的关卡。

[English](README.en.md) · [浏览器界面](docs/guide/web-ui.md) · [两场快速上手](docs/guide/getting-started.md) · [客户端兼容性](docs/guide/client-compatibility.md) · [战斗配置](docs/guide/battle-spec.md) · [文档导航](docs/README.md)

> [!NOTE]
> **运行边界与安全说明**
> 
> - **只读客户端**：仅以只读方式读取本机《明日方舟》PC 客户端文件与注册表键位偏好，绝不修改官方客户端目录。
> - **不碰官方进程与内存**：在独立 Player 进程中离线运行单场战斗，不注入、不附加、不读写任何运行中的官方游戏进程或内存。
> - **不碰账号与网络进度**：无需登录游戏账号，不连接官方游戏服务器，也不会读写或影响任何官方账号进度。
> - **数据隔离**：提取的材料副本、缓存与战斗记录均写入本项目独立的数据目录。

## 三步开箱即用（浏览器界面）

ArkRogue 内置零依赖的本机浏览器配置界面，无需编写 JSON 即可可视化完成选关、编队、练度调整、常驻窗口启停与连续切关：

1. **准备与解压**：确保本机《明日方舟》PC 客户端已完成热更新并已安装 Microsoft Visual C++ x64 运行组件，解压 [Windows x64 便携包](https://github.com/seeastar/arkrogue/releases/tag/v0.4.0-rc.1)。
2. **首次初始化 / 热更新同步**：双击目录中的 `arkrogue-setup.cmd`（或在 PowerShell 执行 `./arkrogue.cmd setup`），自动探测官服 / B 服客户端并拉取校验独立的 `unity-runtime-v1` 运行包；官方游戏热更新或版本升级后，先退出常驻窗口再双击一次即可同步材料。
3. **打开界面并开战**：双击目录中的 `arkrogue-ui.cmd`（或运行 `./arkrogue.cmd ui`）打开浏览器，点击顶部「启动常驻窗口」，选好主题、关卡与编队后点击「开始战斗」；打完自动回到就绪态，直接换关续打。

详细操作见 [浏览器配置界面指南](docs/guide/web-ui.md)。

| 选关、改版差异与地图宝箱预览 | 干员与练度配置 |
| :---: | :---: |
| ![选关、紧急/DLC1 改版差异与地图宝箱预览](docs/assets/web-ui-stage.png) | ![干员与练度配置](docs/assets/web-ui-operators.png) |
| **分队、藏品与高级配置** | **操作回放（保存、分享与复现）** |
| ![分队、藏品与高级配置](docs/assets/web-ui-relics.png) | ![操作回放弹窗](docs/assets/web-ui-replay.jpg) |

## 核心功能一览

- **六个主题的单场配置**：按主题选择难度、成长节点、分队和藏品，还可设置傀影的幻觉、水月的灯火与骰子、银凇的坍缩范式、萨卡兹的构想、界园的岁时、树海的天气与零件。各主题的适用范围见[主题规则与示例](docs/guide/battle-spec.md#主题规则与示例)。
- **可视化地图预览与变种对比**：选关即见完整地形地块与装置/宝箱点位，支持直观对比不同地图版本、高难换图或追猎/DLC 改版的装置与刷怪差异。
- **局内随机变量可控**：支持按波次片段手选随机刷怪（`random_spawns`）、特殊敌人事件、宝箱摆放、随机目标藏品受益干员及固定随机种子，便于精准复现打法。
- **单干员练度微调与实时加成换算**：可独立调整每名干员的精英化、等级、潜能、信赖、技能专精与模组等级并实时预览基础面板；右侧战前确认区自动校验并实时换算动态加成（如金酒之杯、鲍老板的凭证、叠层/资源驱动通宝等）。
- **肉鸽关卡与操作的保存、分享与复现**：手打结束自动留存最近战局并支持永久收藏；可查看或导出 Markdown 操作轴、一键载入战前配置复用，也可导出/导入单个 `.replay.json` 回放包跨设备分享，经兼容性校验后即可复现同条件关卡与操作流程（网页与命令行共用回放库，详见 [操作回放](docs/guide/web-ui.md#操作回放)）。
- **常驻窗口热切关与预设互通**：独立战斗窗口一次启动、同进程无限切关；支持浏览器本地预设库及标准 `arkrogue-spec-v1` JSON 导入/导出。
- **命令行与 AI / 自动化接入**：提供完整 CLI、无头高速与多实例并发、内嵌 Lua 5.4 战术脚本复验、攻略任务归档及 AI Skill 辅助配队与解题。

## 无头加速与性能简报

ArkRogue 支持高保真无头裁剪、帧率解锁、常驻热切关与多实例并发（所有优化项均可通过 [运行优化配置](docs/guide/runtime-config.md) 独立开关）。在 Ryzen 7 8845H（8 核 16 线程 / 32 GB RAM，Windows 11）上，对比 `1×` 实时基准 `30 帧/s`：

- **默认 `client` 模式（完整 Unity 客户端循环，终局与逻辑帧严格一致）**：无头单实例仅战斗实测 `107–525 帧/s`（难 16 实战 / 轻载空跑，`3.6×–17.5×`），8 实例并发可达 `507–2,345 帧/s`（`16.9×–78.2×`）。
- **显式 `--deterministic` 模式（确定性分片推帧，适合大网格高速粗筛）**：单实例可达 `286–1,584 帧/s`（`9.6×–52.8×`），8 实例并发可达 `1,588–11,187 帧/s`（`52.9×–372.9×`）；最终打法建议用默认 `client` 模式复验。

完整的单/多实例、冷启动与跨关切换实测数据、CPU/内存占用及优化原理解析见 [运行优化配置 · 性能实测参考](docs/guide/runtime-config.md#性能实测参考)。

## 命令行快速用法

如果偏好命令行或需要自动化脚本，在便携包目录打开 PowerShell：

```powershell
./arkrogue.cmd setup
./arkrogue.cmd serve --topic rogue_6 --detach
./arkrogue.cmd session status --json
# 等待 state_name 为 EnvironmentReady 后提交关卡；结束后换配置即可同窗口切关
./arkrogue.cmd start examples/rogue6-normal.json
./arkrogue.cmd session quit
```

只打一场、不保留常驻会话时可直接运行 `./arkrogue.cmd run examples/rogue6-normal.json`（主题 5 示例见 `examples/rogue5-normal.json`）。有自定义数据目录的用户始终沿用 `--state`。

### 查询目录与编写配置

用 `./arkrogue.cmd catalog topics` 查看内置主题，运行 `./arkrogue.cmd status --json` 查看当前数据目录已构建的主题。将 `./arkrogue.cmd catalog topic --topic rogue_6 --json` 中的 `rogue_6` 换成目标主题编号，即可查看配置字段和扩展目录。

```powershell
./arkrogue.cmd catalog stages --topic rogue_6 --query 猎犬病原
./arkrogue.cmd catalog operators --query 维什戴尔
./arkrogue.cmd draft --topic rogue_6 --stage ro6_n_1_2 --op 维什戴尔:3 --out battle.json --validate
./arkrogue.cmd validate battle.json
```

更多命令与字段说明见 [战斗配置](docs/guide/battle-spec.md) · [命令手册](docs/guide/cli.md)。

### CLI 攻略研究与 Lua 战术复现

除手动试打外，CLI 还提供完整的单关攻略研究与验证链路：

- **战前离线调研**：`brief`（地图、波次与面板简报）、`range`（离线站位覆盖查询）、`calc`（DPS、生存、费用与技力估算）。
- **空过侦察与 Lua 控轴**：`scout` 录制空过接敌帧；`lua run` 在原生内嵌 Lua 5.4 沙箱中执行战术脚本并导出可读作业步骤。
- **战报精查与复验**：`lua inspect` / `diff` 分析战报与分叉，`lua sweep` 多实例并发扫参，`lua verify` 执行标准渲染与 ±N 帧微扰复验。
- **攻略任务归档**：`new` / `try` / `search` / `show` / `verify` / `export` / `resume` 按任务目录留档比较候选，便携包与源码均可用 `./arkr.cmd resume <任务名>` 离线恢复查看。

仓库附带了一份由 AI 工作流生成的 `ro6_e_3_7`（难 16 紧急「圆石技艺」）三人特解轴示例（[examples/ro6-e-3-7-3op-heyak/](examples/ro6-e-3-7-3op-heyak/README.md)，霍尔海雅 + 望 + 凯尔希·思衡托，0 永久损失、0 阵亡）。该示例手动调整了双刺箱设置，在原游戏相同随机数下可能无法复刻，仅作 AI 工作流效果测试演示：

```powershell
# 无头确定性高速复现并导出战报与作业步骤
./arkrogue.cmd lua run examples/ro6-e-3-7-3op-heyak/strategy.lua --spec examples/ro6-e-3-7-3op-heyak/spec.json --headless --deterministic --speed-scale 100 --out .local/ro6-3op-report.json --guide-out .local/ro6-3op-guide.md
# 有头 1× 标准渲染观看完整打法
./arkrogue.cmd lua run examples/ro6-e-3-7-3op-heyak/strategy.lua --spec examples/ro6-e-3-7-3op-heyak/spec.json --speed-scale 1
```

完整流程与参数见 [命令手册 · 攻略任务](docs/guide/cli.md#攻略任务) 与 [AI Skill 说明](skills/arkrogue/SKILL.md)。

## 接入自己的工具

- [接入本地 UI](docs/integration/automation.md#自己做上层-ui)：桌面程序或网页的同机后端可以用 CLI 查目录、校验配置、启动战斗和显示状态。
- [安装 AI Skill](docs/integration/automation.md#安装-ai-skill)：让 AI 按实际目录填配置。例如：「用维什戴尔三技能打 `ro6_n_1_2`。只生成并校验配置，关键缺项先问我，不要开战。」
- [实验性作战轴](docs/development/battle-axis.md)用于独立验证预编的部署序列。

命令名为 `arkrogue`，简写为 `arkr`。CLI 也接受冻结的单场输入 `arkrogue-battle-input-v1`。项目仅覆盖集成战略单场战斗，不包含完整肉鸽探索、主线或其他玩法；界面通过本机浏览器提供，不附带独立桌面客户端。[Player 接口](docs/integration/protocol-v1.md) · [规格定义](schemas/cli/battle-spec.schema.json) · [架构](ARCHITECTURE.md)

## 从源码构建

需要 Python 3.12、Windows x64 MSVC、Windows SDK 和 MinHook 1.3.4。LZ4AK 解码器另需 Rust 的 Windows MSVC 工具链。

```powershell
python -m pip install --no-deps -r src/arkrogue/release/requirements.lock
python -m pip install --no-deps -e .
powershell.exe -NoProfile -File ./src/arkrogue/player/native/build.ps1 -MinHookDir "<minhook-1.3.4 目录>"
powershell.exe -NoProfile -File ./src/arkrogue/materials/formats/build_lz4ak.ps1
python -m arkrogue catalog topics
```

默认从 `.local/installation/minhook/minhook-1.3.4` 读取 MinHook 源码，使用默认路径时可省略 `-MinHookDir`。便携包中可使用 `dependencies/sources/minhook-1.3.4`。默认输出为 `.local/installation/player/ArkRoguePlayer.exe`，可用 `-Python` 与 `-OutputDir` 分别指定 Python 解释器和输出目录。完整便携包和材料读取依赖准备方式见[构建说明](docs/development/build-and-release.md)。

## 致谢

- [ArkFramework](https://github.com/wuyu8512/ArkFramework) 与 [SimPool](https://github.com/xiqwqxi/SimPool)：在运行优化思路方面提供了启发。

## 许可与声明

本项目自有代码采用 **AGPL-3.0-or-later**，并附带 AGPL 第 7 条附加许可，详见 [LICENSE](LICENSE)、[NOTICE](NOTICE) 与 [THIRD_PARTY.md](THIRD_PARTY.md)。

本项目为独立社区研究工具，免费公开，不是鹰角网络的官方产品，维护者不通过本项目开展商业运营。集成战略的核心体验在于完整的局外探索与构筑；本项目仅用于单关固定条件下的低配通关探究与打法验证，不实现也不计划实现完整肉鸽探索、主线或其他游戏模式，不能替代官方游戏游玩。

本仓库及发布包不包含《明日方舟》客户端、游戏资源或数据快照。请仅使用合法获取的客户端，勿分发本地提取的游戏数据。本项目许可仅覆盖自有代码，不授予《明日方舟》或 Unity 的任何权利；任何结合游戏内容进行的商业使用或违反权利人条款的行为，须由使用者自行承担全部责任。权利人如有移除或合规相关请求，请通过 [GitHub Issues](https://github.com/seeastar/arkrogue/issues) 或 [NOTICE](NOTICE) 中的渠道联系维护者核查处理。
