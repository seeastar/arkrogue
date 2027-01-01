# Player v1 契约

请求和响应使用 UTF-8。冻结输入绑定材料版本、目录和来源清单的 SHA-256。`run --frozen` 与 `start --frozen` 使用相同的材料核对和资源准备流程。[规格定义](../../schemas/cli/battle-spec.schema.json) · [冻结输入](../../schemas/player/battle-input.schema.json) · [普通关卡冻结输入](../../schemas/player/normal-battle-input.schema.json) · [示例负载](../../schemas/player/examples.json)

普通关卡单场战斗使用 `arkplayer-normal-battle-input-v1`（[normal-battle-input.schema.json](../../schemas/player/normal-battle-input.schema.json)），仅携带 `stage`（含 `difficulty` 与 `diff_group`）、`operators`、`seed` 及可选 `rune_packages`，不含 `roguelike` 与 `stage.node_type`。`catalog_sha256` 绑定公共目录摘要，原生 Player 以原版 `GameModeMeta.DEFAULT` 启动，跳过肉鸽表加载与肉鸽界面插件。

冻结输入的 `roguelike.topic_id` 由主题注册表选择，原生 Player 加载原版主题表时按编号核对。`roguelike.entry` 保存通用入场状态。`roguelike.topic_entry` 可省略，或按需提供零件库存、风向、临时干员、敌人生命比例和主题外层效果。零件库存的估值可为 `null`，原生 Player 仅在给定具体数值时覆盖估值。主题 6 编译器会校验使用估值的藏品或分队。

`box_layout.replace_types` 可列出要移除的原版装置类型，即使本场把其中某类全部留空。Player 仍逐一核对每个新增位置的原版关卡来源、装置别名和类型。

`roguelike.generated_effects.source_mode` 默认为 `reconstructed`。`original_entry` 要求原版入场来源记录，且其 `runes` 数组为空。`rule_set` 保留规则或来源版本，Player 按 `source_mode` 分派。`catalog_sha256` 绑定公共目录与所选主题目录的组合摘要，资源准备和后续切关沿用同一身份。

| 管道 | 请求和响应 |
| --- | --- |
| `\\.\pipe\ArkRogue.<pid>[.<token>]` | 生命周期请求以换行结束。写入携带会话和序号。状态响应返回版本 1、进程、会话、阶段和下一序号。 |
| `\\.\pipe\ArkRogueObserve.<pid>` | 发送 `snapshot`、`units character 0`、`units enemy 0`、`cards 0`、`devices 0`、`waves` 或 `events 0`，以换行结束。响应使用 `arkrogue-observation-v1`。 |
| `\\.\pipe\ArkRogueDev.<pid>` | 控制与诊断由启动选项分别启用，请求遵循实时通道机器定义。 |

`accepted` 表示请求已接收，`Running` 表示已进入战斗，`EnvironmentReady` 表示清理完毕。观察事件携带流标识，按 `next_cursor` 续读，`gap` 表示更早的事件已移出缓冲区。[协议定义](../../schemas/player/protocol.json) · [请求示例](../../schemas/player/request-examples.json) · [生命周期响应](../../schemas/player/control-response.schema.json) · [观察响应](../../schemas/player/observation.schema.json) · [实时控制](../../schemas/player/dev-channel.schema.json)

在 `units character 0` 或 `units enemy 0` 末尾加 ` detail` 可读取位置、当前攻击范围、属性、异常状态、元素值、增益效果、召唤物宿主与技能等详情。旧请求保留原有字段。Python 客户端默认请求详情，旧版 Player 拒绝该语法时会回退。手牌、装置和单位查询均用 `next_offset` 翻页。装置查询包含敌我场上装置与特殊地块，场上装置带 `collection` 区分阵营。召唤物的 `owner_uid` 在宿主在场时指向宿主的 `instance_uid`，并附带 `owner_card_uid`。

`snapshot.frame.cost_rate` 根据原版费用计时周期估算，锁费时为零。`elemental_damage.ep_by_type` 是原版当前元素值，顺序为无类型、神经、侵蚀、灼燃、凋亡、愤怒。`distance_to_exit` 来自原版游标，等待节点可能使它远大于实际格数。`is_transitioning` 表示复活状态，`mode_index` 为当前模式。`can_manual_stop` 取自原版 `BasicSkill.IsSuspendable()`，同时提供弹药数（`skill_is_ammo`/`skill_ammo`/`skill_max_ammo`）、过载状态与进度（`skill_is_overload`/`skill_is_overloaded`/`skill_overload_ratio`/`skill_overload_remaining_progress`）、蓄力状态（`skill_has_chant`/`skill_in_chant`/`skill_chant_progress`）、已释放次数（`skill_trigger_count`）与切换态（`skill_toggled`）。

[空过侦察启动请求](../../schemas/player/scout-start.schema.json)通过现有 `start` 提交准备记录路径和位置采样间隔，采集器只在该场生效。[Lua 战术脚本启动请求](../../schemas/player/lua-session-start.schema.json)同样通过现有 `start` 提交准备记录路径与脚本路径/SHA-256，在 Native Lua 5.4 沙箱内按逻辑帧执行并在归档旁输出 `.lua.json` 战报。`lua_script.params_json` 可选，值为最多 32 KiB 的 UTF-8 JSON 对象字符串。脚本提前中止沿用会话结束流程，归档保留 `user_ended`，Lua 战报通过 `outcome=aborted` 和 `aborted.frame/reason` 区分脚本早停。普通启动、作战轴与回放的请求格式不变。

资源增量接入核对当前库存、材料与文件身份。终局记录保留本场输入的身份，作战记录保存原版操作日志及回放所需状态，狭路相逢的作战记录包含选敌确认帧。[资源请求](../../schemas/assets/request.schema.json) · [资源计划](../../schemas/assets/plan.schema.json) · [资源清单](../../schemas/player/prepared-resources.schema.json) · [资源增量](../../schemas/player/resource-delta.schema.json) · [会话启动](../../schemas/player/session-start.schema.json) · [会话结果](../../schemas/player/session-result.schema.json) · [作战记录](../../schemas/player/operation-record.schema.json)

命令和 Python 客户端用法见[自动化](automation.md)。
