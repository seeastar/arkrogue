---
name: arkrogue
description: 使用 ArkRogue 查询主题目录、起草和校验集成战略单场战斗配置、生成战前简报，或在用户授权后通过高速无头 Player、空过侦察与 Native Lua 5.4 脚本自主探索并验证可人类复现的通关解法。
---

# ArkRogue 单关攻略

先确认任务目标、是否获准开战及固定条件。默认保留指定干员、练度、关卡、藏品和种子，只改变允许的战术参数。用户明确开放配队时才扩展候选名单。

- **战前草案或离线分析**只能查目录、起草和校验规格、读简报或查历史。禁止启动 Player、侦察、试验、搜索、复验、续跑、回放或控制战斗。CLI 不可用时注明草案未经校验。
- **实战攻略**先按[解题流程](references/solving-loop.md)分析关卡、站位、费用与技能，给出战术思路并等待用户确认。只有本次明确授权全自动执行时可跳过等待。已有任务先用 `arkr resume pot6` 核对基准和待恢复场次。

## 最短路径

沿用同一 `--state`。源码和便携包在 PowerShell 中都可以用 `./arkr.cmd`。已有记录时直接用 `arkr show pot6 37 --event first-loss` 和 `arkr show pot6 37 --event death` 查证，无需先读战报字段手册。

下例假定已校验规格、已获开战授权，并已用 [Lua](references/lua-api.md) 编写从 `PARAMS` 读取参数的战术。

```powershell
arkr new pot6 --spec battle.json --goal zero-loss --allow-temp-loss --allow delay
arkr brief --task pot6 --summary
arkr try pot6 --script plan.lua --params base.json
arkr select pot6 1.1 --reason "保留已核实的开局，继续调整部署时机"
arkr try pot6 --vary delay=33,35,36
```

每轮只读短摘要。有疑点再用 `arkr show pot6 2 --event first-loss` 或 `arkr compare pot6 2.1 2.2` 查证。需要在限定范围内继续探索时用 `arkr search pot6 --vary delay=30..40`。系统管理无头实例并保存试验，选定基准和记录关键判断时才需要写理由。

通过目标后，按交付形式完成[标准渲染与微扰复验](references/solving-loop.md)，再用 `arkr export pot6 --out guide` 交付。阶段达标、正常胜局、任务达标和严格零损胜局分别说明。

## 按需查阅

- [战斗速查](references/combat-fundamentals.md)和[主题速查](references/topic-mechanics.md)用于配队和数值预验。
- [解题流程](references/solving-loop.md)说明战前确认、固定对比、有限搜索、恢复和交付。
- [Lua 控轴手册](references/lua-api.md)说明策略编写与操作限制。
- [简报与战报字段参考](references/briefing-and-report.md)说明侦察、事件、单位与观测范围。
