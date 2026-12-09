---
name: arkrogue
description: 使用 ArkRogue 查询主题目录、起草和校验集成战略单场战斗配置；只在用户要求开战并确认规格后启动独立 Player。
---

# ArkRogue 战前配置

用户只要求填写、预览或校验时，进入草案模式：不要运行 `run`、`serve`、`start`、`axis replay` 或 `control`。无法执行用户本机 CLI 时，只给标明“未校验”的草案、待确认的字段和可自行运行的 `validate <规格文件> --json` 命令，不把猜测写成目录匹配或校验成功。

1. 沿用用户选定的 `--state`，运行 `arkrogue status --json` 确认材料、Unity 运行时和常驻会话。用 `arkrogue catalog topic [<主题编号>] --json` 读取主题 Schema、能力、扩展目录和字段元数据。便携包在 PowerShell 中可使用 `./arkrogue.cmd`。
2. 用 `arkrogue catalog <类别> --query <关键词> --limit 10 --json` 查关卡、干员、藏品、分队和用户需要的扩展条目。用 `arkrogue catalog stage <关卡编号> --json` 核查本场关卡细节。已构建多个主题时明确传入 `--topic`。
3. 用 `arkrogue draft --stage <关卡> --op <干员[:技能]> --out <规格文件>` 起草，或按目录和主题 Schema 编写 `arkrogue-spec-v1`。主题扩展字段放入 `topic`。保留用户确认的配置，对影响结果的缺项（如专精、模组或藏品层数）先询问或取得使用默认值的同意；不用逐项追问无关字段。执行 `arkrogue validate <规格文件> --json`，结合 `errors`、`warnings`、`hints` 和生效摘要处理结果。
4. 展示最终关卡、编队、生效摘要和警告；有阻断错误先修正，不提交。草案模式到此停止。只有用户要实际开战且确认规格时，才用 `run` 启动单场，或在同一数据目录复用已有常驻会话（没有才 `serve --detach`），等 `EnvironmentReady` 后执行 `start`。以该场 `session status` 的 `state_name: Running` 确认进入战斗；切下一场前等待 `EnvironmentReady`，结束常驻会话用 `session quit`。只读观察不需要控制权限；程序操作战斗须用户明确要求且 Player 已启用控制。
