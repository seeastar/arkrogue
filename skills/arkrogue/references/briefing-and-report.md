# 简报、侦察与战报字段参考

本文档说明 `brief`、`scout` 与 `lua run` 三类 JSON 产物的核心阅读路径，帮助快速定位问题而不浪费上下文。

先读地图下的费用行。用 `economy.base` 与 `economy.effective` 比较关卡原值和入场估值。`initial_cost`、`max_cost` 是初始费用与上限，`cost_increase_time` 是每费秒数，`cost_per_second` 是每秒费用，`character_limit` 是部署上限。`max_life_point` 来自关卡选项，入场生命、上限与护盾另见 `economy.entry_life`。查 `modifiers` 追溯修正，查 `notes` 确认遗漏。缺少选项时 `economy` 为 `null`。

`panels.operators[]` 与 `panels.enemies[]` 的 `base_attack_time` 是基础攻击间隔，`attack_interval` 是按面板攻速折算的秒数。已使用后者时不要重复折算攻速。空值代表未知。

执行 `brief <规格> --summary --roster-options --out .local/brief.json`。用 `roster_options` 比较当前练度已解锁的技能、模组和各级改动。按需读取单个单位或站位。用 `range check --scout` 分别查看普攻和技能的 `enemy_windows`。进入帧计入，离开帧不计。累计覆盖按敌人实例分别相加，可超过实际战斗时长。

`tactical_summary` 汇总装置机制、特殊地块坐标、敌人标签和波次。先核对 `devices[].skills`、`talents`、`base_stats` 与 `map.tile_definitions`。装置基础面板未计入场强化。仅在完成战前方案确认或本次明确授权全自动执行后进行侦察与脚本试跑。

## 1. 离线静态简报（`arkrogue-stage-briefing-v1`）

- **`map`**：
  - `width` / `height`、`ascii`（自顶向下，仅用于视觉浏览）；
  - `origin: "bottom_left"`：`tiles`、`devices`、`routes` 均采用与 `api.deploy(ref, row, col, dir)` 一致的**左下角原点坐标**；
  - `tiles[]`：`row`, `col`, `tile_key`, `buildable_type`（`NONE`/`MELEE`/`RANGED`/`ALL`）, `deployment_forbidden`, `effects`。
- **`devices[]` 与 `cards[]`**：
  - 合并 `box_layout` 替换后的最终预置装置/宝箱列表（含 `hidden` 标记与 `blackboard`）及关卡提供的手牌装置。
- **`waves[]`、`routes[]` 与 `timeline`**：
  - `timeline.estimated` 恒为 `true`，给出基础移速直线推算的理论刷怪帧与并发波峰 `peak`；复杂变速/等待/隐匿机制以 `scout` 实测为准。
- **`panels`**：
  - `enemies[]`：折算本场难度/符文/藏品后的 `hp`/`atk`/`def`/`magic_resistance`/`move_speed`/`mass`/`is_boss`/`mode_count`。
  - `operators[]`：折算后的面板、`trait_description`（干员特性）、`attack_range_tiles`（相对坐标模板）、`talents[]` 与 `skill`（含渲染后的 `description`、`skill_type`、`duration_type`、`duration_mode`、`is_ammo`、`has_overload`、`duration`、`sp_cost`/`initial_sp`/`sp_type_name`/`max_charges`）。
  - `unmodeled_effects[]`：静态无法折算的局内条件触发效果清单。

## 2. 空过侦察报告（`arkrogue-scout-report-v1`）

- **`events[]`**：引擎实测的 `wave_started`、`enemy_spawned`、`enemy_leaked`（含精确进门帧与剩余 HP）、`device_triggered`、`enemy_mode_changed`、`abnormal_applied`。
- **`samples[]`**：每隔 `sample_interval` 逻辑帧的全体敌人精确位置 `(row, col, world_x, world_y)`。
- **`snapshots[]`**：干员阵亡、实际扣除耐久或临时生命（`life_lost`）、敌人切换形态、终局和断言失败时记录完整现场。需要其他现场时调用 `api.snapshot(tag)`。零扣点离场和召唤物阵亡仍有事件。旧战报可查看 `before_exit` 和 `at_exit`。
- `unit_deployed` 事件中的 `row`、`col` 表示落地行列。异常状态事件 `abnormal_applied` 只记录干员和首领。

## 3. Lua 战报（兼容 `arkrogue-lua-report-v1` / `arkrogue-lua-report-v2`）

按以下顺序读取，通常无需翻看完整 `events[]`：

0. **完整性与目标损失**：
   - `integrity`（v2 落盘及 v1 离线读端补算）：`status`（`complete | incomplete | unknown`）、`reported_duration_frames`、`battle_end_frame`、`last_snapshot_frame`、`last_regular_event_frame`、`last_action_frame`、`max_observed_hit_frame`、`terminal_present`、`missing_ranges`、`reasons`、`affected_metrics`。
   - `terminal_summary`（v2）：独立于全量快照的终局核心事实（`frame`、`outcome`、`life_point`、`temp_life_point`、`max_life_point`、`remaining_enemies`、`snapshot_captured`）。
   - `recorder_diagnostics`（v2）：采集器首个异常定位（`first_error` 含帧/回调/单位/字段/消息）、`error_count`、`skipped_callbacks`、`last_tick_frame`、`last_snapshot_frame`、`terminal_present`、`truncated_sections`。
   - `goal_losses`：`permanent_loss_total`、`temp_loss_total`、`recovered_*`、`net_*_change`、`no_loss_exit_count`、`zero_loss_satisfied`（`true | false | null`，不完整时固定为 `null`）。
   - `departure_summary`：按 `operator_died`、`operator_withdrawn`、`token_or_trap_removed`、`form_switch_or_reborn`、`unknown` 拆分统计。
1. **顶层结论**：`outcome`（`win` / `lose` / `user_ended` / `script_error` / `aborted`）、`duration_frames`、`script_error`（含 `frame` 与 traceback `message`）。
2. **`anomalies[]`（无论胜负均输出，保留全量可追溯性）**：
   - 每条异常附带 `category` 与 `normal` 标记；默认 `lua inspect` 折叠正常召唤物/装置退场、形态切换/重生与无扣点离场，使用 `--include-normal` 展开。
   - `kind == "unscripted_unit_departure"`：非脚本 `withdraw` 指令导致的我方单位消失，附带 `unit_kind`、`owner_uid`、`finish_reason` 与 `nearby_script_action`。
   - `kind == "assertion_failed"`：脚本 `api.assert` 失败消息与行号，对应 `snapshots[]` 中同帧的 `tag == "assertion_failed"` 现场快照。
   - `kind == "enemy_leaked"`：漏怪帧号、敌人 ID 与剩余 HP，并区分 `no_loss_exit` / `loss_exit` / `unverified_exit`。
   - `kind == "action_error"`：被原版合法校验拒绝的动作及错误码。
3. **`unit_lifecycle[]`**：每名被部署干员/召唤物一行（`instance_uid`、`id`、`name`、`deployed_frame`、`ended_frame`、`end_kind`、`finish_reason`、`by_script`、`survived`）。
4. **`failure_diagnosis`**（非 `win` 时非空）：汇总 `leaked_enemies[]`、`died_units[]`、`pending_coroutines[]`（未完成协程停留的 `name`/`wait_kind`/`label`/`line`）与 `action_errors[]`。
5. **`executed_axis[]` 与 `human_steps[]`**：精确到逻辑帧与序列号的生效动作列表，可直接交由 `arkrogue lua verify report.json --frozen input.json` 做标准渲染终验或 ±N 帧微扰测试。


## 战报诊断

`lua inspect <战报>` 默认汇总完整性、目标损失、离场分类、进度、显著异常（正常机制已折叠，加 `--include-normal` 展开）、生命周期、操作频率与未完成的协程。用 `--focus timeline`、`--focus window:300-450` 或 `--focus unit:57` 缩小范围。阵亡与漏怪视图显示最近可用快照、相邻 90 帧内的动作及来源统计。旧 v1 战报在内存中实时补算 `integrity`、`goal_losses` 与 `departure_summary`，不改写原件。

`lua diff <旧战报> <新战报>` 按后者相对前者判断，优先看胜负，再看漏怪、倒地、异常时间和操作量。指标冲突或持平时返回 `mixed`。提前中止要结合 `aborted.reason` 判断，不能把提前结束带来的低漏怪数当成通关。

### 查耐久变化和攻击目标

~~~powershell
arkrogue lua inspect .local/report.json --focus life --limit 2 --json
arkrogue lua inspect .local/report.json --focus seconds:96-125 --fields requested_range,available_range,missing_ranges,life,actions --offset 0 --limit 10 --json
arkrogue lua run .local/solve.lua --spec .local/spec.json --headless --trace-unit char_4152_morphs --trace-window 2880-3750 --out .local/traced.json
arkrogue lua inspect .local/traced.json --focus unit:char_4152_morphs --fields combat_stats,attack_trace --json
~~~

每秒 30 帧，区间包括首尾。分页分别作用于每个所选记录列表。先看缺帧范围，再看状态读数的 `sampling_source`。只有 `exact_frame` 是查询帧现场，`nearest_snapshot` 给出邻近快照的真实帧号，`unavailable` 表示没有可用快照。耐久变化来自原生事件或两次快照之差，后一种只能确定变化发生的区间。邻近动作和离场记录用于排查，不能据此断言因果。

每个实例的 `skill_activation_count` 和 `skill_active_frames` 统计技能启动次数与持续帧数。`hit_count` 统计伤害结算次数，包括已应用但生命未下降的伤害。`distinct_targets_hit` 为不同目标数，`damage_by_target` 列出实际扣血最多的五个目标。详细追踪默认关闭，也可显式传 `--no-trace`。开启时可重复指定单位。`attack_started` 表示进入攻击状态，`target_changed` 记录首次施放目标及后续目标改变，多目标能力可能在同帧产生多条。若 `truncated_sections` 包含 `attack_trace`，详细记录已达到 256 KiB 上限。
