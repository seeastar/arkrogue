# 命令手册

所有命令支持 `--help`。在 PowerShell 中使用 `arkrogue.cmd` 或 `arkr.cmd`。

## 命令参数

### 全局参数

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--state <目录>` | 路径 | 见“数据目录” | 指定材料、缓存、运行目录和归档根目录，可放在子命令前或后 |

### 1. `setup` — 初始化客户端材料与运行环境

```powershell
arkrogue setup [--client <目录>] [--unity-runtime <目录或ZIP>] [--no-download]
```

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `--client <目录>` | 否 | 路径 | 自动探测 | 指定官方 PC 客户端目录（须含 `Arknights.exe`、游戏二进制与元数据） |
| `--unity-runtime <路径>` | 否 | 路径 | 复用已校验缓存 | 导入本地空白 Unity `2021.3.39f1` Built Player 目录或归档 ZIP 并校验 SHA-256 |
| `--no-download` | 否 | 开关 | `false` | 禁止在缺少缓存时联网下载 Unity 运行包 |

已有安装若需要补齐新版目录，沿用原来的 `--state` 运行 `setup`，可从已有固定材料生成缺失的目录数据。不要仅因 ArkRogue 升级就另建 state。客户端探测与热更复用条件见[客户端与材料兼容](client-compatibility.md)。

### 2. `status`、`catalog` 与 `draft`

```powershell
arkrogue status [--json]
arkrogue catalog topics [--json]
arkrogue catalog topic [<主题编号>] --json
arkrogue catalog <类别> [--topic <主题编号>] [--query <关键词>] [--limit <条数>] [--json]
arkrogue catalog operators --profession caster --position RANGED --query 法术 --limit 10
arkrogue catalog operator <干员名称或编号> [--level 等级] [--mastery 0至3] [--module 编号或名称[:等级]] [--json]
arkrogue catalog stage <关卡编号或名称> [--topic <主题编号>] [--full] [--json]
arkrogue draft --stage ro6_n_1_2 --op 维什戴尔:3 --out battle.json --validate
```

`status` 显示数据目录、启用的材料、Unity 运行时、已注册与已构建主题和常驻会话。它可以在初始化前运行。

`catalog topic` 返回主题 Schema、界面字段和扩展目录类别。`stages`、`stage`、`operators`、`relics`、`squads` 是通用类别。主题 5 和主题 6 均提供 `exploration`，主题 6 另提供 `scraps`。只有一个可用主题时可以省略 `--topic`。查询公共干员目录不需要指定主题。

列表目录支持按编号、名称或说明匹配关键词。多个词须同时匹配，英文忽略大小写。`--limit` 在筛选后限制返回条数，分组目录按组限制。关卡详情中，`--full` 加入可读取的完整波次、路线和地图数据。

`operators` 可按 `--profession`（如 `sniper`、`caster`）、`--position`（`MELEE`、`RANGED`、`ALL`）过滤。关键词可匹配特性、满练天赋、最高等级技能说明与模组名，`matched_in` 标明命中项。职业模板可直接用模板编号查询。

`catalog operators --json` 的 `attributes` 取最高精英阶段满级基础值，含生命、攻防、法抗、费用、阻挡、攻速、基础与有效攻击间隔和再部署时间，缺少面板时为 `null`。它不含信赖、潜能、模组和入场加成。每项 `skills[]` 提供最高等级的 `sp_type`、`sp_type_name`、`initial_sp`、`sp_cost`、`duration`、`duration_mode`、渲染后的 `description` 和原始 `blackboard`。列表文本只展开命中技能的初始技力、消耗与持续方式。

`operator` 默认使用最高精英阶段、满级、技能最高可用专精、潜能 1、信赖 200、无模组。指定模组省略等级时取最高级。JSON 含各级模组改写、基础面板与技能数据。范围格需匹配当前版本的缓存。旧版索引由公共目录自动重建。

`draft` 接受以下参数，`run` 和 `start` 的快捷入口也使用同一组战斗参数。

| 参数 | 含义 |
| --- | --- |
| `--stage` | 必填，原版关卡编号或唯一普通难度名称 |
| `--op` | 至少填写一次，可使用 `干员:技能序号` |
| `--topic`、`--squad` | 主题编号与分队编号或名称 |
| `--relic` | 藏品编号或名称，可重复，可使用 `藏品:层数` |
| `--level`、`--mastery`、`--module`、`--trust` | 队伍默认练度。模组可填 `0`、`max` 或包含 `id` 和 `level` 的 JSON 对象 |
| `--seed` | 随机种子 |
| `--out` | 将生成的规格保存为文件，省略时输出规格 JSON |
| `--validate` | 追加战前校验。校验失败时退出码为 1 |
| `--json` | 与 `--validate` 合用时输出 `spec` 和 `validation` 两个字段 |

### 3. `validate` — 校验单场规格并预览生效摘要

```powershell
arkrogue validate <spec.json> [--json] [--strict]
```

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `spec` | 是 | 路径 | — | `arkrogue-spec-v1` 规格 JSON 文件路径 |
| `--json` | 否 | 开关 | `false` | 输出 `valid`、`errors`、`warnings`、`hints`、`summary`、`battle_input`。默认打印中文分级报告 |
| `--strict` | 否 | 开关 | `false` | 有生效警告时退出码为 `1`，并保留完整报告 |

`valid` 表示规格无阻断错误。脚本应使用 `--json` 读取字段，并根据命令退出码判断严格模式是否通过。阻断错误存在时，`summary` 与 `battle_input` 为 `null`。

### 4. `run` — 运行单场战斗并在结束后退出

```powershell
arkrogue run (<spec.json> | --frozen <battle-input.json> | --stage <关卡> --op <干员[:技能]>) [选项...]
```

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `spec` | 三个入口之一 | 路径 | — | 入口 1：`arkrogue-spec-v1` 规格 JSON 文件（与 `--frozen` 互斥） |
| `--frozen <路径>` | 三个入口之一 | 路径 | — | 入口 2：已冻结的 `arkrogue-battle-input-v1` JSON（不可叠加下方规格覆盖参数） |
| `--stage <ID或名称>` | 否 | 字符串 | 沿用规格 | 覆盖规格中的 `stage`（重置为 `{"id": "<值>"}`） |
| `--level <值>` | 否 | 整数或 `max` | 沿用规格 | 覆盖所有干员的 `level` |
| `--mastery <整数>` | 否 | 整数 (`0`–`3`) | 沿用规格 | 覆盖所有干员的 `mastery` |
| `--module <值>` | 否 | `0`、`max` 或 JSON 对象 | 沿用规格 | 覆盖所有干员的 `module`，如 `0`、`max` 或 `'{"id":"uniequip_002_...","level":3}'` |
| `--trust <整数>` | 否 | 整数 (`0`–`200`) | 沿用规格 | 覆盖所有干员的 `trust` |
| `--seed <整数>` | 否 | 整数 (`0`–`2147483646`) | 沿用规格 | 覆盖随机种子 `seed` |
| `--strict` | 否 | 开关 | `false` | 有生效警告时拒绝开战并返回 `1` |
| `--dry-run` | 否 | 开关 | `false` | 只校验输入并打印完整报告 |
| `--json` | 否 | 开关 | `false` | 空跑或校验拒绝时，以 JSON 输出完整报告 |
| `--headless` | 否 | 开关 | `false` | 后台静音运行，自动结算，与 `--review-result` 互斥 |
| `--speed-scale <倍率>` | 否 | 小数 | `1` | 战斗时间倍率，范围为 1 到 32，允许单独用于有窗模式 |
| `--review-result` | 否 | 开关 | `false` | 战败或结算时保留原版结算界面，等待在窗口中手动确认 |

规格预检会编译本场输入。冻结文件预检核对格式、大小和材料身份，并列出文件中的设置。资源准备和 Player 的运行检查在正式开战时执行。

快捷开战示例。

```powershell
arkrogue run --stage ro6_n_1_2 --op 维什戴尔:3
```

### 5. `serve` — 启动常驻 Player 等待多场提交

```powershell
arkrogue serve [--detach] [--topic <主题编号>] [--spec <spec.json> | --frozen <battle-input.json>] [--headless | --review-result] [--speed-scale <倍率>]
```

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `--spec <路径>` | 否 | 路径 | 不立即开战 | 启动后立即以该规格文件开始第一场（与 `--frozen` 互斥） |
| `--frozen <路径>` | 否 | 路径 | 不立即开战 | 启动后立即以该冻结输入开始第一场（与 `--spec` 互斥） |
| `--detach` | 否 | 开关 | `false` | 后台启动，打印 `listening` 后返回。日志路径见事件的 `log` 字段 |
| `--headless` | 否 | 开关 | `false` | 后台静音运行，自动结算，与 `--review-result` 互斥 |
| `--speed-scale <倍率>` | 否 | 小数 | `1` | 战斗时间倍率，范围为 1 到 32，允许单独用于有窗模式 |
| `--review-result` | 否 | 开关 | `false` | 保留结算画面等待窗口确认 |

例如，运行 `arkrogue serve --topic rogue_6 --detach --headless --speed-scale 16` 后，用 `arkrogue session status --json` 查看 `headless` 和 `speed_scale`。这两个值表示启动配置，后续各场沿用。场景加载、暂停和清理期间不加速，实际耗时取决于机器性能与关卡。

无头模式优先使用 Unity 无图形设备模式。如果公共环境初始化失败且日志明确报告图形设备不兼容，宿主会改用隐藏窗口重试一次。战斗结束后按原版胜负归档，可以在结算动画结束前清理，此时记录中的 `presentation_complete` 为 `false`。无头模式不会覆盖已有的代理作战记录。

常驻 Player 在启动时绑定主题。同一主题可以连续换关。已构建多个主题时，启动空闲会话用 `--topic` 选定主题。

### 6. `start` — 向常驻 Player 提交下一场战斗

```powershell
arkrogue start (<spec.json> | --frozen <battle-input.json> | --stage <关卡> --op <干员[:技能]>) [--pid <PID>] [--strict] [--dry-run] [--json]
```

| 参数 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| `--pid <PID>` | 否 | 正整数 | 目标常驻 Player 的进程 PID。省略时查找当前数据目录下唯一的常驻会话 |
| `spec` | 三个入口之一 | 路径 | 提交的 `arkrogue-spec-v1` 规格文件（与 `--frozen` 互斥） |
| `--frozen <路径>` | 三个入口之一 | 路径 | 提交的冻结 `arkrogue-battle-input-v1` 文件 |
| `--strict` | 否 | 开关 | 有生效警告时拒绝提交并返回 `1` |
| `--dry-run` | 否 | 开关 | 只校验输入，可省略 `--pid` |
| `--json` | 否 | 开关 | 空跑或校验拒绝时，以 JSON 输出完整报告 |

### 7. `session` — 管理托管会话生命周期

```powershell
arkrogue session [--pid <PID>] <status | end | restart | quit> [--json]
```

| 子动作 / 参数 | 说明 |
| --- | --- |
| `--pid <PID>` | 目标 Player 进程 PID，需与 `run` 或 `serve` 使用相同的 `--state`。省略时查找当前数据目录下唯一的常驻会话 |
| `status` | 刷新并返回 Player 宿主当前会话状态 |
| `end` | 结束当前战斗，归档结果并使 Player 回到 `EnvironmentReady` |
| `restart` | 按当前场次配置重新开始本场战斗 |
| `quit` | 结束仍在运行的战斗，退出 Player 并释放数据目录租约 |
| `--json` | 输出 JSON（`session` 默认即输出 JSON） |


### 8. `brief` 与 `scout` — 战前简报与空过侦察

```powershell
arkrogue brief ro6_n_1_2 --json
arkrogue brief examples/rogue6-normal.json --summary --out .local/brief.json
arkrogue scout examples/rogue6-normal.json --sample-interval 15 --out .local/scout.json
arkrogue scout battle-input.json --pid 12345 --json
```

两个命令都接受单场规格或冻结输入，按文件中的 `schema` 区分。默认在终端输出完整 JSON。指定 `--out` 时写入文件并显示路径，同时加 `--json` 可以在终端也显示完整内容。

`brief --summary` 在终端只显示 Markdown 摘要，可与 `--out` 联用保存完整 JSON。`tactical_summary` 汇总装置、特殊地块、敌人和波次。高防和高法抗分别按防御至少 1000、法抗至少 50 分类。装置按预置等级估算基础属性，未知数值留空。地图下方的费用行列出初始费用、上限、自然回费、部署上限和生命。摘要不超过 3072 字节，内容过长时合并相同装置、缩短描述或省略部分条目，完整数据保留在 JSON 中。

`brief` 只读取本地材料。仅提供关卡编号时使用关卡原始数据，不带编队与本场加成。也可用 `编号@变体序号` 选择替换地图。使用规格或冻结输入时先校验配置与材料身份。[简报格式](../../schemas/cli/stage-briefing.schema.json)中，`economy.base` 是关卡选项，`effective` 计入规格初始费用覆盖和可识别的入场修正，`modifiers` 与 `notes` 记录来源和估算限制。缺少关卡选项时 `economy` 为 `null`。敌我面板的 `base_attack_time` 和 `attack_interval` 分别为基础间隔和按当前面板攻速估算的间隔，单位为秒。

- `map.ascii` 从地图顶部开始显示。`tiles`、`devices` 和 `routes` 使用左下角为原点的行列坐标。装置列表保留隐藏候选及其别名，可结合波次动作判断出现条件。
- `waves` 保留片段和动作编号，应用已选的随机出怪与隐藏组。`timeline` 按每秒 30 帧、基础移速和路径节点之间的直线距离估算。未确定的随机候选不计入峰值，路径终点时间不能用作实测进门时间。
- `panels` 根据关卡覆盖、干员养成与能静态折算的入场效果估算属性。详见 `scope` 和 `unmodeled_effects`。独立 Player 初始化时缓存原版攻击范围模板，缺少匹配模板时范围格为 `null`。无法确认的首领阶段总数同样留空。

`scout` 启动独立无头 Player，默认使用 16 倍速，可用 `--speed-scale` 指定 1 到 32 的倍率。指定 `--pid` 后使用空闲的同主题无头常驻 Player，沿用其启动倍率。侦察不提交玩家操作。每隔 `--sample-interval` 个逻辑帧采样一次敌人位置，默认间隔为 15。战斗自然失败也会返回完整结果。

[侦察报告](../../schemas/cli/scout-report.schema.json)保存在本场归档旁，文件名以 `.scout.json` 结尾。`events` 记录原版事件帧，`samples` 记录定期位置，`snapshots` 保存进门、倒地、敌人模式改变和终局等关键时刻的状态。同名单位用 `instance_uid` 区分。对照 `snapshot_sha256`、`pid` 和 `session` 可确认报告属于哪一场。

#### 离线站位查询 `range`

~~~powershell
arkrogue range find examples/rogue6-normal.json --op 克洛丝:1 --cover-route 0 --limit 5
arkrogue range check <规格> --op 克洛丝:1 --row 1 --col 7 --dir left --json
~~~

两个命令接受与 `brief` 相同的来源，支持 `--json`。优先使用编队练度、技能与模组。队外干员按目录默认练度和一技能计算，可用 `--op 干员:技能序号` 与 `--module 名称或编号[:等级]` 指定。方向为 `up`、`right`、`down`、`left`。坐标从左下角起算，行向上、列向右。

- `check` 返回普攻和技能覆盖格、范围内的装置及各路线覆盖格数。只检查地块部署类型与禁放标记。路线按声明节点间直线穿过的格子估算，传送不连线。实际寻路、占位、索敌、溅射与弹射需另行验证。
- `find` 支持重复指定 `--cover 行,列`、`--cover-route 普通路线序号`（从 0 开始，每条至少覆盖一格）、`--avoid 行,列`、`--avoid-device 名称或编号或别名`。同名装置全部避开。默认 `--scope both` 要求普攻、技能各自满足全部条件，也可选 `normal` 或 `skill`。按指定路线或全部声明路线覆盖的不同格数排序，两种状态取较小值。`--limit` 默认 20。
- 只有明确的常驻模组覆盖才改变基础范围。遇到 `dynamic_range_warnings` 时用 Lua 的 `api.in_attack_range` 复核。推演可用 `--range-id` 同时替换两种模板，或重复使用 `--extra-tiles 行,列` 增加朝右时的相对格，负值写作 `--extra-tiles=-1,3`。缺少匹配模板时停止计算。

### 9. `lua` — Native 内嵌 Lua 5.4 战术脚本与复验

```powershell
arkrogue lua run strategy.lua --spec examples/rogue6-normal.json --headless --speed-scale 16 --out .local/lua-report.json --guide-out .local/guide.md
arkrogue lua verify .local/lua-report.json --spec examples/rogue6-normal.json --standard-render --jitter-frames 3 --samples 5 --seeds 101,202 --json
```

`lua run` 将脚本路径与 SHA-256 交由 Native Player 内嵌的受限 Lua 5.4 沙箱执行，支持主协程剧本（`main()`）、`spawn()`、`when()` 并行触发器及合法原版操作（`deploy`、`skill`、`withdraw`、`interact_device`、`paused_batch`）。战后在本场归档旁落盘 `.lua.json` [Lua 战报](../../schemas/cli/lua-report.schema.json)，包含 `failure_diagnosis`、`executed_axis` 与 `human_steps`，并可通过 `--guide-out` 导出人类可读 Markdown 作业。

`lua verify` 将 `executed_axis`（及可选 ±N 帧微扰变体）编译为确定性帧回放脚本，支持标准渲染模式终验（`--standard-render`）、操作微扰采样（`--jitter-frames` / `--samples`）与多随机种子验证（`--seeds`）。

## 输出与排查

### 输出与退出码

- **标准输出（`stdout`）**：`validate` 和 `--dry-run` 默认打印中文报告，使用 `--json` 时输出结构化数据。正常的 `start` 返回一次 JSON 提交结果；`run` / `serve` 的生命周期事件见下方。战前摘要和进度发往 `stderr`。`start` / `run` 被校验拒绝时，完整报告也在 `stderr`；需要机器可读报告时加 `--json`。
- **生命周期事件**：
  - `run` 输出 `{"event": "ready", "pid": ..., "session": ...}` 和 `{"event": "finished", "pid": ..., "session": ..., "record": "..."}`。
  - `serve` 启动后输出 `{"event": "listening", "pid": ..., "state": ...}`。
  - `serve --detach` 的 `listening` 事件还包含 `log` 字段，后台日志位于 `<state>/cache/cli-sessions/`。
- **退出码**：`0` 成功，`1` 校验拒绝或运行失败，`2` 命令行参数错误，`130` 用户中断（`Ctrl+C`）。材料、文件和运行失败沿用 `stderr` 的 `arkrogue-diagnostic-v1` JSON 诊断。

### 常见问题速查

| 现象 / 报错关键词 | 原因与处理 |
| --- | --- |
| `当前数据目录没有已启用的材料，请执行 arkrogue setup` | 当前 `--state` 尚未初始化，或 `start`/`run` 与 `setup` 指向了不同的 `--state` 目录 |
| `缺少已校验的 Unity 运行时` | 尚未导入匹配的 Unity `2021.3.39f1` 组件；执行 `arkrogue setup --unity-runtime <目录或ZIP>` |
| `在当前数据目录找不到 Player <PID> 的 CLI 会话` | `start` 或 `session` 传入的 `--state` 与 `serve`/`run` 不一致，或对应宿主已退出 |
| `未找到运行中的常驻 Player` / `发现多个常驻 Player` | 核对 `--state`。没有常驻会话时先运行 `serve --detach`，有多个候选时根据提示传入 `--pid` |
| `--pause-on-start 需要 --enable-control` | 自动暂停依赖控制管道，补上 `--enable-control` 即可 |
| `冻结输入不能叠加快捷规格参数` | 使用 `--frozen` 时不可同时传 `--stage`/`--level`/`--mastery`/`--module`/`--trust`/`--seed` |
| `数据目录正在使用中` / 租约冲突 | 已有 `setup`/`run`/`serve` 持有该 `--state`；待原操作完成，或对不再需要的常驻会话执行 `session quit` 后重试。不必为解除冲突重建材料 |


观察和控制见[自动化](../integration/automation.md)。

## 作战轴

这是实验入口。支持 `axis` 的源码构建提供独立 Player 的部署轴预检、回放与比较；它不使用 `serve + start`。[作战轴说明](../development/battle-axis.md)区分仅手操样例、双模式所需的代理参考数据和 Windows 实机验收边界。
