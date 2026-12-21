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
  - 先按[解题流程](references/solving-loop.md)列出难点，用 `brief <规格> --summary --roster-options` 盘点技能与模组，用 `range find`、`range check` 核实站位，再用 `calc` 验证关键数值。向用户汇报《战前分析与大思路》及是否建议侦察，等待确认后才启动 Player、`scout` 或 `lua run`。仅当用户本次明确要求全自动执行时跳过等待。
  - 获准执行后优先复用同一 `--state` 的无头常驻 Player（`serve --headless --speed-scale 16 --detach`），再通过 `scout` / `lua run --pid <PID>` 高速迭代；切下一场前确认回到 `EnvironmentReady`，结束时用 `session --pid <PID> quit` 回收。

## 通用前置步骤（模式 A / B 共用）

1. 沿用用户选定的 `--state`，运行 `arkrogue status --json` 确认材料、Unity 运行时和常驻会话。便携包在 PowerShell 中可使用 `./arkrogue.cmd`。
2. 分析关卡先用 `arkrogue brief <关卡编号或规格> --summary`。禁止全文读取 `.local/brief.json` 和 `.local/scout.json`，精查用 `range`、`catalog operator` 或局部字段查询。用 `arkrogue catalog topic [<主题编号>] --json` 读取主题 Schema 与字段元数据；用 `arkrogue catalog <类别> --query <关键词> --limit 10 --json` 查关卡、干员、藏品、分队；用 `arkrogue catalog stage <关卡编号> --json` 核查关卡细节。
3. 两种模式只要涉及具体关卡配队，都须先列出关卡难点，再在指定编队内按机制比较技能与模组。禁止先选热门干员再补理由。用 `arkrogue draft --stage <关卡> --op <干员[:技能]> --out <规格文件>` 起草，或按目录与主题 Schema 编写 `arkrogue-spec-v1`，执行 `arkrogue validate <规格文件> --json`。对影响结果的缺项（专精、模组、藏品层数）先向用户确认或取得使用默认值的同意。
4. 先修正阻断错误。具体关卡配队须用最终规格重读简报，按[解题流程](references/solving-loop.md)第三步核对站位、费用、技能时机和攻防，再分四段汇报，附生效摘要和警告。单纯查目录或校验只回答所问。**模式 A 到此结束**。

## P0 强制核对纪律

1. **模组与实际入场配置核对**：开战前必读 `validate --json` 中的 `summary.operators[*].module_resolution` 与 `battle_input.operators`，关注 `cli.module_special_excluded_by_max` 警告（`module: "max"` 默认排除特限模组）；开战后核对归档 `input.operators`，**仅实际装备可写入结论**。
2. **战报完整性与零损失核实**：读战报先查 `integrity.status` 与 `goal_losses`；当 `integrity.status != "complete"` 时不得做终局/APM 排序，也不得宣称零损失（默认零损失要求永久与临时/护盾总损失均为 `0`）。
3. **断线先恢复、勿覆盖脚本**：遇通信错误、超时或 `player.invalid_state` 时，优先执行 `arkrogue lua recover` 核对原场次归档，禁止盲目重开第二场或覆盖同名 `solve.lua`（建议先用 `arkrogue research init <目录> --spec <spec.json> --goal zero_loss` 建目录，再配合 `--research-dir <目录>` 记录预登记与脚本副本，跨会话用 `arkrogue research resume <目录>` 续研）。
4. **仅用当前已实现命令**：仅调用当前 CLI 实际存在的子命令与选项（如 `lua inspect --include-normal`、`lua recover`、`session --pid <PID> quit`）。

## 指定编队的试跑与终验

用 `scout` 和 `range find --scout` 找到实测接敌时间窗。让 Lua 从 `PARAMS` 读取候选值，关键条件失效时调用 `api.abort`。每轮用 `--ledger` 和 `--hypothesis` 记录假设，结合 `lua inspect` 与 `lua diff` 判断原因。用 `catalog operators --spec .local/spec.json --include skills,talents,modules --compact --json` 批量查阅编队，实际装备以校验摘要为准。部署与开技能前可用 `api.can_deploy`、`api.can_skill` 检查条件。通过 `lua inspect --focus life` 查耐久变化，按需缩小到秒数区间追踪攻击。多个候选用 `lua sweep` 对比，成对坐标放进 `cases`。只采用完整且配置一致的胜局。动态策略用 `lua verify --mode script` 复跑，定帧作业用 `--mode replay` 回放。通关后执行标准渲染和五次 ±3 帧微扰复验，交付时写明可见触发信号和容错范围。

## 按需参考手册

- 配队与机制分析参见[战斗速查](references/combat-fundamentals.md)和[主题速查](references/topic-mechanics.md)。

- **自动解题 5 步闭环、迭代归因与终验规范**：见 [解题迭代 SOP](references/solving-loop.md)
- **Native Lua 5.4 沙箱限制、API 速查与实战模板**：见 [Lua 控轴 API 手册](references/lua-api.md)
- **简报、空过侦察、战报异常告警与单位生命周期解读**：见 [简报与战报字段参考](references/briefing-and-report.md)
