# ArkRogue 自动解题流程

## 第一步　离线拆解

沿用当前数据目录，先执行 `arkrogue brief <关卡编号或规格> --summary --out .local/brief.json`。先读费用行，记下初始费用、自然回费速度、费用上限和部署上限。若缺失，标为未知。地图从上向下画，坐标以左下角为原点，行向上、列向右。列出装置和宝箱的坐标与触发条件、地形、敌人双抗与能力、确定波次和并发峰值。按威胁出现的时间、路线和后果归纳 3 至 5 条核心难点。把随机分支和无法估算的效果单列。

禁止全文读取 `.local/brief.json` 或 `.local/scout.json`。按[简报与战报字段参考](briefing-and-report.md)只取所需字段。只有原表描述和 `blackboard` 仍无法解释隐藏机制时，才到 PRTS 核对单个词条，注明来源和仍未知之处。

## 第二步　针对机制选人

对照[战斗速查](combat-fundamentals.md)和[主题速查](topic-mechanics.md)，用户锁定编队时只比较可调整的技能与站位，指定干员池时只在池内筛选，缺少解法要说明缺口。自主配队时按难点用 `catalog operators --query <机制> --json` 检索，用速查中的 Python 示例按控制覆盖、技力回转、费用、攻击与间隔初筛前五名，再用 `catalog operator <干员>` 核实特性、天赋、技能持续方式、技力与模组。明确每名干员解决哪个威胁，避免套用固定编队。检查投锋回费期间的阻挡变化、召唤物合体条件等。逐项核对每个候选技能，说明为何优于该干员的其他技能。

1. 效果能否解决对应路线的威胁，敌人是否免疫。
2. 初始技力、消耗、回复方式和持续时间能否赶上首波与下一波。
3. 是否满足反隐、控制、治疗、驱散、增益或阻挡变化等必要条件。
4. 按敌人防御与法抗计算单段伤害，判断破甲、减抗和总伤是否够用。

禁止凭印象先定热门强卡再补理由。写入规格后运行 `validate` 并复查摘要。

## 第三步　验证站位与关键数值

用 `range find <规格> --op <干员:技能> --cover-route <路线号> --avoid-device <装置名>` 找候选，再用 `range check <规格> --op <干员:技能> --row <行> --col <列> --dir <方向>` 核对两种状态。检查 `dynamic_range_warnings`，标出需在运行时用 `api.in_attack_range` 确认的目标。额外伤害和实际索敌另行验证。

用最终规格重新生成简报，按[战斗速查](combat-fundamentals.md)的 `python -c` 示例调用 `arkrogue.spec.calc`。算出开局及换人时的费用与部署位、首轮和后续技能与波次的时间差、射程内总伤和击杀时间、齐射承伤和单奶或双奶下可阻挡的秒数。未建模的效果要列出假设和保守估值，缺数据时说明缺口。禁止默认够费、能击杀或能存活，也禁止跳过机制分析和预验直接跑 `lua run`。

## 第四步　汇报并等待确认

《战前分析与大思路》固定分四段汇报。

1. 关卡难点清单，注明路线与时限。
2. 每项难点对应的干员、技能及选择理由。
3. 离线预验结论，给出坐标朝向、费用余量、技能时间差、击杀时间、承伤与治疗余量。
4. 未确认的前提、是否建议空过侦察及理由。

默认等待用户确认后才启动 Player、`scout` 或 `lua run`。只有用户在本次指令中明确要求全自动执行时才跳过等待。仅请求离线分析时到此结束。

## 第五步　实测、修正与交付

复杂变速、转阶段或波次提前时，可先执行 `arkrogue scout <规格> --speed-scale 16 --out .local/scout.json`。空过只反映本次无干预战斗，部署可能改变时序。

每轮记录预期、实测差异与下一项改动。费用断档、技能晚开、伤害不足或倒人时，先用实测数据复算，对照第二步重新筛人或换技，再验证站位与时机。禁止连续盲调帧号。连续 2 至 3 轮微调无效也要停止调整帧号，重新评估策略前提。

### 编写最小可行脚本

- 编写 `.local/solve.lua`（完整 API 见 [Lua 控轴 API 手册](lua-api.md)）：
  - **优先用态势条件触发**（`api.wait_cost`、`api.wait_until` + `api.in_attack_range`、`when`、`spawn`），避免盲写脆弱的硬编码帧号；
  - 为每个动作写清晰的中文 `reason`（自动沉淀进人类可读作业 `human_guide.md`）；
  - 对关键战术前提写软断言 `api.assert(cond, "说明")`（失败不中断战局，但会立即拍现场快照并在战报顶层告警）。

### 单实例无头高速执行

- 多轮迭代时，先启动一个无头常驻 Player 复用热切关（比每轮冷启动快数倍）：
  ```powershell
  arkrogue --state <目录> serve --topic <主题> --headless --speed-scale 16 --detach
  ```
- 提交 Lua 脚本运行并导出战报与可读作业：
  ```powershell
  arkrogue --state <目录> lua run .local/solve.lua --spec <spec.json> --pid <PID> --out .local/report.json --guide-out .local/guide.md
  ```
- 全部迭代完成后，务必用 `arkrogue --state <目录> session quit --pid <PID>` 回收常驻进程。

### 结构化归因与定向局部修正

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

### 交付可读作业与可选终验

- 通关（`outcome == "win"` 且无预期外 `anomalies`）后，向用户呈现 `.local/guide.md` 人类可读作业。
- 如用户需要验证作业稳健性，执行复验：
  ```powershell
  arkrogue --state <目录> lua verify .local/report.json --spec <spec.json> --standard-render --jitter-frames 3 --samples 5 --json
  ```
- 汇报 `pass_rate`、标准模式是否一致（`first_divergence_frame`）与微扰通过率。
