# ArkRogue

ArkRogue 在 Windows x64 上用独立 Player 运行《明日方舟》集成战略单场战斗，当前支持主题 6「沉沦者的黑流树海」，以及主题 2「水月与深蓝之树」、主题 3「探索者的银凇止境」、主题 4「萨卡兹的无终奇语」、主题 5「岁的界园志异」（实验性）。项目面向固定输入条件（编队、练度、藏品与初始状态），用于探究与验证单关的低配通关方案、打法复盘与操作边界。用 `serve` 打开一次战斗窗口，再用 `start` 逐场提交同一主题的关卡，可手动验证或只读观察。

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

1. **准备与解压**：确保本机《明日方舟》PC 客户端已完成热更新并已安装 Microsoft Visual C++ x64 运行组件，解压 [Windows x64 便携包](https://github.com/seeastar/arkrogue/releases/tag/v0.3.0-rc.1)。
2. **首次初始化 / 热更新同步**：双击目录中的 `arkrogue-setup.cmd`（或在 PowerShell 执行 `./arkrogue.cmd setup`），自动探测官服 / B 服客户端并拉取校验独立的 `unity-runtime-v1` 运行包；官方游戏热更新或版本升级后，先退出常驻窗口再双击一次即可同步材料。
3. **打开界面并开战**：双击目录中的 `arkrogue-ui.cmd`（或运行 `./arkrogue.cmd ui`）打开浏览器，点击顶部「启动常驻窗口」，选好主题、关卡与编队后点击「开始战斗」；打完自动回到就绪态，直接换关续打。

详细操作见 [浏览器配置界面指南](docs/guide/web-ui.md)。

![ArkRogue 浏览器配置界面](docs/assets/web-ui.jpg)

## 核心功能一览

- **五主题单场支持**：完整覆盖主题 6「沉沦者的黑流树海」（难度、黑流/天气、零件、追猎、DLC1），并支持主题 2「水月与深蓝之树」、主题 3「探索者的银凇止境」、主题 4「萨卡兹的无终奇语」与主题 5「岁的界园志异」（实验性，覆盖难度强化、结局与地图隐藏组联动、主题专属机制与成长树）。
- **可视化地图预览与变种对比**：选关即见完整地形地块与装置/宝箱点位，支持直观对比不同地图版本、高难换图或追猎/DLC 改版的装置与刷怪差异。
- **局内随机变量可控**：支持按波次片段手选随机刷怪（`random_spawns`）、特殊敌人事件、宝箱摆放、随机目标藏品受益干员及固定随机种子，便于精准复现打法。
- **单干员练度微调与实时加成换算**：可独立调整每名干员的精英化、等级、潜能、信赖、技能专精与模组等级并实时预览基础面板；右侧战前确认区自动校验并实时换算动态加成（如金酒之杯、鲍老板的凭证、叠层/资源驱动通宝等）。
- **常驻窗口热切关与预设互通**：独立战斗窗口一次启动、同进程无限切关；支持浏览器本地预设库及标准 `arkrogue-spec-v1` JSON 导入/导出。
- **命令行与 AI / 自动化接入**：提供完整 CLI、无头高速与多实例并发、内嵌 Lua 5.4 战术脚本复验、攻略任务归档及 AI Skill 辅助配队与解题。

## 性能实测参考

测试环境：AMD Ryzen 7 8845H（8 核 16 线程 / 32 GB RAM，Windows 11）。默认 **`client` 模式**完整运行 Unity 客户端循环，单实例 `1×` 有头 / `1×` 无头 / 全速无头终局结果与精确逻辑帧数完全一致；显式 **`--deterministic` 模式**开启游戏内置确定性分支，适合大网格高速粗筛（最终打法建议用默认 `client` 复验）。指标格式为 **等效倍速（帧/ms）**（按 30 FPS 逻辑帧换算，`1×` 实时对应 `0.030 帧/ms`）；多实例按并发总吞吐折算；CPU（占全部 16 逻辑核比例）与内存为受测 `ArkRoguePlayer.exe` 进程组常驻运行期采样（内存取峰值）。

**轻载空跑**：`ro6_n_1_2`（`hp=999` 空脚本自然结算，`client` 4,061 帧 / `deterministic` 4,062 帧 ≈ 135.4 秒）

| 运行模式                            | 仅战斗                     | 含加载与关闭资源              | 跨关连续切换（常驻）            | CPU 占用（均 / 峰）   | 内存峰值        |
| ------------------------------- |:-----------------------:|:---------------------:|:---------------------:|:---------------:|:-----------:|
| 单实例 `1×` 有头（`client`）           | `1.00× (0.030 帧/ms)`    | `0.85× (0.025 帧/ms)`  | `0.92× (0.028 帧/ms)`  | `2.5% / 17.3%`  | `1.28 GiB`  |
| 单实例 `1×` 无头（`client`）           | `1.00× (0.030 帧/ms)`    | `0.85× (0.026 帧/ms)`  | `0.93× (0.028 帧/ms)`  | `1.3% / 17.0%`  | `1.27 GiB`  |
| 单实例全速无头（`client` 默认）            | `17.49× (0.525 帧/ms)`   | `4.68× (0.140 帧/ms)`  | `9.42× (0.283 帧/ms)`  | `7.1% / 18.6%`  | `1.38 GiB`  |
| 4 实例全速无头（`client` 默认）           | `54.64× (1.639 帧/ms)`   | `13.23× (0.397 帧/ms)` | `29.99× (0.900 帧/ms)` | `27.0% / 50.0%` | `5.56 GiB`  |
| 8 实例全速无头（`client` 默认）           | `78.18× (2.345 帧/ms)`   | `21.38× (0.641 帧/ms)` | `42.10× (1.263 帧/ms)` | `46.2% / 83.3%` | `11.11 GiB` |
| 单实例 `100×` 无头（`deterministic`）  | `52.81× (1.584 帧/ms)`   | `5.17× (0.155 帧/ms)`  | `12.17× (0.365 帧/ms)` | `3.6% / 12.5%`  | `1.60 GiB`  |
| 4 实例 `100×` 无头（`deterministic`） | `210.01× (6.300 帧/ms)`  | `16.29× (0.489 帧/ms)` | `43.19× (1.296 帧/ms)` | `15.4% / 53.7%` | `6.35 GiB`  |
| 8 实例 `100×` 无头（`deterministic`） | `372.90× (11.187 帧/ms)` | `26.02× (0.781 帧/ms)` | `72.86× (2.186 帧/ms)` | `29.8% / 88.3%` | `12.62 GiB` |

**难 16 实战**：`ro6_e_3_7`（难 16 紧急四人编队通关，`client` 5,449 帧 ≈ 181.6 秒 / `deterministic` 5,608 帧 ≈ 186.9 秒，含 40 次 Lua 操作）

| 运行模式                            | 仅战斗                   | 含加载与关闭资源              | 跨关连续切换（常驻）            | CPU 占用（均 / 峰）    | 内存峰值        |
| ------------------------------- |:---------------------:|:---------------------:|:---------------------:|:----------------:|:-----------:|
| 单实例 `1×` 有头（`client`）           | `0.99× (0.030 帧/ms)`  | `0.87× (0.026 帧/ms)`  | `0.93× (0.028 帧/ms)`  | `7.3% / 18.4%`   | `1.54 GiB`  |
| 单实例 `1×` 无头（`client`）           | `1.00× (0.030 帧/ms)`  | `0.88× (0.026 帧/ms)`  | `0.94× (0.028 帧/ms)`  | `3.1% / 14.1%`   | `1.46 GiB`  |
| 单实例全速无头（`client` 默认）            | `3.58× (0.107 帧/ms)`  | `2.48× (0.074 帧/ms)`  | `3.02× (0.090 帧/ms)`  | `8.4% / 17.5%`   | `1.57 GiB`  |
| 4 实例全速无头（`client` 默认）           | `11.13× (0.334 帧/ms)` | `7.65× (0.229 帧/ms)`  | `9.95× (0.299 帧/ms)`  | `34.8% / 77.7%`  | `6.15 GiB`  |
| 8 实例全速无头（`client` 默认）           | `16.92× (0.507 帧/ms)` | `11.76× (0.353 帧/ms)` | `15.07× (0.452 帧/ms)` | `62.5% / 100.0%` | `12.37 GiB` |
| 单实例 `100×` 无头（`deterministic`）  | `9.55× (0.286 帧/ms)`  | `4.08× (0.122 帧/ms)`  | `6.85× (0.206 帧/ms)`  | `7.4% / 15.2%`   | `1.75 GiB`  |
| 4 实例 `100×` 无头（`deterministic`） | `32.11× (0.963 帧/ms)` | `13.29× (0.399 帧/ms)` | `22.34× (0.670 帧/ms)` | `31.6% / 50.8%`  | `6.97 GiB`  |
| 8 实例 `100×` 无头（`deterministic`） | `52.94× (1.588 帧/ms)` | `20.82× (0.625 帧/ms)` | `37.21× (1.116 帧/ms)` | `62.0% / 95.4%`  | `13.87 GiB` |

**核心加速优化说明**（所有优化项均可通过 [运行优化配置](docs/guide/runtime-config.md) 独立开关）：

- **高保真无头裁剪与解锁帧率（默认 `client` 模式）**：隐藏窗口运行，关闭全部渲染相机，跳过音频中间件与 Spine 网格及纯外观时间轴（保留全部骨骼几何变换与事件，`1×` 实战平均 CPU 从 `7.3%` 降至 `3.1%`），并解除帧率上限全速推进完整 Unity 60Hz 固定步长循环。
- **确定性分片推帧与战斗期 GC 抑制（显式 `--deterministic`）**：高速粗筛模式下绕过常规渲染步调，采用原生手动分片直接推进多帧逻辑，并在战斗期间抑制托管堆 GC 停顿以换取极限吞吐。
- **原生直调与批量状态读取**：内嵌 Lua 5.4 运行时原生直调状态与操作接口，合并干员/敌人事件采集并在同帧复用查询结果，显著压低脚本交互开销。
- **常驻热切关与多实例并发池**：同进程复用已初始化的 Unity 运行环境避免重复冷启动，按运行配置指纹自动隔离常驻池，配合多进程并发将总吞吐扩展至多核。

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

用 `./arkrogue.cmd catalog topics` 查看可用主题，用 `./arkrogue.cmd catalog topic --topic rogue_6 --json`（或 `--topic rogue_5`）查看主题 Schema 与扩展目录。主题 6 规则见 [黑流树海规则](docs/development/topics/rogue-6.md)，主题 5 规则见 [岁的界园志异规则](docs/development/topics/rogue-5.md)。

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
