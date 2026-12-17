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
  - 优先复用同一 `--state` 的无头常驻 Player（`serve --headless --speed-scale 16 --detach`），再通过 `scout` / `lua run --pid <PID>` 高速迭代；切下一场前确认回到 `EnvironmentReady`，结束时用 `session quit` 回收。

## 通用前置步骤（模式 A / B 共用）

1. 沿用用户选定的 `--state`，运行 `arkrogue status --json` 确认材料、Unity 运行时和常驻会话。便携包在 PowerShell 中可使用 `./arkrogue.cmd`。
2. 用 `arkrogue catalog topic [<主题编号>] --json` 读取主题 Schema 与字段元数据；用 `arkrogue catalog <类别> --query <关键词> --limit 10 --json` 查关卡、干员、藏品、分队；用 `arkrogue catalog stage <关卡编号> --json` 核查关卡细节。
3. 用 `arkrogue draft --stage <关卡> --op <干员[:技能]> --out <规格文件>` 起草，或按目录与主题 Schema 编写 `arkrogue-spec-v1`，执行 `arkrogue validate <规格文件> --json`。对影响结果的缺项（专精、模组、藏品层数）先向用户确认或取得使用默认值的同意。
4. 展示最终关卡、编队、生效摘要和警告；存在阻断错误时先修正。**模式 A 到此结束**（可附加运行纯离线 `arkrogue brief <规格文件> --json` 预览地图、波次与面板）。

## 按需参考手册（模式 B 按阶段加载）

- **自动解题 5 步闭环、迭代归因与终验规范**：见 [解题迭代 SOP](references/solving-loop.md)
- **Native Lua 5.4 沙箱限制、API 速查与实战模板**：见 [Lua 控轴 API 手册](references/lua-api.md)
- **简报、空过侦察、战报异常告警与单位生命周期解读**：见 [简报与战报字段参考](references/briefing-and-report.md)
