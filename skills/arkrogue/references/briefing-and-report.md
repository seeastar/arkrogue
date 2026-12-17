# 简报、侦察与战报字段参考

本文档说明 `brief`、`scout` 与 `lua run` 三类 JSON 产物的核心阅读路径，帮助快速定位问题而不浪费上下文。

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
- **`snapshots[]`**：关键节点（`before_exit`、`enemy_mode_changed`、`terminal`）的完整局面快照。

## 3. Lua 战报（`arkrogue-lua-report-v1`）

按以下顺序读取，通常无需翻看完整 `events[]`：

1. **顶层结论**：`outcome`（`win` / `lose` / `user_ended` / `script_error`）、`duration_frames`、`script_error`（含 `frame` 与 traceback `message`）。
2. **`anomalies[]`（无论胜负均输出，优先检查）**：
   - `kind == "unscripted_unit_departure"`：非脚本 `withdraw` 指令导致的我方单位消失（倒地、合体吸收、顶替、超时回收），包含 `frame`、`instance_uid`、`id`、`name`、`end_kind`（`unit_died`/`unit_removed`）、`finish_reason` 以及 **`nearby_script_action`**（离场前 15 帧内最近一条脚本动作，直接指向诱因）。
   - `kind == "assertion_failed"`：脚本 `api.assert` 失败消息与行号，对应 `snapshots[]` 中同帧的 `tag == "assertion_failed"` 现场快照。
   - `kind == "enemy_leaked"`：漏怪帧号、敌人 ID 与剩余 HP。
   - `kind == "action_error"`：被原版合法校验拒绝的动作及错误码。
3. **`unit_lifecycle[]`**：每名被部署干员/召唤物一行（`instance_uid`、`id`、`name`、`deployed_frame`、`ended_frame`、`end_kind`、`finish_reason`、`by_script`、`survived`）。
4. **`failure_diagnosis`**（非 `win` 时非空）：汇总 `leaked_enemies[]`、`died_units[]`、`pending_coroutines[]`（未完成协程停留的 `name`/`wait_kind`/`label`/`line`）与 `action_errors[]`。
5. **`executed_axis[]` 与 `human_steps[]`**：精确到逻辑帧与序列号的生效动作列表，可直接交由 `arkrogue lua verify` 做标准渲染终验或 ±N 帧微扰测试。
