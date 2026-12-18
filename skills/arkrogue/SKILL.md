---
name: arkrogue
description: 使用 ArkRogue 查询主题目录、起草和校验集成战略单场战斗配置、生成战前简报，或在用户授权后通过高速无头 Player、空过侦察与 Native Lua 5.4 脚本自主探索并验证可人类复现的通关解法。
---

# ArkRogue 操作与自动解题指南

先根据用户意图选择工作模式，严格遵守边界红线：

- **模式 A：战前配队草案模式**（用户只要求查目录、配队、预览、校验或看离线简报）：
  - **禁止**运行 `run`、`serve`、`start`、`scout`、`lua`、`axis replay` 或 `control`。
  - 无法执行本机 CLI 时，只给标明“未校验”的草案与可自行运行的 `validate <规格文件> --json` 命令，绝不把猜测写成目录匹配或校验通过。
- **模式 B：开战与自动解题寻轴模式**（用户明确要求开战、侦察、写 Lua 轴自动解题或复验，且已确认规格）：
  - 先按[解题流程](references/solving-loop.md)列出难点，按机制选人选技，用 `range find`、`range check` 核实站位，再用 `arkrogue.spec.calc` 验证关键数值。向用户汇报《战前分析与大思路》及是否建议侦察，等待确认后才启动 Player、`scout` 或 `lua run`。仅当用户本次明确要求全自动执行时跳过等待。
  - 获准执行后优先复用同一 `--state` 的无头常驻 Player（`serve --headless --speed-scale 16 --detach`），再通过 `scout` / `lua run --pid <PID>` 高速迭代；切下一场前确认回到 `EnvironmentReady`，结束时用 `session quit` 回收。

## 通用前置步骤（模式 A / B 共用）

1. 沿用用户选定的 `--state`，运行 `arkrogue status --json` 确认材料、Unity 运行时和常驻会话。便携包在 PowerShell 中可使用 `./arkrogue.cmd`。
2. 分析关卡先用 `arkrogue brief <关卡编号或规格> --summary`。禁止全文读取 `.local/brief.json` 和 `.local/scout.json`，精查用 `range`、`catalog operator` 或局部字段查询。用 `arkrogue catalog topic [<主题编号>] --json` 读取主题 Schema 与字段元数据；用 `arkrogue catalog <类别> --query <关键词> --limit 10 --json` 查关卡、干员、藏品、分队；用 `arkrogue catalog stage <关卡编号> --json` 核查关卡细节。
3. 两种模式只要涉及具体关卡配队，都须先列出关卡难点，再在允许的干员池内按机制检索、比较技能。禁止先选热门干员再补理由。用 `arkrogue draft --stage <关卡> --op <干员[:技能]> --out <规格文件>` 起草，或按目录与主题 Schema 编写 `arkrogue-spec-v1`，执行 `arkrogue validate <规格文件> --json`。对影响结果的缺项（专精、模组、藏品层数）先向用户确认或取得使用默认值的同意。
4. 先修正阻断错误。具体关卡配队须用最终规格重读简报，按[解题流程](references/solving-loop.md)第三步核对站位、费用、技能时机和攻防，再分四段汇报，附生效摘要和警告。单纯查目录或校验只回答所问。**模式 A 到此结束**。

## 按需参考手册

- 配队与机制分析参见[战斗速查](references/combat-fundamentals.md)和[主题速查](references/topic-mechanics.md)。

- **自动解题 5 步闭环、迭代归因与终验规范**：见 [解题迭代 SOP](references/solving-loop.md)
- **Native Lua 5.4 沙箱限制、API 速查与实战模板**：见 [Lua 控轴 API 手册](references/lua-api.md)
- **简报、空过侦察、战报异常告警与单位生命周期解读**：见 [简报与战报字段参考](references/briefing-and-report.md)
