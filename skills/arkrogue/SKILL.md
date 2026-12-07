---
name: arkrogue
description: 使用 ArkRogue 查询主题目录、配置与校验集成战略单场战斗，并在用户确认后启动独立 Player。
---

# ArkRogue 战前配置

1. 沿用用户选定的 `--state`，运行 `arkrogue status --json` 确认材料、Unity 运行时和常驻会话。用 `arkrogue catalog topic [<主题编号>] --json` 读取主题 Schema、能力、扩展目录和字段元数据。便携包在 PowerShell 中可使用 `./arkrogue.cmd`。
2. 用 `arkrogue catalog <类别> --query <关键词> --limit 10 --json` 查关卡、干员、藏品、分队和用户需要的扩展条目。用 `arkrogue catalog stage <关卡编号> --json` 核查本场关卡细节。已构建多个主题时明确传入 `--topic`。
3. 用 `arkrogue draft --stage <关卡> --op <干员[:技能]> --out <规格文件>` 起草，或按目录和主题 Schema 编写 `arkrogue-spec-v1`。主题扩展字段放入 `topic`。保留用户确认的配置，根据本场适用的选项询问缺失信息。执行 `arkrogue validate <规格文件> --json`，结合 `errors`、`warnings`、`hints` 和生效摘要处理结果。
4. 将最终关卡、编队、生效效果和适用警告呈给用户，确认后用 `run` 启动单场。多场用 `serve --detach`，随后在同一数据目录向该会话执行 `start`。上一场回到 `EnvironmentReady` 后再切关，用 `session quit` 退出常驻会话。用户明确要求自动操作时，使用启用控制的独立 Player 及其 `observe`、`control` 接口。
