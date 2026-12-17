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
  - `dir` 为 `"up" | "right" | "down" | "left"`；成功返回新生成单位的 `instance_uid`（天然区分同名多实例召唤物）。
- `api.skill(uid_or_id, { extra = "", reason = "...", phase = "paused_ui" })`
  - 支持开启技能，也支持在 `can_manual_stop` / `can_retrigger_skill` 为真时手动提前关闭或二段触发。
- `api.withdraw(uid_or_id, { reason = "...", phase = "paused_ui" })`
- `api.interact_device(uid_or_pos_table, { extra = "", reason = "...", phase = "paused_ui" })`
- `api.paused_batch(function() ... end)`：在单次原版 `UI_CONTROLLER` 暂停内原子执行多个同帧操作并自动恢复。

## 4. 协程等待、并行触发器与可解释性 API

- `api.wait_frames(n, { label = "..." })` / `api.wait_frame(target_frame, { label = "..." })`
- `api.wait_seconds(sec, { label = "..." })`
- `api.wait_cost(needed, { label = "...", timeout_seconds = 60 })`
- `api.wait_until(label, pred_fn, { label = "...", timeout_seconds = 90 })`
- `spawn(fn, { name = "..." })`：派生并行子协程
- `when(name, pred_fn, action_fn, { once = false, cooldown_frames = 30 })`：注册并行触发器
- `api.log(msg)` / `api.snapshot(tag)` / `api.assert(cond, msg)`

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

### 弹药制技能手动提前关闭
```lua
api.skill(wisdel, { reason = "开启爆裂黎明" })
api.wait_until("wisdel_early_stop", function()
    local u = api.unit(wisdel)
    return u and u.skill_is_ammo and u.skill_max_ammo and u.skill_max_ammo > 0
        and u.skill_ammo <= 2 and u.can_manual_stop
end, { timeout_seconds = 30 })
if api.unit(wisdel) and api.unit(wisdel).can_manual_stop then
    api.skill(wisdel, { reason = "保留最后 2 发提前关技能回转" })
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
