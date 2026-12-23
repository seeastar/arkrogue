---
name: arkrogue
description: 使用 ArkRogue 查询主题目录、起草和校验集成战略单场战斗配置、生成战前简报，或在用户授权后通过高速无头 Player、空过侦察与 Native Lua 5.4 脚本自主探索并验证可人类复现的通关解法。
---

# ArkRogue 操作与自动解题指南

默认按指定干员求解。固定用户名单、练度、关卡、藏品和随机种子，只调整允许更换的技能、模组、站位和操作时机。用户明确要求开放配队时，再按机制查找候选干员。已有战报可离线使用 `lua inspect`、`lua diff` 和 `lua history`。

先根据用户意图选择工作模式。

- **模式 A：战前配队草案模式**（用户只要求查目录、配队、预览、校验或看离线简报）：
  - **禁止**运行 `run`、`serve`、`start`、`scout`、`lua run/sweep/verify`、`axis replay` 或 `control`。
  - 无法执行本机 CLI 时，只给标明“未校验”的草案与可自行运行的 `validate <规格文件> --json` 命令，绝不把猜测写成目录匹配或校验通过。
- **模式 B：开战与自动解题寻轴模式**（用户明确要求开战、侦察、写 Lua 轴自动解题或复验，且已确认规格）：
  - 先按[解题流程](references/solving-loop.md)列出难点，用 `brief <规格> --summary --roster-options` 盘点技能与模组，用 `range find`、`range check` 核实站位，再用 `calc` 验证关键数值。在《战前分析与大思路》中提出 3 条战术结构不同的思路，说明是否建议侦察。极简单关可说明理由后减至 1～2 条。向用户汇报，等待确认后才启动 Player、`scout` 或 `lua run`。仅当用户本次明确要求全自动执行时跳过等待。
  - 获准后按需侦察，再复用同一 `--state` 下同主题、同倍率的空闲无头实例。默认并发 3 场，新建时用 `serve --topic <主题> --headless --speed-scale 16 --detach --count 3`。内存紧张降至 2，高配大批量试验可升至 4～6。切关前确认回到 `EnvironmentReady`。结束时用 `session --pid <PID> quit` 逐个回收本轮启动的实例，仅当目录内所有会话都应关闭时用 `session quit --all`。

## 通用前置步骤（模式 A / B 共用）

1. 沿用用户选定的 `--state`，运行 `arkrogue status --json` 确认材料、Unity 运行时和常驻会话。便携包在 PowerShell 中可使用 `./arkrogue.cmd`。
2. 分析关卡先用 `arkrogue brief <关卡编号或规格> --summary`。禁止全文读取 `.local/brief.json` 和 `.local/scout.json`，精查用 `range`、`catalog operator` 或局部字段查询。用 `arkrogue catalog topic [<主题编号>] --json` 读取主题 Schema 与字段元数据；用 `arkrogue catalog <类别> --query <关键词> --limit 10 --json` 查关卡、干员、藏品、分队；用 `arkrogue catalog stage <关卡编号> --json` 核查关卡细节。
3. 两种模式只要涉及具体关卡配队，都须先列出关卡难点，再在指定编队内按机制比较技能与模组。禁止先选热门干员再补理由。用 `arkrogue draft --stage <关卡> --op <干员[:技能]> --out <规格文件>` 起草，或按目录与主题 Schema 编写 `arkrogue-spec-v1`，执行 `arkrogue validate <规格文件> --json`。对影响结果的缺项（专精、模组、藏品层数）先向用户确认或取得使用默认值的同意。
4. 先修正阻断错误。具体关卡配队须用最终规格重读简报，按[解题流程](references/solving-loop.md)第三步核对站位、费用、技能时机和攻防，再分四段汇报，附生效摘要和警告。单纯查目录或校验只回答所问。**模式 A 到此结束**。

## P0 强制核对纪律

1. **模组与实际入场配置核对**：开战前必读 `validate --json` 中的 `summary.operators[*].module_resolution` 与 `battle_input.operators`，关注 `cli.module_special_excluded_by_max` 警告（`module: "max"` 默认排除特限模组）；开战后核对归档 `input.operators`，**仅实际装备可写入结论**。
2. **战报完整性与零损失核实**：读战报先查 `integrity.status` 与 `goal_losses`；当 `integrity.status != "complete"` 时不得做终局/APM 排序，也不得宣称零损失（默认零损失要求永久与临时/护盾总损失均为 `0`）。
3. **断线先恢复、勿覆盖脚本**：遇通信错误、超时或 `player.invalid_state` 时，优先执行 `arkrogue lua recover` 核对原场次归档，禁止盲目重开第二场或覆盖同名脚本（建议先用 `arkrogue research init <目录> --spec <spec.json> --goal zero_loss` 建目录，再配合 `--research-dir <目录>` 记录预登记与脚本副本，跨会话用 `arkrogue research resume <目录>` 续研）。
4. **仅用当前已实现命令**：仅调用当前 CLI 实际存在的子命令与选项（如 `lua inspect --include-normal`、`lua recover`、`session --pid <PID> quit`）。
5. **每轮提炼经验、行动前回读防死循环**：每完成关键离线核实或一轮 `lua sweep` / `lua run` 归因，立即用 `arkrogue research note <目录> --kind round|fact|lesson|rejected` 写入结论（自动同步至 `journal.md`）。评估一轮实验是否有效，**看是否解决了本轮要解决的具体问题**（用 `--verdict solved|partial|unsolved|invalid` 标注，独立于整局胜负），禁止只记“失败，扣 X 点”式流水账，须结合 `lua inspect` 写明 `--cause`（阵亡/漏怪/空转/费用根因）与 `--takeaway`；整局仍败但已解决局部问题的有效改动须保留，并同步用 `--kind lesson` 置顶。禁止把不同思路大杂烩打包成一条笼统的 `rejected` 或堆砌空泛免责套话，每条 `rejected` 只写具体前提（`--condition`）与失败机制。提出新方案、修改脚本、切换方向或上下文压缩后，先运行 `arkrogue research resume <目录>` 回读有效 `fact`、`lesson`、`rejected` 与近 5 轮复盘，禁止无新前提重复验证；前提变化时用 `--supersede <note_id>` 显式推翻或重开。

## 指定编队的试跑与终验

1. **并行试跑**。用 `catalog operators --spec .local/spec.json --include skills,talents,modules --compact --json` 核对编队，实际装备以校验摘要为准。用 `scout` 和 `range find --scout` 校对接敌时间。每条思路独立写脚本，从 `PARAMS` 取值，用 `api.can_deploy`、`api.can_skill` 预检，关键前提失效时调用 `api.abort`。每路每轮选 2～4 个粗变体，合入同一网格的 `cases`，用 `lua sweep --workers 3 --use-residents` 探索 2～3 轮；每轮归因后立即用 `research note` 记入本轮问题、方案与实测结论。
2. **选定主方向**。只比较完整且配置相符的场次，零损胜局可直接打磨。败局先看计入关卡总数的消灭数和漏怪剩余血量，再看跨轮增益。用 `lua inspect --focus life` 和 `lua diff` 核对技能空转与阵亡引起的连锁失守，比较保活和死前撤退回费再部署。自主淘汰无潜力的方向，用 `research note` 记录《思路对比与收束结论》与带前提的 `rejected` 条目。集中改进主方向，改脚本或切方向前先跑 `research resume` 核对已有结论，连续 2～3 轮无进展就转向保留的备选。可行方向都受阻或需放宽锁定条件时再请用户决定。
3. **稳健终验**。通关后降低操作密度，跨种子比较。用 `lua verify --standard-render` 单独检查标准渲染，无头微扰加 `--workers 3 --use-residents`，每种适用模式各跑 5 次。动态脚本用 `--mode script` 延迟 0～3 帧，定帧作业用 `--mode replay` 前后扰动最多 3 帧。交付可见信号、容错范围和失败样本。

## 按需参考手册

- 配队与机制分析参见[战斗速查](references/combat-fundamentals.md)和[主题速查](references/topic-mechanics.md)。

- **自动解题 5 步闭环、迭代归因与终验规范**：见 [解题迭代 SOP](references/solving-loop.md)
- **Native Lua 5.4 沙箱限制、API 速查与实战模板**：见 [Lua 控轴 API 手册](references/lua-api.md)
- **简报、空过侦察、战报异常告警与单位生命周期解读**：见 [简报与战报字段参考](references/briefing-and-report.md)
