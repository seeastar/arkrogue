# ArkRogue 自动解题 5 步闭环（Solving Loop SOP）

仅在用户明确授权开战/解题且规格通过 `arkrogue validate` 后执行本流程。

## 第 1 步：战前感知（离线简报 + 可选空过侦察）

1. **必跑离线简报（毫秒级）**：
   ```powershell
   arkrogue --state <目录> brief <spec.json> --out .local/brief.json
   ```
   - 核对地图矩阵与可部署格（注意：`map.ascii` 自顶向下，`tiles`/`devices`/`routes` 使用**左下角原点 `(row, col)`**）。
   - **必读干员特性与技能完整语义**：检查 `panels.operators[].trait_description` 与 `skill.description`、`skill_type`、`duration_mode`（`timed`/`ammo`/`infinite`/`instant`）、`duration`、`is_ammo`、`has_overload`。例如：
     - 投锋（如桃金娘）开技能期间阻挡变 0，且为持续回费，**切忌在 `skill_active == true` 时提前撤退**；
     - 召唤师（如令 3 技能）存在相邻召唤物合体吸收等被动机制，部署前务必读完 `skill.description` 与 `talents`。
   - 检查 `devices` 与 `cards` 确认预置装置坐标与手牌装置。
2. **复杂机制关可选空过侦察（Scout Run）**：
   - 当关卡存在变速、提前波次、隐匿、Boss 转阶段或静态估算标明不可估计时，跑一次零干预空过局获取 100% 引擎实测刷怪帧与进门帧：
   ```powershell
   arkrogue --state <目录> scout <spec.json> --speed-scale 16 --out .local/scout.json
   ```

## 第 2 步：起草最小可行 Lua 剧本

- 编写 `.local/solve.lua`（完整 API 见 [Lua 控轴 API 手册](lua-api.md)）：
  - **优先用态势条件触发**（`api.wait_cost`、`api.wait_until` + `api.in_attack_range`、`when`、`spawn`），避免盲写脆弱的硬编码帧号；
  - 为每个动作写清晰的中文 `reason`（自动沉淀进人类可读作业 `human_guide.md`）；
  - 对关键战术前提写软断言 `api.assert(cond, "说明")`（失败不中断战局，但会立即拍现场快照并在战报顶层告警）。

## 第 3 步：单实例无头高速执行

- 多轮迭代时，先启动一个无头常驻 Player 复用热切关（比每轮冷启动快数倍）：
  ```powershell
  arkrogue --state <目录> serve --topic <主题> --headless --speed-scale 16 --detach
  ```
- 提交 Lua 脚本运行并导出战报与可读作业：
  ```powershell
  arkrogue --state <目录> lua run .local/solve.lua --spec <spec.json> --pid <PID> --out .local/report.json --guide-out .local/guide.md
  ```
- 全部迭代完成后，务必用 `arkrogue --state <目录> session quit --pid <PID>` 回收常驻进程。

## 第 4 步：结构化归因与定向局部修正

不要盲目重写整份脚本，按以下优先级读取 `.local/report.json`（字段详解见 [简报与战报字段参考](briefing-and-report.md)）：

1. **`script_error`**：若非 `null`，先修复语法错、运行错或死循环超限（常驻 Player 会自动优雅回收至 `EnvironmentReady`）。
2. **`anomalies[]`（最高优先级）**：无论胜负均会生成，一眼暴露：
   - `unscripted_unit_departure`：非脚本 `withdraw` 触发的我方单位消失（倒地、合体吸收、召唤物顶替、超时回收），并附带前 15 帧内的 `nearby_script_action` 直接因果线索；
   - `assertion_failed`：违背 `api.assert` 的行号与现场快照；
   - `enemy_leaked`：漏怪 ID、进门帧与剩余血量；
   - `action_error`：动作被原版合法校验拒绝的原因（如 `insufficient_cost`、`tile_not_buildable`、`skill_not_ready`）。
3. **`unit_lifecycle[]`**：快速扫视每名单位与召唤物的部署帧、离场帧与 `by_script` 标记。
4. **`failure_diagnosis.pending_coroutines[]`**：定位未完成协程卡在哪个文件第几行、等待的 `wait_label`。
5. **`snapshots[]`**：仅在需要精查数值/站位/异常状态时，读取对应 `before_exit`、`unit_died`、`enemy_mode_changed`、`assertion_failed` 快照。

## 第 5 步：交付可读作业与可选终验

- 通关（`outcome == "win"` 且无预期外 `anomalies`）后，向用户呈现 `.local/guide.md` 人类可读作业。
- 如用户需要验证作业稳健性，执行复验：
  ```powershell
  arkrogue --state <目录> lua verify .local/report.json --spec <spec.json> --standard-render --jitter-frames 3 --samples 5 --json
  ```
- 汇报 `pass_rate`、标准模式是否一致（`first_divergence_frame`）与微扰通过率。
