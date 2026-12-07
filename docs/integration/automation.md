# 常驻会话与自动控制

使用同一个状态目录启动常驻 Player。每场清理完毕并回到 `EnvironmentReady` 后，可用同一 PID 提交下一场。

```powershell
./arkrogue.cmd serve --detach --enable-control
./arkrogue.cmd start examples/rogue6-normal.json
./arkrogue.cmd observe snapshot
./arkrogue.cmd control pause
./arkrogue.cmd control step --frames 1
./arkrogue.cmd session end
./arkrogue.cmd session status
./arkrogue.cmd start examples/rogue6-box-special.json
./arkrogue.cmd session end
./arkrogue.cmd session quit
```

同一数据目录只有一个常驻 Player 时可以省略 PID。写指令超时后先读取状态，确认是否已经执行。

## 观察与控制

脚本、Agent 和逐帧复现可用观察及控制命令。窗口手操可直接使用上文的快速上手流程。

```powershell
./arkrogue.cmd run examples/rogue6-relics-weather.json --enable-control --pause-on-start
./arkrogue.cmd observe --pid <PID> snapshot
./arkrogue.cmd control --pid <PID> map
./arkrogue.cmd control --pid <PID> step --frames 30
./arkrogue.cmd control --pid <PID> wait --until "cost>=20" --timeout 60
./arkrogue.cmd control --pid <PID> deploy char_123_fang 2 3 right
```

| 启动选项 | 适用命令 | 用途 |
| --- | --- | --- |
| `--enable-control` | `run`、`serve` | 开启 `control` 使用的实时战斗控制通道 |
| `--enable-diagnostics` | `run`、`serve` | 采集原版日志、背景音乐和资源失败诊断 |
| `--pause-on-start` | `run` | 可操作后立即暂停，需同时开启 `--enable-control` |

Python 脚本可使用 `arkrogue.player.session_client.BattleSessionClient(pid)`，参见 [自动控制示例](../../examples/auto_control_demo.py)。

### `observe` — 只读观察当前战斗（Observation API v1）

```powershell
arkrogue observe [--pid <PID>] <snapshot | waves | units <character|enemy> [--offset N] | events [--after N]> [--json]
```

`observe` 和 `control` 省略 `--pid` 时，自动使用当前数据目录下唯一的常驻会话。使用 `run` 启动单场时，从 `ready` 事件读取 `pid` 并显式传入。

| 子动作 | 专属参数 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `snapshot` | — | — | 获取当前状态、帧号、逻辑时间、暂停状态、波次与关卡信息 |
| `units` | `kind`（`character` 或 `enemy`，必填）、`--offset <整数>` | `0` | 分页读取场上我方或敌方单位属性（每页最多 32 条，按返回的 `next_offset` 续读） |
| `waves` | — | — | 读取各波次调度组、计划出怪数量与已出场数量 |
| `events` | `--after <整数>` | `0` | 按游标增量读取生命周期、波次与敌人事件（按 `next_cursor` 续读） |

### `control` — 实时控制战斗（需启动时带 `--enable-control`）

```powershell
arkrogue control [--pid <PID>] <动作> [动作参数...] [--json]
```

| 动作 | 专属参数 | 默认值 / 允许值 | 说明 |
| --- | --- | --- | --- |
| `map` | `--json` | 默认打印 ASCII 地图 | 查询地图尺寸与地块可部署属性；不加 `--json` 时输出可读 ASCII 地图 |
| `state` | — | — | 查询当前战斗态势（费用、生命、波次、手牌、场上单位与诊断摘要） |
| `pause` | — | — | 暂停战斗逻辑帧 |
| `resume` | — | — | 恢复战斗运行 |
| `speed` | `level`（必填） | `standard` / `fast` | 切换 1 倍速或 2 倍速 |
| `step` | `--frames <整数>` 或 `--seconds <小数>`（二选一必填）；`--timeout <秒>`；`--no-wait` | `--timeout 30`；默认等待完成 | 精确步进指定帧数（`1`–`18000`）或秒数（`0.03`–`600`）后自动暂停；`--no-wait` 仅下发指令不阻塞等待 |
| `deploy` | `target`、`row`、`col`、`direction`（均必填） | `direction`: `up`/`right`/`down`/`left` | 部署手牌干员；`target` 可为干员原版 ID（如 `char_123_fang`）或手牌 `unique_id` 正整数 |
| `skill` | `target`（必填） | — | 开启已部署干员技能；`target` 可为干员原版 ID 或场上 `instance_uid` 正整数 |
| `withdraw` | `target`（必填） | — | 撤退已部署干员；`target` 可为干员原版 ID 或场上 `instance_uid` 正整数 |
| `wait` | `--until <表达式>`（必填）、`--timeout <秒>` | `--timeout 60` | 轮询态势直到满足条件后自动暂停（详见下节） |
| `diagnostics` | `--after <整数>` | `0` | 增量读取原版日志、BGM 切换与资源加载失败记录（需启动时开启 `--enable-diagnostics`） |

---

### `control wait --until` 条件表达式

`wait --until "<条件>"` 支持以下全部表达式（大小写敏感，数值支持整数或小数）：

| 类别 | 写法示例 | 含义 |
| --- | --- | --- |
| 战斗结束 | `finished` | 战斗退出可操作状态或不再处于 `Running` |
| 数值比较 | `cost>=20`、`frame>=300`、`elapsed>=15.5`、`enemies<=3`、`life<5`、`char_cnt==0` | 支持比较符 `>=`、`<=`、`==`、`!=`、`>`、`<`；完整字段别名见下表 |
| 干员可部署 | `ready:char_123_fang` 或 `ready:5` | 指定手牌干员 ID 或 `unique_id` 已可部署（`ready_to_spawn`） |
| 技能就绪 | `skill:char_123_fang` 或 `skill:7` | 指定场上干员 ID 或 `instance_uid` 技能已就绪（`skill_ready`） |
| 场上我方存在 | `unit:char_123_fang` 或 `unit:7` | 指定我方干员 ID 或 `instance_uid` 当前在场 |
| 场上敌人存在 | `enemy:enemy_1584_dsbs` 或 `enemy:42` | 指定敌人 ID 或 `instance_uid` 当前在场 |
| 敌人切换形态 | `mode:enemy_1584_dsbs=1` 或 `mode:42=1` | 指定敌人进入目标 `mode_index` 形态 |
| BGM 匹配 | `bgm:boss` | 当前播放的 BGM 名称包含指定子串（不区分大小写，需 `--enable-diagnostics`） |

**数值比较支持的字段别名**：

| 简写 | 完整字段名 | 含义 |
| --- | --- | --- |
| `cost` | `cost` | 当前部署费用 |
| `frame` | `frame` | 当前逻辑帧号 |
| `elapsed` | `elapsed_seconds` | 已运行战斗秒数 |
| `enemies` | `remaining_enemies` | 剩余敌人数量 |
| `life` | `life_point` | 当前目标生命值 |
| `char_cnt` | `remaining_character_cnt` | 剩余可部署人数上限 |

---

### 配套 AI Agent Skill 安装与使用

源码和便携包均包含配套技能。将整个 `skills/arkrogue` 目录复制到 Agent 客户端的 Skills 目录，保留 `references` 子目录。例如 Codex 可放在用户目录下的 `.codex/skills/arkrogue`。向 Agent 说明 ArkRogue 所在目录、已初始化的数据目录和想打的关卡。技能会一次列出本场待确认的项目和默认值，再展示校验结果供开战前确认。[ArkRogue Skill](../../skills/arkrogue/SKILL.md)
