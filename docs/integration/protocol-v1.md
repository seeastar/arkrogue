# Player v1 契约

请求和响应使用 UTF-8。冻结输入绑定材料版本、目录和来源清单的 SHA-256。`run --frozen` 与 `start --frozen` 使用相同的材料核对和资源准备流程。[规格定义](../../schemas/cli/battle-spec.schema.json) · [冻结输入](../../schemas/player/battle-input.schema.json) · [示例负载](../../schemas/player/examples.json)

冻结输入的 `roguelike.topic_id` 由主题注册表选择，原生 Player 加载原版主题表时按编号核对。`roguelike.entry` 保存通用入场状态。`roguelike.topic_entry` 可省略，或按需提供零件库存、风向、临时干员、敌人生命比例和主题外层效果。零件库存的估值可为 `null`，原生 Player 仅在给定具体数值时覆盖估值。主题 6 编译器会校验使用估值的藏品或分队。

`box_layout.replace_types` 可列出要移除的原版装置类型，即使本场把其中某类全部留空。Player 仍逐一核对每个新增位置的原版关卡来源、装置别名和类型。

`roguelike.generated_effects.source_mode` 默认为 `reconstructed`。`original_entry` 要求原版入场来源记录，且其 `runes` 数组为空。`rule_set` 保留规则或来源版本，Player 按 `source_mode` 分派。`catalog_sha256` 绑定公共目录与所选主题目录的组合摘要，资源准备和后续切关沿用同一身份。

| 管道 | 请求和响应 |
| --- | --- |
| `\\.\pipe\ArkRogue.<pid>[.<token>]` | 生命周期请求以换行结束。写入携带会话和序号。状态响应返回版本 1、进程、会话、阶段和下一序号。 |
| `\\.\pipe\ArkRogueObserve.<pid>` | 发送 `snapshot`、`units character 0`、`units enemy 0`、`waves` 或 `events 0`，以换行结束。响应使用 `arkrogue-observation-v1`。 |
| `\\.\pipe\ArkRogueDev.<pid>` | 控制与诊断由启动选项分别启用，请求遵循实时通道机器定义。 |

`accepted` 表示请求已接收，`Running` 表示已进入战斗，`EnvironmentReady` 表示清理完毕。观察事件携带流标识，按 `next_cursor` 续读，`gap` 表示更早的事件已移出缓冲区。[协议定义](../../schemas/player/protocol.json) · [请求示例](../../schemas/player/request-examples.json) · [生命周期响应](../../schemas/player/control-response.schema.json) · [观察响应](../../schemas/player/observation.schema.json) · [实时控制](../../schemas/player/dev-channel.schema.json)

资源增量接入核对当前库存、材料与文件身份。终局记录保留本场输入的身份，作战记录保存原版操作日志及回放所需状态，狭路相逢的作战记录包含选敌确认帧。[资源请求](../../schemas/assets/request.schema.json) · [资源计划](../../schemas/assets/plan.schema.json) · [资源清单](../../schemas/player/prepared-resources.schema.json) · [资源增量](../../schemas/player/resource-delta.schema.json) · [会话启动](../../schemas/player/session-start.schema.json) · [会话结果](../../schemas/player/session-result.schema.json) · [作战记录](../../schemas/player/operation-record.schema.json)

命令和 Python 客户端用法见[自动化](automation.md)。
