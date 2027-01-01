# 常驻会话与自动控制

只想在独立窗口手操、连续切关？先按[两场快速上手](../guide/getting-started.md)操作。下文面向做本地 UI、接入 AI 配置助手或编写控制脚本的人。三者可以分开使用，手操和只读观察都不需要 `--enable-control`。

## 自己做上层 UI

桌面应用由本地主进程调用 CLI，网页应用由同机后端代为调用。`serve` 启动的是常驻 Player，不是给网页提供的 HTTP API；内部协调器的地址和会话令牌不要传给浏览器。UI 只需要选同一个数据目录，把启动时返回的 Player PID 和每场返回的会话编号记下来。

| 用户动作 | 调用与界面响应 |
| --- | --- |
| 检查环境 | `status --json` 给出数据目录、启用的材料、Unity 是否就绪和已登记的会话；可在初始化前运行。`sessions` 列表用于发现进程，不能用其登记状态代替实时查询。 |
| 选关、组队、预览 | 用 `catalog topic --topic <主题编号> --json` 取得表单字段，`catalog stages --topic <主题编号> --json`、`catalog operators --json` 等提供可选项。用 `draft` 生成规格，再读 `validate <规格文件> --json` 的 `valid`、`errors`、`warnings`、`summary`。存在阻断错误时不提交；`--strict` 下警告也会令校验退出码非零。 |
| 打开或复用 Player | 没有目标会话时运行 `serve --topic <主题编号> --detach`，从 `listening` 取 `pid` 和后台 `log`。调用 `session --pid <PID> status --json` 刷新会话，等 `state_name` 为 `EnvironmentReady` 才允许开战。 |
| 开始一场 | `start <规格文件> --pid <PID>` 返回的 `result: accepted` 只表示受理。等待期间显示“准备中”；轮询同一 PID 的 `session status`，核对返回的 `session` 与本场一致、`state_name` 为 `Running` 后才显示“战斗中”。`state` 本身是数字。 |
| 查看战况、换关 | `observe --pid <PID> snapshot --json` 只读。自然结算或 `session --pid <PID> end` 后，待 `EnvironmentReady` 再放行同主题的下一场；关闭常驻窗口用 `session --pid <PID> quit`。 |

**调用示例：** 下面从便携包根目录运行一条只读命令。程序通过参数数组传值；路径含空格不需要手工加引号。复杂编队写进 JSON 文件，以同样的方式传文件路径，不拼接 shell 命令。

```python
import json
import os
from pathlib import Path
import subprocess

root = Path.cwd().resolve()  # 便携包所在目录
env = os.environ.copy()
env['PYTHONUTF8'] = '1'
env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(root / 'src'), env.get('PYTHONPATH')]))
argv = [str(root / 'python' / 'python.exe'), '-X', 'utf8', '-m', 'arkrogue']
# 若此前显式选了 state，先向 argv 追加 ['--state', 原数据目录的绝对路径]。
result = subprocess.run(argv + ['status', '--json'], cwd=root, env=env,
                        capture_output=True, encoding='utf-8', check=True)
print(json.loads(result.stdout)['unity_ready'])
```

**按命令解析输出。** `validate --json` 的报告在 stdout；`start --json` 校验拒绝时，完整报告在 stderr。正常的 `start` 在 stdout 返回一次提交结果；`run` 则按行输出 `ready`、`finished` 等事件。把 stderr 的摘要、准备消息和出错诊断单独保留，不用中文文本推算进度。超时可能发生在请求已被接收之后：先刷新原会话、核对场次并看后台日志，不要自动重发写操作。当前 CLI 没有面向 UI 的准备百分比、请求取消或按请求 ID 恢复接口。[命令与退出码](../guide/cli.md) · [生命周期响应字段](../../schemas/player/control-response.schema.json)

## 观察与控制

只看战况用 `observe`；需要程序主动暂停、步进或部署时，才在打开独立 Player 时加 `--enable-control`。以下示例用 `run` 前台运行一场：在第一个终端启动，从 `ready` 事件记下 PID，再在第二个终端发送其余命令。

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
arkrogue observe [--pid <PID>] <snapshot | waves | units <character|enemy> [--offset N] | devices [--offset N] | cards [--offset N] | events [--after N]> [--json]
```

`observe` 和 `control` 省略 `--pid` 时，自动使用当前数据目录下唯一的常驻会话。使用 `run` 启动单场时，从 `ready` 事件读取 `pid` 并显式传入。

| 子动作 | 专属参数 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `snapshot` | — | — | 获取当前状态、帧号、逻辑时间、暂停状态、波次与关卡信息 |
| `units` | `kind`（`character` 或 `enemy`，必填）、`--offset <整数>` | `0` | 分页读取场上我方或敌方单位属性（每页最多 32 条，按返回的 `next_offset` 续读） |
| `devices` | `--offset <整数>` | `0` | 分页读取场上装置位置与状态 |
| `cards` | `--offset <整数>` | `0` | 分页读取待部署手牌（含召唤物手牌）费用、冷却与数量 |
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

## Lua 条件检查与高速运行

默认每个逻辑帧检查一次条件。若条件只在特定时间段内有意义，可以为 `when(name, pred, action, opts)` 指定起止帧。下面的例子会在第 30、35、40 帧检查费用，首次满足后停止检查。

```lua
when("费用充足", function() return api.cost() >= 20 end,
    function() api.log("可以部署") end,
    { min_frame = 30, max_frame = 40, poll_interval = 5, once = true })
```

- `min_frame` 和 `max_frame` 只用于 `when`，包含两端。省略某一端时，该端不设限制。`cooldown_frames` 从上一次触发动作开始计算。
- `when` 和 `api.wait_until(label, pred, opts)` 都接受 `poll_interval`。间隔向下取整，最小为 1 帧。等待开始时立即检查一次，之后按间隔检查。`timeout_seconds` 仍逐帧判断。只持续一帧的条件可能被跳过。
- 单位表按需读取字段，`pairs(unit)` 会补全字段。已读字段保留首次读取的值。动作后或跨帧需要最新状态时，重新调用 `api.unit(uid)` 或 `api.find_enemy(uid)`。旧表尚未读取的字段按实例编号重新查找，单位已离场时返回 `nil`。

独立 Player 使用 `--headless` 且 `--speed-scale` 大于 1（范围 1 到 100）时，会在战斗运行期间关闭活跃相机、跳过 Spine 纯视觉渲染与骨骼世界矩阵更新，并默认启用原生手动分片推帧（`allowManualTick` + 每次 `Update` 最多推 64 帧，配合重入保护与逐帧边界校验）。可通过环境变量微调或回退：`ARKROGUE_MANUAL_TICK=0` 回退至 `Time.timeScale` 路线；`ARKROGUE_MANUAL_TICK_BUDGET=<1..256>` 调整单次 `Update` 推帧上限；`ARKROGUE_DISABLE_EXTRA_SPINE_SKIP=1` 关闭骨骼世界矩阵/跟随器/网格提交裁剪。仅在回退到 `Time.timeScale` 路线时，可设置 `ARKROGUE_CAPTURE_STEP_FRAMES=8` 启用固定渲染步长实验。复用常驻进程时需要在启动 `serve` 前设置环境变量。

每场战斗结束后，`arkrogue-startup.log` 中的 `battle_perf` 行汇总准备时间、战斗用时和各回调耗时。有效倍速按每秒 30 个逻辑帧计算。`fixed_ticks` 统计运行期间的物理更新次数，可能多于结算帧号。`modifier_ms` 单独展示伤害统计耗时，与调用它的回调耗时存在重叠，计算 `other_ms` 时不重复扣除。

## Lua 脚本的只读操作预检

在 `lua run` 的战斗回调中，脚本可先查询当帧能否操作。预检不暂停战斗、不提交操作，也不会向战报写入动作或动作错误。两个接口都返回一张表，`ok` 表示是否通过，`reason` 为 `ok` 或失败原因。无法读取的可选字段为 `nil`。

- `api.can_deploy(ref, row, col)` 接受手牌编号或干员 ID。检查原版手牌就绪状态和该卡在指定格的可部署性。通过 `cost`、`required_cost`、`remaining_deploy_limit`、`card_in_hand`、`respawn_remaining_seconds` 判断费用、人数和再部署限制。通过 `tile_buildable`、`occupant_uid`、`occupant_id` 查看格子与占位。费用不足时返回 `insufficient_cost`，卡牌尚未就绪时返回 `card_not_ready`。
- `api.can_skill(ref)` 接受场上实例编号或干员 ID。返回 `skill_state`、`sp`、`max_sp`、`can_trigger_skill` 和 `can_retrigger_skill`。原版允许首次触发或在技能期间再次触发时，预检才通过。同名单位有多个存活实例时，请传实例编号。

预检只反映查询时的情况。脚本仍需处理正式动作的返回值。正式动作会重新检查合法性，方向、操作队列和原版最终执行结果也会影响部署是否成功。

```lua
local result = api.can_deploy(card_id, row, col)
if result.ok then
    local uid, reason = api.deploy(card_id, row, col, "right")
    if not uid then api.abort(reason) end
end
```

[圆石技艺预检验收脚本](../../tools/player/check_lua_preflight.lua)使用莫菲丝和维什戴尔的手牌，依次检查费用不足、重复预检、地块占用、技能充能和撤退后的再部署冷却。成功时战报应只有一次部署和一次撤退，且中止原因为 `preflight_passed`。

[单帧查询验收脚本](../../tools/player/check_lua_frame_cache.lua)使用圆石技艺四人编队，凛御银灰携带三技能。它检查触发窗口、等待间隔、同帧动作后的查询、单位字段遍历和离场后的跨帧读取。成功时中止原因为 `frame_cache_passed`。

## 安装 AI Skill

把整个 [`skills/arkrogue/`](../../skills/arkrogue/) 放到所用 Agent 宿主的 Skills 目录，按宿主的方式加载。没有 Skill 加载入口时，也可以让 AI 直接阅读 [SKILL.md](../../skills/arkrogue/SKILL.md)。告诉它便携包位置、正在使用的数据目录，以及要打的关卡；不需要给它游戏账号或登录凭据。

> 用维什戴尔三技能打 `ro6_n_1_2`。只生成并校验配置，影响本场结果的缺项先问我，不要开战。

有本机 CLI 权限时，AI 可查目录、起草并校验规格；如果只要草案，结果应止于规格、实际校验摘要和警告。如果宿主不能执行本地命令，它只能给出待验证草案和你可以运行的校验命令。

需要实际攻略时，明确说明是否授权开战、可变参数与目标。AI 可以用[攻略任务](../guide/cli.md#攻略任务)比较打法和复验，交接时提供数据目录与任务短名即可。常驻手操、网页和实时控制仍使用各自的会话。
