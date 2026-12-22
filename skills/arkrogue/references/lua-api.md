# Native Lua 5.4 沙箱与控轴 API 手册

## 1. 沙箱边界与确定性约束

- **可用标准库**：`base`（禁用 `dofile`、`loadfile`、`load`、`collectgarbage`、`rawequal`）、`math`、`string`、`table`、`coroutine`、`utf8`。
- **禁用库**：无 `io`、`os`、`package`、`debug`，无法读写文件系统或执行外部命令。
- **单帧指令限流**：默认每逻辑帧上限 `200,000` 条 Lua 指令（`--max-instructions` 可调），超限触发 `instruction_limit_exceeded` 并优雅结束本场返回 `EnvironmentReady`。
- **入口函数**：定义全局 `function main()` 作为主协程；每逻辑帧 `FixedUpdate` 之前驱动全部 `when` 触发器与协程。

## 2. 全局与实体只读查询（零 JSON 热路径）

### 全局态势
- `api.frame()`：当前逻辑帧（30 逻辑帧 = 1 秒）
- `api.time()`：当前战斗逻辑秒数
- `api.cost()` / `api.max_cost()` / `api.cost_rate()`：费用、上限与回费速率
- `api.life_point()` / `api.max_life_point()`：目标生命与上限
- `api.remaining_enemies()` / `api.remaining_deploy_limit()` / `api.wave()`

### 单位、手牌与装置
- `api.unit(uid_or_id)` / `api.units()`：查询存活我方单位（干员、召唤物、可控装置）
- `api.find_enemy(uid_or_id)` / `api.enemies()`：查询存活敌方单位
- `api.card(card_uid_or_id)` / `api.cards()`：查询手牌（含动态加入的召唤物手牌 `kind == "token"`）
- `api.device(uid_or_pos_or_id)` / `api.devices()`：查询场上装置（`pos` 为 `{ row = r, col = c }`）
- `api.in_attack_range(attacker_uid_or_table, target_uid_or_table)`：判断目标当前格是否位于攻击者实时展开的 `attack_range_tiles` 内

### 手牌字段

`api.card()` 返回单张手牌，`api.cards()` 返回的列表中每项都有相同字段。

| 字段 | 含义 |
| --- | --- |
| `card_uid` | 本场手牌编号，同名多张时用它指定手牌 |
| `id` | 干员或召唤物编号 |
| `kind` | 手牌类别 |
| `cost` | 当前部署费用 |
| `in_hand` | 是否在待部署区 |
| `ready_to_spawn` | 手牌是否就绪，目标格还需用 `api.can_deploy` 检查 |
| `respawn_remaining_seconds` | 剩余再部署秒数 |
| `remaining_count` | 剩余数量 |
| `occupies_deploy_limit` | 是否占用部署位 |

### 我方单位常用字段（`api.unit()`）
- 身份与位置：`uid` / `instance_uid`、`card_uid`、`owner_uid`、`id`、`kind`（`operator`/`token`/`trap`）、`row`、`col`、`world_x`、`world_y`、`direction`、`attack_range_tiles`
- 生存与属性：`hp`、`max_hp`、`shield`、`barrier`、`atk`、`def`、`magic_res`、`attack_speed`、`block_cnt`、`blocked_enemy_uids`、`is_invincible`、`abnormal_flags`（键集合表，如 `u.abnormal_flags.stunned`）
- 技能状态：
  - `skill_id`、`sp`、`max_sp`、`skill_state`（`charging`/`ready`/`active`/`lock`）
  - `skill_active`（原版 `isAffecting || isInSkillState`，持续技能与起手动画期间均为 `true`）
  - `skill_ready` / `can_trigger_skill`、`can_retrigger_skill`、`can_manual_stop`（原版 `IsSuspendable()`）
  - `skill_remaining_seconds`、`skill_remaining_progress`、`skill_charges`、`skill_trigger_count`、`skill_is_used_up`
  - **弹药制**：`skill_is_ammo`、`skill_ammo`、`skill_max_ammo`
  - **过载**：`skill_is_overload`、`skill_is_overloaded`、`skill_overload_ratio`、`skill_overload_remaining_progress`
  - **蓄力与切换**：`skill_has_chant`、`skill_in_chant`、`skill_chant_progress`、`skill_toggled`（切换型技能如山 2 技能的激活态）

### 敌方单位常用字段（`api.find_enemy()`）
- `uid`、`id`、`is_boss`、`hp`、`max_hp`、`row`、`col`、`world_x`、`world_y`、`atk`、`def`、`magic_res`、`move_speed`、`weight`、`mode_index`、`is_invincible`、`is_transitioning`、`is_blocking`、`blocked_by_uid`、`distance_to_exit`、`abnormal_flags`

## 3. 合法原版操作 API

所有操作走原版玩家合法路径（校验费用/CD/部署位/地块），默认走 `paused_ui` 立即生效路径（也可传 `phase = "queue"`）：

- `local uid, err_code, err_msg = api.deploy(card_uid_or_id, row, col, dir, { reason = "...", phase = "paused_ui" })`
  - `dir` 为 `"up" | "right" | "down" | "left"`；生成独立单位时返回该单位的 `instance_uid`。
- `api.skill(uid_or_id, { extra = "", reason = "...", phase = "paused_ui" })`
  - 支持开启技能，也支持在 `can_manual_stop` / `can_retrigger_skill` 为真时手动提前关闭或二段触发。
- `api.withdraw(uid_or_id, { reason = "...", phase = "paused_ui" })`
- `api.interact_device(uid_or_pos_table, { extra = "", reason = "...", phase = "paused_ui" })`
- `api.paused_batch(function() ... end)`：在单次原版 `UI_CONTROLLER` 暂停内原子执行多个同帧操作并自动恢复。

### 同帧刷新与返回值

开启技能后，`attack_range_tiles` 可能仍是开技前的范围。部署召唤物后，`skill_ammo` 和 `remaining_count` 也可能延迟刷新。在协程中用 `api.wait_frames(1)` 等到下一逻辑帧，再重新查询。不要在暂停批次中等待。

风雪之眼等附着或瞬发部署如果没有独立实例，成功时返回 `true`。只有数字返回值可以用作实例编号。失败返回 `nil`、错误码和说明。

## 4. 协程等待、并行触发器与可解释性 API

- `api.wait_frames(n, { label = "..." })` / `api.wait_frame(target_frame, { label = "..." })`
- `api.wait_seconds(sec, { label = "..." })`
- `api.wait_cost(needed, { label = "...", timeout_seconds = 60 })`
- `api.wait_until(label, pred_fn, { label = "...", timeout_seconds = 90, poll_interval = 1 })`
- `spawn(fn, { name = "..." })`：派生并行子协程
- `when(name, pred_fn, action_fn, { once = false, cooldown_frames = 30, poll_interval = 5, min_frame = 30, max_frame = 900 })`：注册并行触发器
- `api.log(msg)` / `api.snapshot(tag)` / `api.assert(cond, msg)`

`poll_interval` 表示两次检查至少间隔多少逻辑帧，默认 1 帧。`wait_until` 会立即检查一次，超时仍按游戏时间判断。`when` 的 `min_frame` 和 `max_frame` 指定检查范围，包含两端，省略时不限制。短暂的条件建议保持每帧检查。

单位表的字段按需读取，`pairs(unit)` 可遍历全部字段。跨帧或执行动作后需要最新值时，请用实例编号重新查询，已读取的字段会保留在原表中。

## 5. 常用实战模式片段

### 持续回费先锋安全撤退（绝不打断正在回费的技能）
```lua
local keep_dp = true
when("dp_auto", function()
    local u = api.unit("char_151_myrtle")
    return keep_dp and u ~= nil and u.skill_ready
end, function()
    api.skill("char_151_myrtle", { reason = "桃金娘持续回费" })
end, { cooldown_frames = 30 })

-- 准备撤退时：先停自动开技能，等本轮 skill_active 结束后再撤
keep_dp = false
api.wait_until("dp_finish", function()
    local u = api.unit("char_151_myrtle")
    return not u or not u.skill_active
end, { timeout_seconds = 20 })
if api.unit("char_151_myrtle") then
    api.withdraw("char_151_myrtle", { reason = "回费完整结束，撤退腾位" })
end
```

### 持续掉血时见红撤退

在部署成功后注册，传入本次部署的单位编号和血量比例阈值，例如 0.3 表示剩余生命不超过三成。先确认有人接替阻挡，按实测伤害留出反应时间。技能期间不撤，避免打断回费或关键输出。若下一击会直接击倒干员，改用下一个模板。

~~~lua
local function guard_low_hp(uid, threshold)
    when("low_hp_" .. uid, function()
        local u = api.unit(uid)
        return u and u.max_hp > 0 and u.hp > 0
            and u.hp / u.max_hp <= threshold and not u.skill_active
    end, function()
        api.withdraw(uid, { reason = "血条见红且技能已结束，撤退回费腾位" })
    end, { once = true, poll_interval = 1 })
end
~~~

### 一轮爆发结束或致死攻击前撤退

在开技前注册。先观察到技能生效，再以技能结束为撤退信号，避免把尚未开技当成任务完成。若敌人能一击致死，可传入根据实测起手动作和命中帧预留反应时间后的最晚撤退帧。只在允许提前中断技能时设置这个期限，否则传 `nil`。

~~~lua
local function withdraw_after_burst(uid, deadline)
    local started = false
    when("burst_exit_" .. uid, function()
        local u = api.unit(uid)
        if not u or u.hp <= 0 then return false end
        if u.skill_active then started = true end
        return (started and not u.skill_active)
            or (deadline ~= nil and api.frame() >= deadline)
    end, function()
        local urgent = deadline ~= nil and api.frame() >= deadline
        api.withdraw(uid, { reason = urgent and "敌人已起手，命中前撤退"
            or "爆发结束，撤退准备下一次部署" })
    end, { once = true, poll_interval = 1 })
end
~~~

两段模板分别使用，传入 `api.deploy` 返回的实例编号或 `api.unit` 返回的 `u.uid`，避免误撤再次部署的干员。用战报核对撤退是否成功、实际返还费用和下一次可部署时间。敌人接敌时间改变后需重测期限。

### 撤退过期召唤物为下一次部署腾格

记录自己部署的实例编号和计划结束帧。只在召唤物已完成任务、允许撤退且仍占用目标格时执行。

```lua
local function free_tile(uid, row, col, end_frame)
    if type(uid) ~= "number" or api.frame() < end_frame then return end
    local u = api.unit(uid)
    if u and u.kind == "token" and u.row == row and u.col == col then
        api.withdraw(uid, { reason = "阻挡任务结束，为下一次部署腾格" })
    end
end
```

### 按战况提前关闭弹药或存子技能

以望的三技能为例，先看范围内还有没有值得消耗弹药的目标，再比较剩余弹药和可接收返还的棋子数量。下例由策略根据存量上限计算空位，根据下一波到达时间和回转时间计算最晚关技帧。有目标时继续输出。没有目标时，若返还会溢出且时间充足，可以先落子。

```lua
local function stop_if_idle(uid, free_slots, latest_stop)
    local u = api.unit(uid)
    if not u or not u.skill_active or not u.can_manual_stop then return end
    for _, enemy in ipairs(api.enemies()) do
        if not enemy.is_invincible and api.in_attack_range(u, enemy) then return end
    end
    if u.skill_ammo and (u.skill_ammo <= free_slots or api.frame() >= latest_stop)
        and api.can_skill(uid).ok then
        api.skill(uid, { reason = "当前无目标，提前回转以赶上下一波" })
    end
end
```

### 过载监测（并行协程）
```lua
spawn(function()
    api.wait_until("horn_ov", function()
        local u = api.unit(horn)
        return u ~= nil and u.skill_is_overloaded
    end, { timeout_seconds = 30 })
    api.snapshot("horn_overloaded")
end, { name = "overload_watch" })
```

### 手牌召唤物多实例句柄管理
```lua
local function find_token_card()
    for _, c in ipairs(api.cards()) do
        if c.kind == "token" and c.in_hand and c.ready_to_spawn then
            return c
        end
    end
end
local card = find_token_card()
local tok_uid = api.deploy(card.card_uid, 3, 4, "right", { reason = "部署召唤物" })
```


## 参数、地块与提前结束

`lua run --params .local/params.json --param column=3` 在加载脚本前设置全局表 `PARAMS`，后传的同名参数覆盖文件值。未传时为空表。对象上限为 32 KiB，数组从 1 开始，空值映射为 nil。

~~~lua
function main()
    local tile = api.tile(4, PARAMS.column or 3)
    if not tile or not tile.deployable_now then
        api.abort("预定高台不可用")
    end
end
~~~

在逻辑帧内调用 `api.tile(row,col)`。越界返回空值。结果包含坐标、`tile_key`、`buildable_type`、`occupant_uid`、`deployable_now` 和 `effects`。效果列表标出隐藏、手动禁放或存在效果容器。可部署判断只检查地块类型、隐藏、禁放与占位，仍需核对干员类型、费用和部署位。

`api.abort(reason)` 记录现场并结束本场，战报结果为 `aborted`。`api.unit_stats(uid_or_id)` 返回累计输出、承伤、治疗、受治疗和击杀数，尚无统计时为空。同名单位优先传实例编号。战报 `combat_stats` 按实际生命变化统计，护盾吸收、元素积累及绕过结算入口的直接改血不计。最近八次受击保存在 `recent_hits`，来源未知时使用 `environment_or_unknown`。

### 操作预检

~~~lua
local check = api.can_deploy(id, row, col)
if check.ok then
    local uid, reason = api.deploy(id, row, col, "right")
    if not uid then api.abort(reason) end
    api.wait_frames(1)
    if api.can_skill(uid).ok then api.skill(uid) end
end
~~~

两个接口只读，返回 `ok` 与 `reason`。部署预检提供当前费用、所需费用、剩余部署位、地块占用者、可部署状态、手牌状态与再部署时间。技能预检提供技能状态、技力上限、当前技力、首次触发与再次触发条件。未能解析对象时部分字段不可用。正式操作会重新校验，仍须检查返回值。
