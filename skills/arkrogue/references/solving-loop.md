# ArkRogue 自动解题流程

## 第一步　离线拆解

沿用当前数据目录，先执行 `arkrogue brief <规格> --summary --roster-options --out .local/brief.json`。先读费用行，记下初始费用、自然回费速度、费用上限和部署上限。若缺失，标为未知。地图从上向下画，坐标以左下角为原点，行向上、列向右。列出装置和宝箱的坐标与触发条件、地形、敌人双抗与能力、确定波次和并发峰值。按威胁出现的时间、路线和后果归纳 3 至 5 条核心难点。把随机分支和无法估算的效果单列。

禁止全文读取 `.local/brief.json` 或 `.local/scout.json`。按[简报与战报字段参考](briefing-and-report.md)只取所需字段。只有原表描述和 `blackboard` 仍无法解释隐藏机制时，才到 PRTS 核对单个词条，注明来源和仍未知之处。

## 第二步　针对机制选人

对照[战斗速查](combat-fundamentals.md)和[主题速查](topic-mechanics.md)，用户锁定编队时保持原练度，只比较可调整的技能、模组与站位，指定干员池时只在池内筛选，缺少解法要说明缺口。自主配队时按难点用 `catalog operators --query <机制> --json` 检索，用速查中的 Python 示例按控制覆盖、技力回转、费用、攻击与间隔初筛前五名，再用 `catalog operator <干员>` 核实特性、天赋、技能持续方式、技力与模组。明确每名干员解决哪个威胁，避免套用固定编队。检查投锋回费期间的阻挡变化、召唤物合体条件等。逐项核对每个候选技能，说明为何优于该干员的其他技能。

1. 效果能否解决对应路线的威胁，敌人是否免疫。
2. 初始技力、消耗、回复方式和持续时间能否赶上首波与下一波。
3. 是否满足反隐、控制、治疗、驱散、增益或阻挡变化等必要条件。
4. 按敌人防御与法抗计算单段伤害，判断破甲、减抗和总伤是否够用。

禁止凭印象先定热门强卡再补理由。写入规格后运行 `validate --json`，必查 `summary.operators[*].module_resolution`、`warnings`（尤其 `cli.module_special_excluded_by_max`）与 `battle_input.operators`；仅实际入场装备可作为结论前提。

## 第三步　验证站位与关键数值

用 `range find <规格> --op <干员:技能> --cover-route <路线号> --avoid-device <装置名>` 找候选，再用 `range check <规格> --op <干员:技能> --row <行> --col <列> --dir <方向>` 核对两种状态。检查 `dynamic_range_warnings`，标出需在运行时用 `api.in_attack_range` 确认的目标。额外伤害和实际索敌另行验证。

用最终规格或简报运行 `calc cost --events`、`calc skill --deploy-at`、`calc dps --window` 和 `calc survival --duration`。算出开局及换人时的费用与部署位、首轮和后续技能与波次的时间差、射程内总伤和击杀时间、齐射承伤和单奶或双奶下可阻挡的秒数。未建模的效果要列出假设和保守估值，缺数据时说明缺口。禁止默认够费、能击杀或能存活，也禁止跳过机制分析和预验直接跑 `lua run`。

## 第四步　汇报并等待确认

《战前分析与大思路》固定分四段汇报。

1. 关卡难点清单，注明路线与时限。
2. 每项难点对应的干员、技能及选择理由。
3. 离线预验结论，给出坐标朝向、费用余量、技能时间差、击杀时间、承伤与治疗余量。
4. 未确认的前提、是否建议空过侦察及理由。

默认等待用户确认后才启动 Player、`scout` 或 `lua run`。只有用户在本次指令中明确要求全自动执行时才跳过等待。仅请求离线分析时到此结束。

## 第五步　实测、修正与交付

指定编队求解时，先执行 `arkrogue scout <规格> --speed-scale 16 --out .local/scout.json`。再用 `range find <规格> --op <干员:技能> --scout .local/scout.json --target-enemy <敌人> --sort-by target_frames` 核实覆盖，用 `range check` 检查接敌片段。空过只反映本次无干预战斗，部署可能改变时序。

每轮记录预期、实测差异与下一项改动。费用断档、技能晚开、伤害不足或倒人时，先用实测数据复算，对照第二步重新分配职责或换技，再验证站位与时机。禁止连续盲调帧号。连续 2 至 3 轮微调无效也要停止调整帧号，重新评估策略前提。

### 编写最小可行脚本

- 编写 `.local/solve.lua`（完整 API 见 [Lua 控轴 API 手册](lua-api.md)）：
  - **优先用态势条件触发**（`api.wait_cost`、`api.wait_until` + `api.in_attack_range`、`when`、`spawn`），避免盲写脆弱的硬编码帧号；
  - 为每个动作写清晰的中文 `reason`（自动沉淀进人类可读作业 `human_guide.md`）；
  - 对关键战术前提写软断言 `api.assert(cond, "说明")`（失败不中断战局，但会立即拍现场快照并在战报顶层告警）。

用 `PARAMS` 暴露站位、阈值等可调整项。优先选肉眼可识别的开技能信号，减少短时间连续操作。确定关键前提失效时用 `api.abort("原因")` 保留现场。

### 单实例无头高速执行

- 多轮迭代时，先启动一个无头常驻 Player 复用热切关（比每轮冷启动快数倍）：
  ```powershell
  arkrogue --state <目录> serve --topic <主题> --headless --speed-scale 16 --detach
  ```
- 提交 Lua 脚本运行并导出战报与可读作业（推荐使用 `--research-dir` 自动保存提交前预登记、`solve.lua` 副本与断点恢复账目，亦兼容 `--ledger`）：
  ```powershell
  arkrogue --state <目录> lua run .local/solve.lua --spec <spec.json> --pid <PID> --research-dir .local/research --hypothesis "前移一格覆盖首波" --out .local/report.json --guide-out .local/guide.md
  ```
- 若遇通信错误、`player.communication_failed` 或 `player.invalid_state`，**先执行恢复核对，禁止盲目重开或覆盖同名 `solve.lua`**：
  ```powershell
  arkrogue --state <目录> lua recover --research-dir .local/research --records-dir <state>/records
  ```
- 跨会话续研时先运行 `arkrogue research init .local/research --spec <spec.json> --goal zero_loss` 建立可迁移研究目录，再用 `arkrogue research resume .local/research` 汇总进度、缓存有效性、待恢复场次与待核实假设，选定完整基准后用 `arkrogue research select .local/research --run <run_id> --reason "完整零损失通关基准"` 固化。
- 全部迭代完成后，务必用 `arkrogue --state <目录> session --pid <PID> quit` 回收常驻进程。

### 批量比较候选方案

网格文件中每名干员对应一组选项，键名与规格中的 `id` 一致。每个参数维度也是非空数组。

~~~json
{"operator_overrides":{"char_151_myrtle":[{"skill":1},{"skill":2}]},"params":{"column":[3,4]}}
~~~

执行 `lua sweep .local/solve.lua --spec <规格> --grid .local/grid.json --ledger .local/experiments.jsonl --hypothesis "调整先锋技能与输出站位" --out .local/ranking.json`。已有无头实例可指定 `--pid`。若要自动复验，先退出自己启动的常驻实例，省略 `--pid` 并加 `--verify-top 1`。用排名中的 `frozen` 文件复验相同技能和模组。

### 结构化归因与定向局部修正

用 `lua history --ledger .local/experiments.jsonl` 回顾假设。用 `lua inspect <战报> --focus death` 或 `--focus leak` 看事发前后，再用 `lua diff <基线> <候选>` 对比。

不要盲目重写整份脚本，按以下优先级读取 `.local/report.json`（字段详解见 [简报与战报字段参考](briefing-and-report.md)）：

0. **`integrity.status` 与 `goal_losses`（最先核对）**：先确认 `integrity.status == "complete"`；若为 `incomplete` / `unknown`，不得依据 `duration_frames` / `actions_per_minute` 排序或宣称零损失，须结合 `recorder_diagnostics.first_error` 与 `missing_ranges` 核查采集缺口。
1. **`script_error`**：若非 `null`，先修复语法错、运行错或死循环超限（常驻 Player 会自动优雅回收至 `EnvironmentReady`）。
2. **`anomalies[]`（最高优先级）**：无论胜负均会生成。默认 `lua inspect` 视图会折叠正常召唤物/装置退场、形态切换/重生与无扣点敌人离场（可用 `--include-normal` 或 `--json` 全量展开），重点关注：
   - `operator_died`：我方干员真正阵亡；
   - `loss_exit` / `unverified_exit`：导致或无法排除耐久/护盾损失的漏怪；
   - `assertion_failed`：违背 `api.assert` 的行号与现场快照；
   - `action_error`：动作被原版合法校验拒绝的原因（如 `insufficient_cost`、`tile_not_buildable`、`skill_not_ready`）；
   - `unscripted_unit_departure`：非脚本触发的离场（已结合 `category` 与 `normal` 字段区分）。
3. **`unit_lifecycle[]`**：快速扫视每名单位与召唤物的部署帧、离场帧与 `by_script` 标记。
4. **`failure_diagnosis.pending_coroutines[]`**：定位未完成协程卡在哪个文件第几行、等待的 `wait_label`。
5. **`snapshots[]`**：仅在需要精查数值/站位/异常状态时，读取对应 `life_lost`、`unit_died`、`enemy_mode_changed`、`assertion_failed` 快照。

### 交付可读作业与稳健性终验

- 通关（`outcome == "win"` 且无预期外 `anomalies`）后，向用户呈现 `.local/guide.md` 人类可读作业。
- 通关后执行复验，并在作业中补充关键视觉信号、操作容错和失败样本。
  ```powershell
  arkrogue --state <目录> lua verify .local/report.json --spec <spec.json> --standard-render --jitter-frames 3 --samples 5 --json
  ```
- 汇报 `pass_rate`、标准模式是否一致（`first_divergence_frame`）与微扰通过率。

### 分层搜索与跨种子比较

先试机制、站位、技能选择、撤退时点和召唤物腾格，找到能改变漏怪路线或扣点结果的方案，再小幅调整时点以扩大容错窗口。同一组局部参数连续两轮没有改善漏怪或扣点，或结果来回波动时，停止加密扫描，改试另一种站位、技能、撤退顺序或腾格安排。

先执行 `validate`，按提示锁定 `box_layout`、`special_enemies` 和 `random_spawns` 的所有槽位。没有特殊敌人时显式指定空的 `events`。未锁定的随机槽位仍会随种子变化。用 `catalog stage` 核对分支，再比较战斗内随机因素。

在 `grid.json` 写入 `{"seeds":[12345,101,202],"params":{"start":[60,65]}}`。也可把 `params` 换成 `cases` 数组。先按完整率、零损胜局比例和胜率筛选，再看最坏单场总损失、首次扣点帧、干员阵亡和操作数。每个候选的 `runs` 保留各场战报和冻结输入。

### 成对候选与动态复跑

先用 `arkrogue catalog operators --ids char_4152_morphs,char_1035_wisdel --include skills,talents,modules --compact --json` 查询候选。名称有歧义时按候选编号核对。复杂 JSON 参数可传文件路径或引号包裹的 `"@file.json"`。

站位成对变化时，网格用 `{"cases":[{"row":2,"col":4},{"row":3,"col":6}]}`。扫参保留不完整场次，但不会自动复验这些场次。胜局先看永久与临时耐久是否都无损，败局先比较首次扣点时间和总损失。

~~~powershell
arkrogue lua verify .local/report.json --spec .local/spec.json --mode script --jitter-frames 3 --samples 5 --research-dir .local/research --json
arkrogue lua verify .local/report.json --spec .local/spec.json --mode replay --jitter-frames 3 --samples 5 --json
~~~

动态策略优先用 `script` 模式测试反应延迟，每次操作延迟 0 到 3 帧，暂停批次只在入口延迟一次。定帧作业用 `replay` 模式测试前后 3 帧的操作窗口。若部署或技能尚未就绪，最多顺延 6 帧，地块不可用等错误直接记录。两种方式都取 5 个样本，分别报告结果。

动态复跑需要原脚本和参数，可指定 `--script .local/solve.lua --params "@params.json"`。定帧回放使用已执行动作。汇报总尝试数、有效胜败局、胜局、零损失胜局、动作错误与不完整场次，说明首次分叉帧。
