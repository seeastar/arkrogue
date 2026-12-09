# AI 摸轴 P0 本地验收

本页适用于带 P0 实验入口的源码构建。无头结果只筛候选；同一条轴必须用新的独立 Player 在**有头、正常 1×**下按原顺序回放并获胜，才算本流程的有效轴。下面是验收步骤，不是本地实测记录。

## 先验哪一层

| 验证 | 能确认 | 不能替代 |
| --- | --- | --- |
| 无客户端 Python 检查、合成数据 | 命令参数、结果字段、输入与报告身份、断档和拒绝分支 | 原版逻辑帧是否推进、伤害/死因、显示和结算 |
| Linux 交叉编译、链接 Windows x64 产物 | 本次 C++ 源码能否通过对应编译和链接检查 | Windows MSVC 构建、Unity 加载和实机操作；交叉产物不是发布包 |
| Windows x64 独立 Player + 兼容材料 | 首帧、原版消费帧、观察覆盖、无头运行与有头终验 | 未测关卡、未测速度或其他客户端版本 |

在仓库根目录依[构建说明](build-and-release.md)准备 Python 3.12 和与 CLI 同一版本的 Player。Windows 无客户端门禁运行 `python tools/check_opensource_hygiene.py`，原生 Player 按说明用 MSVC 构建。Linux 源码卫生检查使用 `python tools/check_opensource_hygiene.py --tree-only`；定向跑会话、控制、观测和作战轴的合成 `unittest`。完整套件含 Windows 专用语义，不能把 Linux 上的缺项当成已通过。记录实际命令、退出码以及通过、跳过和待实机的范围。

选择专用的、已准备兼容材料的 state，先查 `python -m arkrogue --state "$state" status --json` 的 `unity_ready` 和材料版本。下文的 `$state`、`$spec`、`$axis`、`$frozen` 是本机路径；`$playerPid`、`$unitUid`、`$requestId` 和 `$attemptId` 取自本轮输出。`$card`、`$row`、`$col` 选本局可部署的手牌与合法地块，`$enemyId` 选计划中尚未入场的敌人 ID。只操作本项目独立 Player；官方客户端安装目录只读。战斗输入、日志、游戏材料及编译产物不要提交仓库。

## 1. 首帧接管与控制回执

~~~powershell
$env:PYTHONUTF8 = '1'
python -m arkrogue --state "$state" serve --detach --enable-control --pause-on-start
# $playerPid 取 listening 的 pid；等 session status 的 state_name 为 EnvironmentReady。
python -m arkrogue --state "$state" session --pid $playerPid status --json
python -m arkrogue --state "$state" start "$spec" --pid $playerPid
python -m arkrogue --state "$state" session --pid $playerPid status --json
python -m arkrogue --state "$state" observe --pid $playerPid snapshot --json
~~~

- `start` 的 `accepted` 只是已受理。核对本局 `session` 和 `ready_for_control=true`、`first_frame_gate=ready`、`control_frame=0`、`paused=true`、`control_enabled=true`。后台 `serve` 的 `log` 字段指向常驻日志；其中的 `ready_for_control` 事件也应是同一 PID、本局 ID，且实测 `frame=0`。多读几次，放行前帧号不能动。
- 用同 PID 提交第二场，必须有新会话及新的首帧证据；`start --no-pause-on-start` 明确关闭本局拦截。在未开启控制的独立宿主请求首帧暂停应失败；不能把晚接入或进入过场的状态写成已接管。诊断权限另看 `diagnostics_enabled`，观察不需要开启控制。

~~~powershell
python -m arkrogue --state "$state" control --pid $playerPid state --json
python -m arkrogue --state "$state" control --pid $playerPid deploy $card $row $col right --while-paused --wait --json
python -m arkrogue --state "$state" control --pid $playerPid receipt $requestId --json
python -m arkrogue --state "$state" control --pid $playerPid step --to-frame 120 --json
python -m arkrogue --state "$state" control --pid $playerPid wait --until "enemy_spawn:$enemyId" --json
~~~

- 在合法地块部署一张付得起费用的牌。通过本局的 `request_id` 核对 `status`、`accepted_frame`、`consumed_frame`、`effect_frame` 和 `reason`，并看帧号、费用、落点和朝向。`--wait` 只等回执，不替你推进。暂停态部署只有实际生效且帧未推进才算通过；在另一局测普通排队，不能把 `accepted`、`queued` 或 `unknown` 认作生效。暂停态 `skill`、`withdraw` 要明确拒绝该方式，不偷跑到待处理队列。
- `step --to-frame` 先测向前、再测当前帧（已确认暂停后回 `already_at_frame`，不推进）和倒退（`past_frame` 拒绝）。提前结算或越过目标不算成功。在尚未出目标敌人的另一局验 `enemy_spawn:<id>`：先装断点，命令会尝试放行本控制暂停键，不要提前 `resume`。核对 `trigger_frame` 和 `paused_frame`；后者较晚则报告 `paused_after_spawn_frame`，不能称出生帧已暂停。旧的 `enemy:<id>` 只是轮询。`leak>=1`、`unit_dead:<UID>` 没有权威触发证据，当前应报 `event_evidence_unavailable`，不能把生命降低或单位消失变相用作这两个断点。

## 2. 观察与归因

另用一个未开启控制的测试宿主复查只读接口。预计波次和路线可先查 `catalog stage <关卡 ID> --full`，不能拿计划当作本局实际触发。

~~~powershell
python -m arkrogue --state "$state" observe --pid $playerPid units character --json
python -m arkrogue --state "$state" observe --pid $playerPid units enemy --json
python -m arkrogue --state "$state" observe --pid $playerPid unit character $unitUid --json
python -m arkrogue --state "$state" observe --pid $playerPid track character $unitUid --json
python -m arkrogue --state "$state" observe --pid $playerPid evidence character $unitUid --json
python -m arkrogue --state "$state" observe --pid $playerPid waves --json
python -m arkrogue --state "$state" observe --pid $playerPid events --after 0 --json
~~~

| 用例 | 期望读数 |
| --- | --- |
| 同一实例跨帧、同一帧跨页 | 检查 `session`、实例 UID、帧号；单位分页按 `next_offset`，增量事件按 `next_cursor`。不同帧的页不拼为一个快照；`gap` 或跟踪历史淘汰不解释成“没发生”。 |
| 满 SP、不可手动触发或已处于技能状态；敌方换阶段 | 技能充能、`can_manual_trigger`、`in_skill_state` 和 `effect_active` 分开；效果/目标/剩余时间或路线 ETA 无证据时为 `null`。观察到变化区间不等于拿到精确触发帧。 |
| 通过出口但不扣命、两只同帧到出口、机制离场 | `enemy_reached_exit` 只证明到达；`life_decreased` 是全局生命净变化；`unit_left_collection` 不等于死亡。 |
| 关键目标受击、盾吸收、同帧多来源、持续伤害致死 | `track` 与 `evidence` 可看有限的状态变化与覆盖；当前只有 HP 净变化线索，**不能证明谁打了谁、单次实际扣血或哪一击致死**。验证 `evidence_coverage` 中的 `settled_hits`、`death_causes`、`confirmed_leaks` 为 `false`；这是 P0 待补项，不把本行当作伤害归因已通过。 |

## 3. 普通会话中断后还能查什么

~~~powershell
python -m arkrogue --state "$state" session --pid $playerPid end --json
# 等本局结束；未写终止记录时 result 仍可能显示 not_finalized。
python -m arkrogue --state "$state" session result --attempt "$attemptId" --json
python -m arkrogue --state "$state" session --pid $playerPid quit --json
~~~

从 `session status` 的 `interactive_record.attempt_id` 记录本局 ID，重复三次：正常结算、执行有回执的动作后 `session end`、有回执落盘后仅中断测试用的独立 Player。结束或退出后可按尝试 ID 读 `records/interactive/<attempt_id>/` 的 `input.json` 和 `evidence.ndjson`，不依赖原版 `operation_record` 有内容。正常胜负只采信匹配本局的原版结果；中断恢复已经落盘的有效前缀，终止记录没落盘就标 `tail_missing`，不推断退出原因。

核对 `outcome`、`end_reason`、`last_receipt`、`gaps` 和原始记录。 `last_recorded_frame` 是有帧证据的最后记录，`last_complete_frame` 只来自已落盘的帧快照。 `first_observed_critical_event` 不等于本局第一次确认漏怪。当前没有权威的漏怪数、击杀数、总伤害和死亡归因，读取结果应保持 `null`，不是 0。

## 4. 无头候选与有头 1× 终验

先退出使用同一 state 的常驻 Player。按[作战轴指南](battle-axis.md)准备冻结输入和 `queue` 部署轴，不用 `paused_ui`。从 `native-manual` 起验；测 `native-auto` 时需要同版本原版代理校准，不能换执行器替代。以下是两种终验入口，任选其一；比较 1×、2× 时用同一条轴、同一输入。

~~~powershell
$executor = 'native-manual'
python -m arkrogue --state "$state" axis validate "$axis" --frozen "$frozen" --executor $executor --json
python -m arkrogue --state "$state" axis replay "$axis" --frozen "$frozen" --executor $executor --headless --speed 1 --json
# $candidate 是通过筛选的报告路径；必须来自同一 state。
python -m arkrogue --state "$state" axis replay "$axis" --frozen "$frozen" --executor $executor --confirm-of "$candidate" --json
# 或同一次调用先筛选、后自动另开有头 1× 终验。
python -m arkrogue --state "$state" axis replay "$axis" --frozen "$frozen" --executor $executor --headless --speed 2 --confirm --json
~~~

1. **无头 1× 先过。** 核对 `axis_execution` 的 `batch_mode=true`、`null_graphics=true`、`visible_window_last=false`、`display_verified=true` 和 `speed_verified=true`。逻辑帧从 0 起连续，`logic_frames` 与终局帧一致，无观测断档，动作消费帧和有效种子齐全；不能靠启动参数或隐藏窗口代替测量。原版逻辑获胜且证据齐才给 `candidate_pass`；单跑候选的专用退出码是 3，不代表严格验证失败，也不代表已经终验。
2. **2× 仍是实验档。** 对照同输入的 1×，核对终局帧、同帧顺序、`clock_trace` 及动作回执，并分别记录逻辑帧/秒和全程耗时。用同一合法轴请求 `--speed 4` 和 `--speed 8`，都应在启动前拒绝为 `uncalibrated_high_speed`；帮助里列出数值不代表可用。没有 Windows + Unity + 兼容材料的真实结果，不声称 1×/2× 已跑通或有确定加速收益。
3. **终验重新开一局。** 报告必须来自可见窗口且实测标准 1×，原版胜利与呈现完成，轴、冻结输入、准备输入、材料/构建身份、执行器、有效种子和动作证据匹配。只有 `qualification=verified_visible_1x` 且 `certificate` 引用原候选，才给本流程的有效结论；`visible_reference_pass` 是独立有头参考，`candidate_pass` 并非终验。另用改过一帧的轴或缺证报告尝试引用，应拒绝或无证书，不沿用旧结论。
