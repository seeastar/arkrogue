# ArkRogue 自动解题流程

## 第一步　离线拆解

沿用当前数据目录，先执行 `arkrogue brief <规格> --summary --roster-options --out .local/brief.json`。先读费用行，记下初始费用、自然回费速度、费用上限和部署上限。若缺失，标为未知。地图从上向下画，坐标以左下角为原点，行向上、列向右。列出装置和宝箱的坐标与触发条件、地形、敌人双抗与能力、确定波次和并发峰值。按威胁出现的时间、路线和后果归纳 3 至 5 条核心难点。把随机分支和无法估算的效果单列。

禁止全文读取 `.local/brief.json` 或 `.local/scout.json`。按[简报与战报字段参考](briefing-and-report.md)只取所需字段。只有原表描述和 `blackboard` 仍无法解释隐藏机制时，才到 PRTS 核对单个词条，注明来源和仍未知之处。

## 第二步　针对机制选人

对照[战斗速查](combat-fundamentals.md)和[主题速查](topic-mechanics.md)，用户锁定编队时保持原练度，只比较可调整的技能、模组与站位，指定干员池时只在池内筛选，缺少解法要说明缺口。自主配队时按难点用 `catalog operators --query <机制> --json` 检索（可叠加 `--profession`、`--position` 过滤职业与站位类型），用速查中的 Python 示例按控制覆盖、技力回转、费用、攻击与间隔初筛前五名，再用 `catalog operator <干员>` 核实特性、天赋、技能持续方式、技力与模组。明确每名干员解决哪个威胁，避免套用固定编队。检查投锋回费期间的阻挡变化、召唤物合体条件等。逐项核对每个候选技能，说明为何优于该干员的其他技能。

1. 效果能否解决对应路线的威胁，敌人是否免疫。
2. 初始技力、消耗、回复方式和持续时间能否赶上首波与下一波。
3. 是否满足反隐、控制、治疗、驱散、增益或阻挡变化等必要条件。
4. 按敌人防御与法抗计算单段伤害，判断破甲、减抗和总伤是否够用。

禁止凭印象先定热门强卡再补理由。写入规格后运行 `validate --json`，必查 `summary.operators[*].module_resolution`、`warnings`（尤其 `cli.module_special_excluded_by_max`）与 `battle_input.operators`；仅实际入场装备可作为结论前提。

## 第三步　验证站位与关键数值

用 `range find <规格> --op <干员:技能> --cover-route <路线号> --avoid-device <装置名>` 找候选，再用 `range check <规格> --op <干员:技能> --row <行> --col <列> --dir <方向>` 核对两种状态。换模组改射程或需单独核对普攻/技能范围时，加 `--module`、`--scope`、`--range-id` 或 `--extra-tiles`。检查 `dynamic_range_warnings`，标出需在运行时用 `api.in_attack_range` 确认的目标。额外伤害和实际索敌另行验证。

用最终规格或简报运行 `calc cost --events`、`calc skill --deploy-at`、`calc dps --window` 和 `calc survival --duration`。算出开局及换人时的费用与部署位、首轮和后续技能与波次的时间差、射程内总伤和击杀时间、齐射承伤和单奶或双奶下可阻挡的秒数。未建模的效果要列出假设和保守估值，缺数据时说明缺口。禁止默认够费、能击杀或能存活，也禁止跳过机制分析和预验直接跑 `lua run`。

## 第四步　汇报并等待确认

《战前分析与大思路》固定分四段汇报。

1. 关卡难点清单，注明路线与时限。
2. 默认提出 3 条思路，逐路说明各项难点由谁应对、用什么技能及理由。
3. 分别给出各路离线预验结论，给出坐标朝向、费用余量、技能时间差、击杀时间、承伤与治疗余量。
4. 未确认的前提、是否建议空过侦察及理由。

参考[战斗速查](combat-fundamentals.md)中的宏观战术原型。各路至少在战术机制、主杀伤区或防线位置、改变职责的技能或模组搭配、留场保活或撤退轮转上有实质区别。同一方案移动一格或调整 30 帧只算变体。极简单关可说明理由后减至 1～2 路。

默认等待用户确认后才启动 Player、`scout` 或 `lua run`。只有用户在本次指令中明确要求全自动执行时才跳过等待。仅请求离线分析时到此结束。

## 第五步　实测、修正与交付

### 校对接敌时间与准备并发试验

指定编队求解或需要侦察时，先执行 `arkrogue scout <规格> --speed-scale 16 --out .local/scout.json`。再用 `range find <规格> --op <干员:技能> --scout .local/scout.json --target-enemy <敌人> --sort-by target_frames` 核实覆盖，用 `range check` 检查接敌片段。逐路修正站位和技能时序。空过只反映本次无干预战斗，部署可能改变时序。

每轮记录预期、实测差异与下一项改动。费用断档、技能晚开、伤害不足或倒人时，先用实测数据复算，对照第二步重新分配职责或换技，再验证站位与时机。禁止连续盲调帧号。连续 2 至 3 轮微调无效也要停止调整帧号，重新评估策略前提。

沿用同一数据目录，先查 `status --json`，记录已有进程号。默认同时跑 3 场，复用同主题、同倍率且处于 `EnvironmentReady` 的空闲无头实例，只补足缺额。每个实例暂按约 1.3～1.6 GiB 估算，以本机实测为准。内存紧张降至 2，高配大批量试验可升至 4～6，同步调整 `--workers`。从零启动示例：

~~~powershell
arkrogue --state <目录> serve --topic <主题> --headless --speed-scale 16 --detach --count 3
arkrogue --state <目录> research init .local/research --spec .local/spec.json --goal zero_loss
~~~

同一课题只初始化一次（允许临时生命损失或限定可变项时可加 `--allow-temp-loss`、`--allow-var`），初始化会同步在研究目录内生成 `journal.md` 骨架。跨会话、上下文压缩后，以及每轮修改脚本或切换方向前，先用 `arkrogue research resume .local/research` 回读缓存、待恢复场次、当前有效事实、已否决假设与最近 5 轮复盘（全量历史按需翻查 `journal.md`）。通信中断、超时或出现 `player.invalid_state` 时，先运行 `arkrogue --state <目录> lua recover --research-dir .local/research --records-dir <state>/records`（迁移无账目历史归档时可加 `--import-history`），核对归档后再决定是否补跑，禁止覆盖原脚本。

### 并行探索 2～3 轮

在 `.local/plans/` 下分别编写 `plan_a.lua`、`plan_b.lua`、`plan_c.lua`，修改脚本时另存带轮次的版本。按 [Lua 控轴手册](lua-api.md)用 `api.wait_cost`、`api.wait_until`、`api.in_attack_range`、`when` 或 `spawn` 根据战况触发动作。从 `PARAMS` 取候选值，每个动作写明中文 `reason` 和肉眼可见的信号。用 `api.assert` 标记偏离预期的现场，必要前提失效时用 `api.abort` 结束本场。

每轮每路选 2～4 个粗变体，三路共 6～12 场，放在同一份网格中。以下为 `.local/plans/grid_r1.json`。脚本路径相对网格文件，每项代表一个具体组合。示例假设编队含桃金娘且允许换技能，实际只填写已核实可用的技能、模组和站位。

~~~json
{
  "cases": [
    {"script":"plan_a.lua","label":"前压左列","params":{"column":3}},
    {"script":"plan_a.lua","label":"前压右列","params":{"column":5}},
    {"script":"plan_b.lua","label":"收口两敌开技","params":{"targets":2}},
    {"script":"plan_b.lua","label":"收口四敌开技","params":{"targets":4}},
    {"script":"plan_c.lua","label":"轮转快速回费","params":{"threshold":0.3},"operator_overrides":{"char_151_myrtle":{"skill":1}}},
    {"script":"plan_c.lua","label":"轮转兼顾治疗","params":{"threshold":0.3},"operator_overrides":{"char_151_myrtle":{"skill":2}}}
  ]
}
~~~

~~~powershell
arkrogue --state <目录> lua sweep --spec .local/spec.json --grid .local/plans/grid_r1.json --workers 3 --use-residents --research-dir .local/research --hypothesis "比较前压、收口与撤退轮转" --out .local/plans/ranking_r1.json
~~~

下一轮同步更换网格和结果文件的轮次编号。指定实例时用 `--pids <PID1>,<PID2>,<PID3>` 替换 `--use-residents`。可用 `--verify-top 1` 自动复验工具排名靠前的合格胜局。以下判据用于阅读战报后自主选择方向，不能直接照搬工具排序。

### 分层比较与提前淘汰

1. **先查完整性和配置**。凡 `integrity.status != "complete"`，只用于查错，不参与晋级。核对入场配置与候选一致，先排除脚本、动作和断言错误，避免误判战术。
2. **再看结果**。完整零损胜局优先，其次是普通胜局，最后是败局。用 `goal_losses` 核对永久及临时耐久损失。已有可信零损胜局就结束广度探索，直接打磨和终验。
3. **败局比较实际进度**。同一出怪分支下，若总数和剩余数口径一致，且计数减少只来自消灭和扣点离场，可估算计入关卡总数的消灭数为关卡总数减 `terminal_summary.remaining_enemies` 再减 `loss_exit_count`。扣点敌人数与扣掉的耐久点数要分开。遇到召唤、转阶段、无扣点离场或归因不明时逐个核对，无法确认就标未知。单列精英和首领是否击杀。结合漏怪数量、`leaked_total_hp` 和同类漏怪各自的剩余生命占比判断还差多少伤害。缺血量记录时不当作残血。排名中的 `first_loss_frame` 只辅助定位，单纯延后扣点而清怪和有效输出都很低的方向可提前淘汰。
4. **看每轮增益**。同一路在相同种子和条件下比较相邻两轮最佳完整场次，记录消灭数增加量、漏怪剩余血量降幅（上轮减本轮）和实战总输出增加量。核对新增伤害是否落在关键目标上。优先继续有明确改善或仍有技能可用的方向。

### 结构化归因、落盘记账与定向局部修正

用 `arkrogue research resume .local/research` 回顾已有有效结论与近轮复盘，另有账本时可用 `lua history --ledger .local/experiments.jsonl`。用 `lua inspect <战报> --focus death` 或 `--focus leak` 看事发前后，再用 `lua diff <基线> <候选>` 对比。

每轮归因完成后，**必须立即**通过 `research note` 将根因与可复用经验写入 `journal.jsonl`（自动刷新 `journal.md`），禁止只记“失败，损失 X 点，首次扣血第 Y 帧”式流水账：

~~~powershell
arkrogue research note .local/research --kind round --verdict solved --problem "维什戴尔先下导致召唤物占位阻挡后续部署" --solution "将维什戴尔调整到其余四人之后部署" --result "五人均成功部署，首次扣血推迟至3008帧（整局仍败）" --cause "占位冲突已解除，后续失守因冲锋波爆发偏晚" --takeaway "保留后置部署顺序，下轮集中调爆发窗口" --run <run_id>
arkrogue research note .local/research --kind lesson --condition "五人编队含维什戴尔" --summary "维什戴尔必须后于其余四人部署，避免召唤物占位打乱开局" --run <run_id>
arkrogue research note .local/research --kind fact --summary "右路精英高防低抗，物理平A收益极低" --evidence brief --evidence calc
arkrogue research note .local/research --kind rejected --condition "前压左列且仅单先锋回费" --summary "第18秒费用缺6点导致防线断档" --run <run_id>
~~~

- **目标导向评估（不以整局胜负论单轮成败）**：判断一轮实验是否有效，看的是**是否解决了本轮要解决的问题**（`--verdict solved|partial|unsolved|invalid`）。即使整局仍败，只要局部问题已解决（如解除占位冲突、让关键干员顺利入场、保住前段防线），就须保留改动并立即用 `--kind lesson` 置顶沉淀，禁止因整局 `lose` 而把有效改动一并丢弃或归入 `rejected`。
- **反流水账与反大杂烩**：`round` 必须结合 `lua inspect` 写明 `--cause`（谁先倒、漏了什么怪、技能空转还是费用/伤害不足）与 `--takeaway`；禁止把多种不同思路合并成一条笼统的 `rejected`，也不要堆砌“其他站位/技能需另行判断”等空泛免责套话。
- **禁止无新前提重复验证，允许凭新前提重开**：提出新变体或换方向前先核对 `research resume` 中的有效 `fact`、`lesson` 与 `rejected`，条件未变时不得重测；若发现新变量改变了原 `--condition`，用 `--supersede <note_id>` 显式推翻旧条目并记录新前提。

不要盲目重写整份脚本，按以下优先级读取候选对应的战报（字段详解见 [简报与战报字段参考](briefing-and-report.md)）：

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

结合 `skill_activation_count`、`skill_active_frames` 检查少开或空转，再用 `hit_count` 和 `damage_by_target` 核对命中与实际扣血。后者只列前五个目标。少开先查等待条件，空转先换接敌点或开技信号。技能已充分覆盖、全员存活仍大量漏怪且无增益时，可淘汰该方向。

用排名中的 `operator_deaths` 找出倒人场次，按时间核对首个阵亡、阻挡变化和漏怪的先后。若首个阵亡引发连锁失守，先试调序、换位或补治疗保活。若任务已完成或下一击致死，试[死前主动撤退](lua-api.md)，核实实际回费、腾出的部署位、再部署冷却与接替者到位时间，检查撤退后是否漏怪。

### 选定主方向与回溯

首轮即可淘汰机制免疫、费用或部署位无法满足等已证实无解的方向，并用 `arkrogue research note .local/research --kind rejected --condition "<前提>" --summary "<原因>"` 落盘。至少两路仍有潜力时继续比较，最多 3 轮。收束时用 `research note` 记录《思路对比与收束结论》，逐路写下最佳场次编号、胜负和损失、消灭数与漏怪残血、跨轮变化、保留或淘汰理由。选 1 条主方向，保存 1 条次优可行方向的脚本、参数和冻结输入供回溯。只有一路可行时说明原因。

集中解决主方向的漏怪和非计划阵亡。单场调试时可指定本轮空闲实例，用候选的冻结输入、脚本和参数导出作业。每次另存战报和作业，核对与选定场次一致后再交付。

~~~powershell
arkrogue --state <目录> lua run .local/plans/plan_a.lua --frozen .local/frozen.json --params "@params.json" --pid <PID> --research-dir .local/research --out .local/report.json --guide-out .local/guide.md
~~~

局部参数连续两轮无改善就停止细调，改试站位、技能、撤退顺序或召唤物腾格。主方向连续 2～3 轮无实质进展时，自动切换到备选的最佳场次继续。获准试跑后无需逐轮请示。仅在可行方向全部受阻或必须放宽用户锁定条件时暂停，汇报最佳结果、卡点和建议调整的最小条件。

### 扩大容错与跨种子比较

通关后按 `peak_actions_10s` 找操作最密集的片段，减少连点，扩大部署和开技窗口。单脚本扫参可用顶层 `params` 与 `operator_overrides` 的非空数组做组合，需保持坐标配对时用 `{"cases":[{"row":2,"col":4},{"row":3,"col":6}]}`。这两种写法都需给 `lua sweep` 传入脚本路径。

先执行 `validate`，按提示锁定 `box_layout`、`special_enemies` 和 `random_spawns` 的所有槽位。没有特殊敌人时显式指定空的 `events`。未锁定的随机槽位仍会随种子变化。用 `catalog stage` 核对分支，再比较战斗内随机因素。

在 `grid.json` 写入 `{"seeds":[12345,101,202],"params":{"start":[60,65]}}`。也可把 `params` 换成 `cases` 数组。先按完整率、零损胜局比例和胜率筛选，再看最坏单场总损失、干员阵亡和操作数。每个候选的 `runs` 保留各场战报和冻结输入。对已选定的单场胜局，也可直接用 `lua verify` 加 `--seeds 101,202` 做跨种子复验。

### 稳健终验与交付

选定完整、配置相符且无预期外异常的胜局。用 `research select .local/research --run <run_id> --reason "完整零损失通关基准"` 记录实际选择理由。以下战报和 `frozen` 文件路径替换成同一场的实际路径。标准渲染单独执行，预留一个运行槽位。无头微扰按交付形式选择对应命令。

~~~powershell
arkrogue --state <目录> lua verify .local/report.json --frozen .local/frozen.json --standard-render --json
arkrogue --state <目录> lua verify .local/report.json --frozen .local/frozen.json --mode script --jitter-frames 3 --samples 5 --workers 3 --use-residents --research-dir .local/research --json
arkrogue --state <目录> lua verify .local/report.json --frozen .local/frozen.json --mode replay --jitter-frames 3 --samples 5 --workers 3 --use-residents --json
~~~

动态策略优先用 `script` 模式测试反应延迟，每次操作延迟 0 到 3 帧，暂停批次只在入口延迟一次。定帧作业用 `replay` 模式测试前后 3 帧的操作窗口。若部署或技能尚未就绪，最多顺延 6 帧，地块不可用等错误直接记录。两种形式都交付时各取 5 个样本，分别报告结果。

动态复跑需要原脚本和参数，可指定 `--script .local/plans/plan_a.lua --params "@params.json"`。定帧回放使用已执行动作。汇报总尝试数、有效胜败局、胜局、零损失胜局、动作错误与不完整场次，说明首次分叉帧。

交付可读作业，写清可见触发信号、容错范围和失败样本，分别报告标准渲染是否一致、`first_divergence_frame` 和微扰 `pass_rate`。结束或暂停时用 `arkrogue --state <目录> session --pid <PID> quit` 逐一回收本轮启动的实例。仅当确认该目录所有常驻会话都应退出时使用 `session quit --all`。
