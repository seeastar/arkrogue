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
arkrogue catalog operators --ids char_124_kroos,char_1035_wisdel --include skills,talents --compact --json
arkrogue catalog operators --spec battle.json --include skills,talents,modules --json
arkrogue catalog operator <干员名称或编号> [--level 等级] [--mastery 0至3] [--module 编号或名称[:等级]] [--json]
arkrogue catalog stage <关卡编号或名称> [--topic <主题编号>] [--full] [--json]
arkrogue draft --stage ro6_n_1_2 --op 维什戴尔:3 --out battle.json --validate
```

`status` 显示数据目录、启用的材料、Unity 运行时、已注册与已构建主题和常驻会话。它可以在初始化前运行。

`catalog topic` 返回主题 Schema、界面字段和扩展目录类别。`stages`、`stage`、`operators`、`relics`、`squads` 是通用类别。主题 5 和主题 6 均提供 `exploration`，主题 6 另提供 `scraps`。只有一个可用主题时可以省略 `--topic`。查询公共干员目录不需要指定主题。

`catalog operator token_10057_svash2_eagle3 --json` 可直接查询召唤物的最高阶段满级基础属性、天赋和技能。`catalog operator` 查询干员时和 `brief --roster-options` 都会列出关联的 `tokens`。部署目标是原表提示，部署位标志缺失时 `consumes_deploy_limit` 为 `null`。技能的 `can_manual_stop` 表示描述中是否明确提到可手动停止，`ammo_count` 提供能从技能参数识别的弹药数。实战以手牌、技能状态和部署检查为准。

使用 `--ids` 或 `--spec` 时，`catalog operators` 按输入顺序返回每名干员的 `catalog operator` 详情。`--ids` 接受编号或唯一名称，拼写接近时提示候选，重名时需改用编号。`--spec` 只提取编队成员与职业模板，沿用目录默认练度。要查看实际出战配置，请使用 `validate` 或 `brief`。固定编队查询不能与关键词、职业、位置筛选合用。

`--include` 选择技能、天赋、模组栏目，默认包含全部。`--compact` 省略范围格、技能与天赋的原始参数，只保留各模组最高级的说明与可用性。JSON 输入文件可用普通路径或带 `@` 前缀的路径，PowerShell 中建议写成 `--spec '@battle.json'`。模组对象与费用事件数组也可存入文件，例如 `--module module.json` 或 `--events '@events.json'`。

列表目录支持按编号、名称或说明匹配关键词。多个词须同时匹配，英文忽略大小写。`--limit` 在筛选后限制返回条数，分组目录按组限制。关卡详情中，`--full` 加入可读取的完整波次、路线和地图数据。

`operators` 可按 `--profession`（如 `sniper`、`caster`）、`--position`（`MELEE`、`RANGED`、`ALL`）过滤。关键词按 `structured_tag`（干员 `tagList`）→ `description_fallback`（档案、特性、满练天赋、最高等级技能说明、模组名与描述）→ `blackboard`（上述参数的键值与数值）顺序检索，`matched_in` 标明命中项，`match_source` 标明本次查询最深回退的来源层。职业模板可直接用模板编号查询。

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
| `--speed-scale <倍率>` | 否 | 小数 | `1` | 战斗时间倍率，范围为 1 到 100，允许单独用于有窗模式 |
| `--review-result` | 否 | 开关 | `false` | 战败或结算时保留原版结算界面，等待在窗口中手动确认 |

规格预检会编译本场输入。冻结文件预检核对格式、大小和材料身份，并列出文件中的设置。资源准备和 Player 的运行检查在正式开战时执行。

快捷开战示例。

```powershell
arkrogue run --stage ro6_n_1_2 --op 维什戴尔:3
```

### 5. `serve` — 启动常驻 Player 等待多场提交

```powershell
arkrogue serve [--detach [--count N]] [--topic <主题编号>] [--spec <spec.json> | --frozen <battle-input.json>] [--headless | --review-result] [--speed-scale <倍率>]
```

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `--spec <路径>` | 否 | 路径 | 不立即开战 | 启动后立即以该规格文件开始第一场（与 `--frozen` 互斥） |
| `--frozen <路径>` | 否 | 路径 | 不立即开战 | 启动后立即以该冻结输入开始第一场（与 `--spec` 互斥） |
| `--detach` | 否 | 开关 | `false` | 后台启动，打印 `listening` 后返回。日志路径见事件的 `log` 字段 |
| `--headless` | 否 | 开关 | `false` | 后台静音运行，自动结算，与 `--review-result` 互斥 |
| `--speed-scale <倍率>` | 否 | 小数 | `1` | 战斗时间倍率，范围为 1 到 100，允许单独用于有窗模式 |
| `--review-result` | 否 | 开关 | `false` | 保留结算画面等待窗口确认 |

例如，运行 `arkrogue serve --topic rogue_6 --detach --headless --speed-scale 16` 后，用 `arkrogue session status --json` 查看 `headless` 和 `speed_scale`。这两个值表示启动配置，后续各场沿用。场景加载、暂停和清理期间不加速，实际耗时取决于机器性能与关卡。

无头模式默认在隐藏窗口中静音运行，保留 Unity 图形设备，关闭战斗主相机。战斗结束后按原版胜负自动归档，可以在结算动画结束前清理，此时记录中的 `presentation_complete` 为 `false`。无头模式不会覆盖已有的代理作战记录。

同一数据目录支持最多 16 个运行实例。`arkrogue serve --topic rogue_6 --headless --speed-scale 16 --detach --count 2` 同时启动两个常驻实例。`--count` 取 1 至 16，须配合 `--detach`，不能同时指定 `--spec` 或 `--frozen`。单实例返回原有事件，多实例返回 `sessions` 数组。用 `status --json` 查看每个 PID 的主题、倍率、无头模式和运行目录。用 `session --pid <PID> quit` 退出单个实例，或用 `session quit --all` 关闭当前数据目录下所有常驻实例并查看逐个结果。运行期间可以继续开战，安装和清理须等全部实例退出。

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

`scout` 启动独立无头 Player，默认使用 16 倍速，可用 `--speed-scale` 指定 1 到 100 的倍率。指定 `--pid` 后使用空闲的同主题无头常驻 Player，沿用其启动倍率。侦察不提交玩家操作。每隔 `--sample-interval` 个逻辑帧采样一次敌人位置，默认间隔为 15。战斗自然失败也会返回完整结果。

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

#### 指定编队与实测接敌时间

`brief <规格> --summary --roster-options` 展开本场练度已解锁的技能与可选模组。摘要列出每个模组最高可用等级的属性总加成，并标明生效的特性或天赋改写。用 `--out` 保存完整简报，可在 `roster_options[].modules[].levels[]` 查看逐级详情。`range find` 和 `range check` 支持 `--scout <侦察报告>` 和可重复的 `--target-enemy <编号或名称>`。使用同一关卡和地图变体的侦察数据。覆盖片段按采样间隔估计，以进门帧或战斗结束为上限。累计帧数按敌人分别求和。带侦察数据时默认按 `target_frames` 排序，也可用 `--sort-by peak_enemies` 或 `--sort-by route_tiles`。空过轨迹不包含部署、阻挡和技能造成的变化。

`calc` 读取规格或简报。伤害类型默认物理，可用 `--damage-type arts` 或 `true` 指定法术或真实伤害。以下示例中的单位需出现在输入面板中。

~~~powershell
arkrogue calc dps .local/brief.json --op <干员> --enemy <敌人> --window 20
arkrogue calc survival .local/brief.json --op <干员> --enemy <敌人> --healer <治疗干员> --duration 20
arkrogue calc cost .local/brief.json --events .local/events.json
arkrogue calc skill .local/brief.json --op <干员> --deploy-at 10 --waves 18-21,35-40
~~~

费用事件接受 JSON 数组或文件，如 `[{"type":"deploy","id":"桃金娘","at":0}]`。时间单位为秒。战术计算基于面板估算，动态增益、弹药消耗和实际索敌需要在战斗中核实。

### 9. `lua` — Native 内嵌 Lua 5.4 战术脚本与复验

```powershell
arkrogue lua run strategy.lua --spec examples/rogue6-normal.json --headless --speed-scale 16 --out .local/lua-report.json --guide-out .local/guide.md
arkrogue lua verify .local/lua-report.json --spec examples/rogue6-normal.json --standard-render --jitter-frames 3 --samples 5 --seeds 101,202 --json
```

`lua run` 将脚本路径与 SHA-256 交由 Native Player 内嵌的受限 Lua 5.4 沙箱执行，支持主协程剧本（`main()`）、`spawn()`、`when()` 并行触发器及合法原版操作（`deploy`、`skill`、`withdraw`、`interact_device`、`paused_batch`）。战后在本场归档旁落盘 `.lua.json` [Lua 战报](../../schemas/cli/lua-report.schema.json)，包含 `failure_diagnosis`、`executed_axis` 与 `human_steps`，并可通过 `--guide-out` 导出人类可读 Markdown 作业。

`lua verify` 将 `executed_axis`（及可选 ±N 帧微扰变体）编译为确定性帧回放脚本，支持标准渲染模式终验（`--standard-render`）、操作微扰采样（`--jitter-frames` / `--samples`）与多随机种子验证（`--seeds`）。

#### 参数、实验账本与战报分析

`lua run` 支持 `--params <JSON对象或文件>`、`--param 名称=值`（可重复）和 `--max-instructions <整数>`（单逻辑帧最大 Lua 指令数，默认 `200000`）。脚本通过 `PARAMS` 读取参数，使用 `api.tile(row,col)` 检查地块，使用 `api.unit_stats(uid)` 查询统计，调用 `api.abort(reason)` 留下现场并提前结束。详见 [Lua 控轴手册](../../skills/arkrogue/references/lua-api.md)。

~~~powershell
arkrogue lua inspect .local/report.json --focus window:600-900
arkrogue lua diff .local/a.json .local/b.json --json
arkrogue lua sweep .local/solve.lua --spec .local/spec.json --grid .local/grid.json --ledger .local/experiments.jsonl --hypothesis "比较站位与技能" --verify-top 1 --out .local/ranking.json
arkrogue lua history --ledger .local/experiments.jsonl --limit 20
arkrogue lua recover --research-dir .local/research --records-dir .local/records --json
~~~

`recover` 用于通信中断、超时或状态异常后核对待恢复实验与归档目录，幂等补账而不重开战斗；至少需提供 `--research-dir`、`--ledger` 或 `--records-dir`（默认 `<state>/records`），加 `--import-history` 可将无账目且校验完整的独立历史场次显式导入为 `unverified`。

`inspect` 支持 `summary`、`death`、`leak`、`life`、`timeline`、`unit:编号`、`seconds:起始秒-结束秒` 和 `window:起始帧-结束帧`。每秒 30 帧，两端均包含。用 `--fields events,actions,life` 选择顶层字段，`--offset 10 --limit 5` 对每个记录列表分别分页。用 `--include-normal` 展开汇总中折叠的正常离场。`diff` 以第一份为基线，列出动作分叉、进度和存活变化。两者默认输出 Markdown，可加 `--json`。

`inspect` 默认按干员汇总多次部署，并通过 `owner_uid` 归入所属召唤物。职责表的技能次数和持续帧数按实例累加，主要目标由各实例保留的伤害记录汇总。阵亡来源只显示阵亡同帧的最后一次命中。`--focus death` 的文本视图列出最近五次命中。敌方威胁表区分扣点和无扣点离场。名称优先使用战报记录，缺失时查询当前数据目录的材料，无法解析时保留编号。`diff` 用扣点离场数和干员阵亡数判断变化方向，原始离场和死亡总数仍可查看。

`lua run` 默认只统计每个实例的技能次数、持续帧数、命中次数、命中目标数和伤害最高的五个目标。加 `--trace-unit char_4152_morphs --trace-window 600-900` 可记录攻击和目标变化，可重复指定单位。`--no-trace` 显式关闭追踪。明细超过 256 KiB 时停止追加，`recorder_diagnostics.truncated_sections` 会列出 `attack_trace`，耐久与终局继续记录。

网格示例为 `{"operator_overrides":{"char_151_myrtle":[{"skill":1},{"skill":2}]},"params":{"column":[3,4]}}`。干员键必须唯一匹配规格中的编号或名称。只允许调整 `skill` 和 `module`，参数数组与各干员选项做笛卡尔积。所有组合先校验，默认由一个无头 Player 顺序运行。也可以单独使用 `{"cases":[{"row":2,"col":4},{"row":3,"col":6}]}` 保留成对参数。若某一项还需调整干员，可写成 `{"params":{"row":2,"col":4},"operator_overrides":{"char_151_myrtle":{"skill":1}}}`。

比较多条思路时，可在网格文件中指定脚本和标签。例如下面的网格会运行四场。

```json
{"cases":[{"script":"left.lua","label":"左路","params":{"frame":120}},{"script":"right.lua","label":"右路"}],"seeds":[11,12]}
```

```text
arkrogue lua sweep --spec .local/spec.json --grid .local/grid.json --workers 2 --out .local/ranking.json
arkrogue lua verify .local/report.json --spec .local/spec.json --standard-render --jitter-frames 3 --samples 4 --workers 2
```

候选脚本路径优先相对于网格文件目录解析，其次查找当前工作目录。省略候选的 `script` 时使用命令行默认脚本。每个候选都有脚本时可省略位置参数。脚本或标签不同的候选分别统计种子结果和邻点。

`sweep` 和 `verify` 的 `--workers N` 默认为 1，范围为 1 至 16。默认临时启动至多 N 个无头实例，批次结束自动退出。`--use-residents` 自动选择至多 N 个同主题、同倍率的空闲无头实例。也可用 `--pids 123,456` 直接指定实例列表，或用 `--pid 123` 指定一个实例。三种复用方式互斥，批次结束保留常驻实例。标准渲染单独串行执行，需要一个空闲运行槽位。通信中断时优先核对本场归档，无法恢复的场次记为 `incomplete`，不参与自动复验。

扫参表的峰值是任意连续 300 帧内的最多操作数。稳健性只比较干员配置和非数值参数相同、仅一个数值维度相邻的格点。百分比表示可核实的相邻格点中零损胜利的比例，同一格点重复运行时须全部零损胜利。零损胜局有至少一个零损邻点时标为“平台”，有可核实邻点但均未零损胜利时标为“孤点”，其余标为“—”。

网格可加顶层 `"seeds": [12345, 101, 202]`，同时适用于 `cases` 和参数组合。请先锁定宝箱、特殊敌人和随机出怪槽位。多个种子按候选汇总，在每个候选的 `runs` 查看各场详情。依次比较完整且配置符合的比例、零损胜率、胜率、最坏单场总损失、最早扣点帧、阵亡数和操作数。`--verify-top` 对各个种子均完整获胜且配置符合的前 N 个候选逐种子复验。

单种子时，完整且配置符合的场次优先，再按胜利、失败、中止、脚本错误排序。胜局优先考虑永久与临时耐久都无损、复验通过、无干员阵亡、无操作与断言错误，再比较操作数与时长。败局先比较首次扣点时间、总损失、扣点离场数与干员阵亡数。数据不完整的场次保留在末尾，不参与自动复验。指定 `--pid` 时须匹配常驻实例倍率。`--verify-top N` 对排名靠前的合格胜局进行标准渲染和五次 ±3 帧微扰，微扰沿用扫参的并发设置。复验已有结果请使用排名行内的 `report` 和 `frozen` 文件。

`run`、`sweep` 和 `verify` 都可通过 `--ledger` 逐场追加记录，配合 `--hypothesis` 保存假设。扫参和复验在提交前保存本次实际执行的脚本与参数。

`--jitter-frames N` 在 `[-N, +N]` 内采样，保持帧号非负且动作顺序不变。`frame_shifts` 逐步记录原帧、目标帧和实际偏移。到达目标帧后直接执行，费用不足或技能未就绪都会记录失败，不会等待重试。每次复验的 `diagnosis_brief` 列出首次操作错误、首次耐久损失和干员阵亡。

`lua verify --mode replay` 默认按执行轴回放。`lua verify report.json --frozen input.json --mode script` 用原脚本和原参数动态复跑，可搭配 `--seeds`。动态微扰给每次操作增加 0 到 N 帧延迟，暂停批次仅在入口延迟一次。定帧微扰遇到费用、冷却或部署上限导致的未就绪时最多等待 2N 帧。可用 `--research-dir` 查找已归档副本，也可用 `--script solve.lua --params "@params.json"` 指定原文件。脚本或参数与已有摘要不符时停止。复验汇总分别报告总尝试数、完整胜败局数、胜局数、零损失胜局数、动作错误数与不完整局数。通过率以所有尝试为分母，要求完整胜利且没有动作或断言错误，同种子无微扰复验还要求动作与关键终局状态一致。

### 10. `research` — 可迁移研究目录与跨会话续研

```powershell
arkrogue research init .local/research --spec battle.json --goal zero_loss --json
arkrogue research note .local/research --kind round --verdict solved --problem "先下维什戴尔导致占位冲突" --solution "调整到最后部署" --result "全员落地，整局仍败于后段" --cause "占位已解，后段爆发窗口偏晚" --takeaway "保留后置顺序继续调爆发" --run <run_id>
arkrogue research note .local/research --kind lesson --condition "五人编队含维什戴尔" --summary "维什戴尔须后于其余四人部署防占位" --run <run_id>
arkrogue research note .local/research --kind fact --summary "精英免疫眩晕" --evidence brief
arkrogue research note .local/research --kind rejected --condition "单先锋前压左列" --summary "第18秒费用断档" --run <run_id>
arkrogue research status .local/research --json
arkrogue research resume .local/research --recent-rounds 5
arkrogue research select .local/research --run <run_id> --reason "完整零损失通关基准"
```

- `init`：创建 `<研究目录>/task.json`、`sources/` 与初始 `journal.md` 骨架，以相对路径保存规格或冻结输入副本（`sources/spec.json` / `sources/frozen.json`）以及工具、适配身份、材料与目录摘要（`sources/environment.json`）。支持 `--goal`、`--allow-temp-loss`、`--hypothesis`、可重复 `--allow-var` 与 `--overwrite`。
- `note`：向 `<研究目录>/journal.jsonl`（追加式单一真相源）写入结构化研究记录，并自动原子重渲染可读视图 `<研究目录>/journal.md`。支持 `--kind round|fact|lesson|rejected`、`--summary`、`--condition`（前提/约束条件）、`--problem` / `--solution` / `--result` / `--verdict solved|partial|unsolved|invalid` / `--cause` / `--takeaway` / `--round`（轮次复盘，显式区分本轮目标是否解决与整局胜负）、可重复 `--run <run_id>`（校验存在性并自动关联结果与完整性状态，展示时缩略为 8 位短 ID 并在超过 3 场时自动折叠）、可重复 `--evidence <来源>`（如 `brief`/`scout`/`calc`/`range`）以及可重复 `--supersede <note_id>`（凭新前提推翻或重开旧条目，不删除历史）。每条记录自动快照当前规格哈希与环境指纹。
- `status` / `resume`：离线汇总进度、当前基准（`selection.json`）、待恢复 `pending` / `submitted` 场次、待核实假设、研究日志分层摘要（全部当前有效的 `fact`、`lesson` 与 `rejected` + 最近 `--recent-rounds` 轮复盘，默认 5 轮，规格或环境变更时自动标出可能过时条目）与下一步建议。若当前 `--state` 存在可用材料，自动对比工具/材料/目录摘要并将已变更的历史缓存标为 `stale`；缺少核对所需的摘要时返回 `unknown`，并在 `unchecked_fields` 中列出缺失项。整个目录复制到新路径后无需旧绝对路径，历史账本中的旧绝对路径会按 `run_id` 或 `(snapshot_sha256, script_sha256)` 映射到目录内副本，动态复跑需要匹配的脚本、原参数和冻结输入。任一项缺失或摘要不匹配时，`capability_note` 会说明原因，`replay_capabilities` 不再列出 `script`。
- `select`：将指定运行固化为 `selection.json` 基准（默认拒绝 `integrity.status != "complete"` 的不完整场次，排查时可显式加 `--allow-incomplete`）。

### 11. `ui` — 本地 Web 界面

```powershell
arkrogue ui [--host 127.0.0.1] [--port 0] [--no-browser]
```

启动本地回环 Web 服务用于浏览目录、配置单场规格与开战。`--host` 仅限本机回环地址（默认 `127.0.0.1`），`--port` 默认 `0`（自动分配空闲端口），`--no-browser` 启动服务但不自动打开系统浏览器。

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

```powershell
arkrogue axis validate <plan.json> --frozen <battle-input.json> --executor native-manual --json
arkrogue axis replay <plan.json> --frozen <battle-input.json> --executor native-auto --timeout 180 --json
arkrogue axis compare <left.json> <right.json> --json
```

`validate` 与 `replay` 通过 `--executor` 选择 `native-manual` 或 `native-auto`，`replay` 可用 `--timeout` 指定提交后超时秒数；`compare` 对比两份回放结果。
