#include "battle_lua_runtime.h"
#include "battle_lua_values.h"
#include "battle_action_executor.h"
#include "battle_state_view.h"
#include "configuration.h"

extern "C" {
#include "lauxlib.h"
#include "lua.h"
#include "lualib.h"
}

#include <algorithm>
#include <charconv>
#include <cmath>
#include <fstream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace ark {
namespace {

constexpr const char* kSchedulerBootstrap = R"LUA(
local _tasks = {}
local _triggers = {}
local _next_task_id = 0
local _current_task = nil

local function _set_wait(kind, label)
    if _current_task then
        local src, line = _native.caller_location(3)
        _current_task.wait_kind = kind
        _current_task.wait_label = label or kind
        _current_task.wait_source = src
        _current_task.wait_line = line
    end
end

local function _clear_wait()
    if _current_task then
        _current_task.wait_kind = nil
        _current_task.wait_label = nil
    end
end

api = {}

function api.frame() return _native.frame() end
function api.time() return _native.time() end
function api.cost() return _native.cost() end
function api.max_cost() return _native.max_cost() end
function api.cost_rate() return _native.cost_rate() end
function api.life_point() return _native.life_point() end
function api.max_life_point() return _native.max_life_point() end
function api.remaining_enemies() return _native.remaining_enemies() end
function api.remaining_deploy_limit() return _native.remaining_deploy_limit() end
function api.wave() return _native.wave() end

function api.abort(reason) _native.abort(tostring(reason or "")) end
function api.tile(row, col) return _native.tile(row, col) end
function api.unit_stats(ref) return _native.unit_stats(ref) end
function api.unit(ref) return _native.unit(ref) end
function api.units() return _native.units() end
function api.find_enemy(ref) return _native.find_enemy(ref) end
function api.enemies() return _native.enemies() end
function api.card(ref) return _native.card(ref) end
function api.cards() return _native.cards() end
function api.device(ref) return _native.device(ref) end
function api.devices() return _native.devices() end

function api.in_attack_range(attacker, target)
    local a = type(attacker) == "table" and attacker or _native.unit(attacker)
    if not a or not a.attack_range_tiles then return false end
    local row, col
    if type(target) == "table" then
        row, col = target.row, target.col
    else
        local e = _native.find_enemy(target)
        if not e then return false end
        row, col = e.row, e.col
    end
    if row == nil or col == nil then return false end
    for i = 1, #a.attack_range_tiles do
        local tile = a.attack_range_tiles[i]
        if tile.row == row and tile.col == col then return true end
    end
    return false
end

function api.can_deploy(ref, row, col) return _native.can_deploy(ref, row, col) end
function api.can_skill(ref) return _native.can_skill(ref) end

function api.deploy(ref, row, col, dir, opts)
    opts = opts or {}
    return _native.deploy(ref, row, col, dir, opts.reason or "", opts.phase or "paused_ui")
end

function api.skill(ref, opts)
    opts = opts or {}
    return _native.skill(ref, opts.extra or "", opts.reason or "", opts.phase or "paused_ui")
end

function api.withdraw(ref, opts)
    opts = opts or {}
    return _native.withdraw(ref, opts.reason or "", opts.phase or "paused_ui")
end

function api.interact_device(ref, opts)
    opts = opts or {}
    return _native.interact_device(ref, opts.extra or "", opts.reason or "", opts.phase or "paused_ui")
end

function api.paused_batch(fn)
    _native.begin_batch()
    local ok, err = pcall(fn)
    _native.end_batch()
    if not ok then error(err, 0) end
end

function api.log(msg) _native.log(tostring(msg)) end
function api.snapshot(tag) _native.snapshot(tostring(tag or "script")) end
function api.assert(cond, msg)
    if cond then return true end
    local src, line = _native.caller_location(2)
    _native.assert_failed(tostring(msg or "assertion_failed"), src, line)
    return false
end

function api.wait_frames(n, opts)
    opts = opts or {}
    local target = _native.frame() + (tonumber(n) or 0)
    _set_wait("wait_frames", opts.label or ("wait_frames:" .. tostring(n)))
    while _native.frame() < target do
        coroutine.yield()
    end
    _clear_wait()
end

function api.wait_frame(target_frame, opts)
    opts = opts or {}
    local target = tonumber(target_frame) or 0
    _set_wait("wait_frame", opts.label or ("wait_frame:" .. tostring(target)))
    while _native.frame() < target do
        coroutine.yield()
    end
    _clear_wait()
end

function api.wait_seconds(sec, opts)
    opts = opts or {}
    local target = _native.time() + (tonumber(sec) or 0)
    _set_wait("wait_seconds", opts.label or ("wait_seconds:" .. tostring(sec)))
    while _native.time() < target do
        coroutine.yield()
    end
    _clear_wait()
end

function api.wait_cost(needed, opts)
    opts = opts or {}
    local target = tonumber(needed) or 0
    local deadline = opts.timeout_seconds and (_native.time() + opts.timeout_seconds) or nil
    _set_wait("wait_cost", opts.label or ("wait_cost:" .. tostring(target)))
    while _native.cost() < target do
        if deadline and _native.time() >= deadline then
            _clear_wait()
            return false
        end
        coroutine.yield()
    end
    _clear_wait()
    return true
end

function api.wait_until(label, pred, opts)
    opts = opts or {}
    local deadline = opts.timeout_seconds and (_native.time() + opts.timeout_seconds) or nil
    _set_wait("wait_until", opts.label or tostring(label or "wait_until"))
    while not pred() do
        if deadline and _native.time() >= deadline then
            _clear_wait()
            return false
        end
        coroutine.yield()
    end
    _clear_wait()
    return true
end

function spawn(fn, opts)
    opts = opts or {}
    _next_task_id = _next_task_id + 1
    local task = {
        id = _next_task_id,
        name = opts.name or ("task_" .. tostring(_next_task_id)),
        co = coroutine.create(fn),
        wait_kind = nil,
        wait_label = nil,
        wait_source = nil,
        wait_line = 0,
        done = false,
    }
    _tasks[#_tasks + 1] = task
    return task.id
end

function when(name, pred, action, opts)
    opts = opts or {}
    local trig = {
        name = tostring(name or ("when_" .. tostring(#_triggers + 1))),
        pred = pred,
        action = action,
        once = opts.once == true,
        cooldown_frames = tonumber(opts.cooldown_frames) or 0,
        last_fired = -1000000,
        active = true,
    }
    _triggers[#_triggers + 1] = trig
    return trig
end

function __ark_init()
    if type(main) == "function" then
        spawn(main, { name = "main" })
    end
end

function __ark_tick()
    local frame = _native.frame()
    for i = 1, #_triggers do
        local trig = _triggers[i]
        if trig.active and (frame - trig.last_fired >= trig.cooldown_frames) then
            if trig.pred() then
                trig.last_fired = frame
                trig.action()
                if trig.once then trig.active = false end
            end
        end
    end
    local i = 1
    while i <= #_tasks do
        local task = _tasks[i]
        if not task.done and coroutine.status(task.co) ~= "dead" then
            _current_task = task
            local ok, err = coroutine.resume(task.co)
            _current_task = nil
            if not ok then
                task.done = true
                error("coroutine '" .. task.name .. "' failed: " .. tostring(err), 0)
            end
            if coroutine.status(task.co) == "dead" then
                task.done = true
            end
        else
            task.done = true
        end
        i = i + 1
    end
end

function __ark_pending()
    local out = {}
    for i = 1, #_tasks do
        local task = _tasks[i]
        if not task.done and coroutine.status(task.co) ~= "dead" then
            out[#out + 1] = {
                name = task.name,
                label = task.wait_label or "",
                wait_kind = task.wait_kind or "running",
                line = task.wait_line or 0,
            }
        end
    end
    return out
end
)LUA";

std::string EncodeFloat(float value) {
    if (!std::isfinite(value)) return "null";
    char buffer[32];
    const auto result = std::to_chars(buffer, buffer + sizeof(buffer), value);
    if (result.ec != std::errc{}) return "null";
    return {buffer, result.ptr};
}

void AppendJson(std::string& rows, const std::string& item) {
    if (!rows.empty()) rows += ',';
    rows += item;
}

void PushUnitTable(lua_State* L, const BattleStateView::UnitDetail& u) {
    lua_newtable(L);
    lua_pushinteger(L, static_cast<lua_Integer>(u.base.uid));
    lua_setfield(L, -2, "instance_uid");
    lua_pushinteger(L, static_cast<lua_Integer>(u.base.uid));
    lua_setfield(L, -2, "uid");
    lua_pushlstring(L, u.base.id.data(), u.base.id.size());
    lua_setfield(L, -2, "id");
    lua_pushlstring(L, u.base.kind.data(), u.base.kind.size());
    lua_setfield(L, -2, "kind");
    lua_pushnumber(L, u.base.hp);
    lua_setfield(L, -2, "hp");
    lua_pushnumber(L, u.base.max_hp);
    lua_setfield(L, -2, "max_hp");
    lua_pushinteger(L, u.base.row);
    lua_setfield(L, -2, "row");
    lua_pushinteger(L, u.base.col);
    lua_setfield(L, -2, "col");
    lua_pushnumber(L, u.base.world_x);
    lua_setfield(L, -2, "world_x");
    lua_pushnumber(L, u.base.world_y);
    lua_setfield(L, -2, "world_y");
    lua_pushlstring(L, u.direction.data(), u.direction.size());
    lua_setfield(L, -2, "direction");
    lua_pushnumber(L, u.shield);
    lua_setfield(L, -2, "shield");
    lua_pushnumber(L, u.barrier);
    lua_setfield(L, -2, "barrier");
    lua_pushnumber(L, u.atk);
    lua_setfield(L, -2, "atk");
    lua_pushnumber(L, u.def);
    lua_setfield(L, -2, "def");
    lua_pushnumber(L, u.magic_res);
    lua_setfield(L, -2, "magic_res");
    lua_pushnumber(L, u.attack_speed);
    lua_setfield(L, -2, "attack_speed");
    lua_pushnumber(L, u.move_speed);
    lua_setfield(L, -2, "move_speed");
    lua_pushinteger(L, u.block_cnt);
    lua_setfield(L, -2, "block_cnt");
    lua_pushboolean(L, u.is_invincible ? 1 : 0);
    lua_setfield(L, -2, "is_invincible");

    lua_newtable(L);
    for (const auto& flag : u.base.abnormal_flags) {
        lua_pushboolean(L, 1);
        lua_setfield(L, -2, flag.c_str());
    }
    lua_setfield(L, -2, "abnormal_flags");

    lua_newtable(L);
    for (std::size_t i = 0; i < u.attack_range_tiles.size(); ++i) {
        lua_newtable(L);
        lua_pushinteger(L, u.attack_range_tiles[i].first);
        lua_setfield(L, -2, "row");
        lua_pushinteger(L, u.attack_range_tiles[i].second);
        lua_setfield(L, -2, "col");
        lua_rawseti(L, -2, static_cast<lua_Integer>(i + 1));
    }
    lua_setfield(L, -2, "attack_range_tiles");

    if (u.base.friendly) {
        lua_pushinteger(L, static_cast<lua_Integer>(u.card_uid));
        lua_setfield(L, -2, "card_uid");
        if (u.owner_uid) {
            lua_pushinteger(L, static_cast<lua_Integer>(*u.owner_uid));
            lua_setfield(L, -2, "owner_uid");
        }
        lua_pushlstring(L, u.skill_id.data(), u.skill_id.size());
        lua_setfield(L, -2, "skill_id");
        if (u.sp) {
            lua_pushnumber(L, *u.sp);
            lua_setfield(L, -2, "sp");
        }
        if (u.max_sp) {
            lua_pushinteger(L, *u.max_sp);
            lua_setfield(L, -2, "max_sp");
        }
        lua_pushlstring(L, u.skill_state.data(), u.skill_state.size());
        lua_setfield(L, -2, "skill_state");
        if (u.skill_remaining_seconds) {
            lua_pushnumber(L, *u.skill_remaining_seconds);
            lua_setfield(L, -2, "skill_remaining_seconds");
        }
        if (u.skill_remaining_progress) {
            lua_pushnumber(L, *u.skill_remaining_progress);
            lua_setfield(L, -2, "skill_remaining_progress");
        }
        if (u.skill_charges) {
            lua_pushinteger(L, *u.skill_charges);
            lua_setfield(L, -2, "skill_charges");
        }
        if (u.skill_trigger_count) {
            lua_pushinteger(L, *u.skill_trigger_count);
            lua_setfield(L, -2, "skill_trigger_count");
        }
        lua_pushboolean(L, u.skill_is_used_up ? 1 : 0);
        lua_setfield(L, -2, "skill_is_used_up");
        lua_pushboolean(L, u.base.skill_active.value_or(false) ? 1 : 0);
        lua_setfield(L, -2, "skill_active");
        lua_pushboolean(L, u.can_trigger_skill ? 1 : 0);
        lua_setfield(L, -2, "skill_ready");
        lua_pushboolean(L, u.can_trigger_skill ? 1 : 0);
        lua_setfield(L, -2, "can_trigger_skill");
        lua_pushboolean(L, u.can_retrigger_skill ? 1 : 0);
        lua_setfield(L, -2, "can_retrigger_skill");
        lua_pushboolean(L, u.can_manual_stop ? 1 : 0);
        lua_setfield(L, -2, "can_manual_stop");
        lua_pushboolean(L, u.skill_is_ammo ? 1 : 0);
        lua_setfield(L, -2, "skill_is_ammo");
        if (u.skill_ammo) {
            lua_pushinteger(L, *u.skill_ammo);
            lua_setfield(L, -2, "skill_ammo");
        }
        if (u.skill_max_ammo) {
            lua_pushinteger(L, *u.skill_max_ammo);
            lua_setfield(L, -2, "skill_max_ammo");
        }
        lua_pushboolean(L, u.skill_is_overload ? 1 : 0);
        lua_setfield(L, -2, "skill_is_overload");
        lua_pushboolean(L, u.skill_is_overloaded ? 1 : 0);
        lua_setfield(L, -2, "skill_is_overloaded");
        if (u.skill_overload_ratio) {
            lua_pushnumber(L, *u.skill_overload_ratio);
            lua_setfield(L, -2, "skill_overload_ratio");
        }
        if (u.skill_overload_remaining_progress) {
            lua_pushnumber(L, *u.skill_overload_remaining_progress);
            lua_setfield(L, -2, "skill_overload_remaining_progress");
        }
        lua_pushboolean(L, u.skill_has_chant ? 1 : 0);
        lua_setfield(L, -2, "skill_has_chant");
        lua_pushboolean(L, u.skill_in_chant ? 1 : 0);
        lua_setfield(L, -2, "skill_in_chant");
        if (u.skill_chant_progress) {
            lua_pushnumber(L, *u.skill_chant_progress);
            lua_setfield(L, -2, "skill_chant_progress");
        }
        if (u.skill_toggled) {
            lua_pushboolean(L, *u.skill_toggled ? 1 : 0);
            lua_setfield(L, -2, "skill_toggled");
        }
        lua_newtable(L);
        for (std::size_t i = 0; i < u.blocked_enemy_uids.size(); ++i) {
            lua_pushinteger(L, static_cast<lua_Integer>(u.blocked_enemy_uids[i]));
            lua_rawseti(L, -2, static_cast<lua_Integer>(i + 1));
        }
        lua_setfield(L, -2, "blocked_enemy_uids");
    } else {
        lua_pushboolean(L, u.is_boss ? 1 : 0);
        lua_setfield(L, -2, "is_boss");
        lua_pushinteger(L, u.weight);
        lua_setfield(L, -2, "weight");
        lua_pushinteger(L, u.base.mode_index.value_or(0));
        lua_setfield(L, -2, "mode_index");
        lua_pushboolean(L, u.is_transitioning ? 1 : 0);
        lua_setfield(L, -2, "is_transitioning");
        lua_pushboolean(L, u.is_blocking ? 1 : 0);
        lua_setfield(L, -2, "is_blocking");
        if (u.blocked_by_uid) {
            lua_pushinteger(L, static_cast<lua_Integer>(*u.blocked_by_uid));
            lua_setfield(L, -2, "blocked_by_uid");
        }
        if (u.distance_to_exit) {
            lua_pushnumber(L, *u.distance_to_exit);
            lua_setfield(L, -2, "distance_to_exit");
        }
    }
}

void PushCardTable(lua_State* L, const BattleStateView::CardState& c) {
    lua_newtable(L);
    lua_pushinteger(L, static_cast<lua_Integer>(c.card_uid));
    lua_setfield(L, -2, "card_uid");
    lua_pushlstring(L, c.id.data(), c.id.size());
    lua_setfield(L, -2, "id");
    lua_pushlstring(L, c.kind.data(), c.kind.size());
    lua_setfield(L, -2, "kind");
    lua_pushinteger(L, c.cost);
    lua_setfield(L, -2, "cost");
    lua_pushboolean(L, c.in_hand ? 1 : 0);
    lua_setfield(L, -2, "in_hand");
    lua_pushboolean(L, c.ready_to_spawn ? 1 : 0);
    lua_setfield(L, -2, "ready_to_spawn");
    lua_pushnumber(L, c.respawn_remaining_seconds);
    lua_setfield(L, -2, "respawn_remaining_seconds");
    lua_pushinteger(L, c.remaining_count);
    lua_setfield(L, -2, "remaining_count");
    lua_pushboolean(L, c.occupies_deploy_limit ? 1 : 0);
    lua_setfield(L, -2, "occupies_deploy_limit");
}

void PushDeviceTable(lua_State* L, const BattleStateView::DeviceState& d) {
    lua_newtable(L);
    lua_pushinteger(L, static_cast<lua_Integer>(d.instance_uid));
    lua_setfield(L, -2, "instance_uid");
    lua_pushinteger(L, static_cast<lua_Integer>(d.instance_uid));
    lua_setfield(L, -2, "uid");
    lua_pushlstring(L, d.id.data(), d.id.size());
    lua_setfield(L, -2, "id");
    lua_pushlstring(L, d.kind.data(), d.kind.size());
    lua_setfield(L, -2, "kind");
    lua_pushlstring(L, d.collection.data(), d.collection.size());
    lua_setfield(L, -2, "collection");
    lua_pushinteger(L, d.row);
    lua_setfield(L, -2, "row");
    lua_pushinteger(L, d.col);
    lua_setfield(L, -2, "col");
    lua_pushboolean(L, d.predefined ? 1 : 0);
    lua_setfield(L, -2, "predefined");
    lua_pushboolean(L, d.interactable ? 1 : 0);
    lua_setfield(L, -2, "interactable");
    lua_pushboolean(L, d.active ? 1 : 0);
    lua_setfield(L, -2, "active");
    if (d.sp) {
        lua_pushnumber(L, *d.sp);
        lua_setfield(L, -2, "sp");
    }
    if (d.charge) {
        lua_pushinteger(L, *d.charge);
        lua_setfield(L, -2, "charge");
    }
}

void InstructionLimitHook(lua_State* L, lua_Debug*) {
    luaL_error(L, "instruction_limit_exceeded");
}

}  // namespace

struct BattleLuaRuntime::Impl {
    lua_State* L = nullptr;
    bool active = false;
    bool initialized = false;
    std::string script_path;
    std::string script_sha256;
    std::string experiment_id;
    std::string params_sha256;
    std::uint32_t max_instructions = 200000;
    std::optional<std::string> abort_reason;
    std::optional<std::string> error_message;
    std::uint32_t error_frame = 0;

    // 仅在单次 BeforeTick 回调内有效的栈对象指针
    il2cpp::Runtime* runtime = nullptr;
    il2cpp::Object* controller = nullptr;
    const BattleInspection* inspection = nullptr;
    BattleEventRecorder* recorder = nullptr;
    std::unique_ptr<BattleActionExecutor::ScopedPause> batch_pause;

    std::uint32_t current_frame = 0;
    float current_time = 0.0f;
    std::uint32_t last_action_frame = 0;
    std::uint32_t frame_seq = 0;
    std::uint32_t total_actions = 0;

    std::string executed_axis_;
    std::string human_steps_;
    std::string action_errors_;

    ~Impl() { Close(); }

    void Close() {
        batch_pause.reset();
        if (L) {
            lua_close(L);
            L = nullptr;
        }
        active = false;
        initialized = false;
    }

    static Impl* Self(lua_State* state) {
        return static_cast<Impl*>(lua_touserdata(state, lua_upvalueindex(1)));
    }

    BattleStateView View() const {
        return BattleStateView(*runtime, controller, *inspection);
    }

    std::uint32_t NextSeq() {
        if (total_actions == 0 || current_frame != last_action_frame) {
            last_action_frame = current_frame;
            frame_seq = 0;
        } else {
            ++frame_seq;
        }
        return frame_seq;
    }

    void RecordAction(std::string_view kind, const ActionOutcome& out,
                      std::optional<int> row, std::optional<int> col,
                      std::string_view direction, std::string_view extra,
                      std::string_view reason) {
        const auto seq = NextSeq();
        ++total_actions;
        const std::string action_id = "lua_" + std::to_string(total_actions);
        std::string item = "{\"action_id\":" + QuoteJson(action_id) +
            ",\"frame\":" + std::to_string(current_frame) +
            ",\"seq\":" + std::to_string(seq) +
            ",\"phase\":" + QuoteJson(out.phase.empty() ? "paused_ui" : out.phase) +
            ",\"kind\":" + QuoteJson(kind) +
            ",\"target_id\":" + QuoteJson(out.target_id) +
            ",\"instance_uid\":" + std::to_string(out.instance_uid) +
            ",\"card_uid\":" + std::to_string(out.card_uid) +
            ",\"row\":" + (row ? std::to_string(*row) : "null") +
            ",\"col\":" + (col ? std::to_string(*col) : "null") +
            ",\"direction\":" + (direction.empty() ? "null" : QuoteJson(direction)) +
            ",\"extra\":" + (extra.empty() ? "null" : QuoteJson(extra)) +
            ",\"reason\":" + QuoteJson(reason) + "}";
        AppendJson(executed_axis_, item);

        std::string step = "{\"frame\":" + std::to_string(current_frame) +
            ",\"time_seconds\":" + EncodeFloat(current_time) +
            ",\"action\":" + QuoteJson(kind) +
            ",\"target_id\":" + QuoteJson(out.target_id) +
            ",\"row\":" + (row ? std::to_string(*row) : "null") +
            ",\"col\":" + (col ? std::to_string(*col) : "null") +
            ",\"direction\":" + (direction.empty() ? "null" : QuoteJson(direction)) +
            ",\"reason\":" + QuoteJson(reason) + "}";
        AppendJson(human_steps_, step);

        if (recorder) {
            std::string msg = std::string(kind) + ":" + out.target_id;
            if (!reason.empty()) msg += " (" + std::string(reason) + ")";
            recorder->Event(current_frame, "script_action", ",\"message\":" + QuoteJson(msg));
        }
    }

    void RecordActionError(std::string_view kind, std::string_view code, std::string_view message) {
        AppendJson(action_errors_, "{\"frame\":" + std::to_string(current_frame) +
            ",\"kind\":" + QuoteJson(kind) +
            ",\"code\":" + QuoteJson(code) +
            ",\"message\":" + QuoteJson(message) + "}");
    }

    // ---- Lua C 绑定 ----
    static int LuaFrame(lua_State* L) {
        lua_pushinteger(L, Self(L)->View().ReadGlobal().frame);
        return 1;
    }
    static int LuaTime(lua_State* L) {
        lua_pushnumber(L, Self(L)->View().ReadGlobal().elapsed_seconds);
        return 1;
    }
    static int LuaCost(lua_State* L) {
        lua_pushinteger(L, Self(L)->View().ReadGlobal().cost);
        return 1;
    }
    static int LuaMaxCost(lua_State* L) {
        lua_pushinteger(L, Self(L)->View().ReadGlobal().max_cost);
        return 1;
    }
    static int LuaCostRate(lua_State* L) {
        const auto rate = Self(L)->View().ReadGlobal().cost_rate;
        if (rate) lua_pushnumber(L, *rate);
        else lua_pushnil(L);
        return 1;
    }
    static int LuaLifePoint(lua_State* L) {
        lua_pushinteger(L, Self(L)->View().ReadGlobal().life_point);
        return 1;
    }
    static int LuaMaxLifePoint(lua_State* L) {
        lua_pushinteger(L, Self(L)->View().ReadGlobal().max_life_point);
        return 1;
    }
    static int LuaRemainingEnemies(lua_State* L) {
        lua_pushinteger(L, Self(L)->View().ReadGlobal().remaining_enemies);
        return 1;
    }
    static int LuaRemainingDeployLimit(lua_State* L) {
        lua_pushinteger(L, Self(L)->View().ReadGlobal().remaining_deploy_limit);
        return 1;
    }
    static int LuaWave(lua_State* L) {
        const auto wave = Self(L)->View().ReadGlobal().active_wave;
        if (wave) lua_pushinteger(L, *wave);
        else lua_pushnil(L);
        return 1;
    }

    static std::pair<std::optional<std::uint32_t>, std::string> ReadRef(lua_State* L, int idx) {
        if (lua_isinteger(L, idx)) {
            const auto v = lua_tointeger(L, idx);
            if (v > 0) return {static_cast<std::uint32_t>(v), {}};
        } else if (lua_isstring(L, idx)) {
            return {std::nullopt, lua_tostring(L, idx)};
        } else if (lua_istable(L, idx)) {
            lua_getfield(L, idx, "instance_uid");
            if (lua_isinteger(L, -1)) {
                const auto v = lua_tointeger(L, -1);
                lua_pop(L, 1);
                if (v > 0) return {static_cast<std::uint32_t>(v), {}};
            } else {
                lua_pop(L, 1);
            }
            lua_getfield(L, idx, "card_uid");
            if (lua_isinteger(L, -1)) {
                const auto v = lua_tointeger(L, -1);
                lua_pop(L, 1);
                if (v > 0) return {static_cast<std::uint32_t>(v), {}};
            } else {
                lua_pop(L, 1);
            }
        }
        return {std::nullopt, {}};
    }

    static int LuaUnit(lua_State* L) {
        auto [uid, id] = ReadRef(L, 1);
        const auto found = Self(L)->View().FindUnit(true, uid, id);
        if (!found) { lua_pushnil(L); return 1; }
        PushUnitTable(L, *found);
        return 1;
    }

    static int LuaUnits(lua_State* L) {
        const auto units = Self(L)->View().UnitDetails(true);
        lua_newtable(L);
        for (std::size_t i = 0; i < units.size(); ++i) {
            PushUnitTable(L, units[i]);
            lua_rawseti(L, -2, static_cast<lua_Integer>(i + 1));
        }
        return 1;
    }

    static int LuaFindEnemy(lua_State* L) {
        auto [uid, id] = ReadRef(L, 1);
        const auto found = Self(L)->View().FindUnit(false, uid, id);
        if (!found) { lua_pushnil(L); return 1; }
        PushUnitTable(L, *found);
        return 1;
    }

    static int LuaEnemies(lua_State* L) {
        const auto enemies = Self(L)->View().UnitDetails(false);
        lua_newtable(L);
        for (std::size_t i = 0; i < enemies.size(); ++i) {
            PushUnitTable(L, enemies[i]);
            lua_rawseti(L, -2, static_cast<lua_Integer>(i + 1));
        }
        return 1;
    }

    static int LuaCard(lua_State* L) {
        auto [uid, id] = ReadRef(L, 1);
        for (const auto& card : Self(L)->View().CardStates()) {
            if ((uid && card.card_uid == *uid) || (!uid && card.id == id)) {
                PushCardTable(L, card);
                return 1;
            }
        }
        lua_pushnil(L);
        return 1;
    }

    static int LuaCards(lua_State* L) {
        const auto cards = Self(L)->View().CardStates();
        lua_newtable(L);
        for (std::size_t i = 0; i < cards.size(); ++i) {
            PushCardTable(L, cards[i]);
            lua_rawseti(L, -2, static_cast<lua_Integer>(i + 1));
        }
        return 1;
    }

    static int LuaDevice(lua_State* L) {
        std::optional<std::uint32_t> uid;
        std::optional<std::pair<int, int>> pos;
        std::string id;
        if (lua_isinteger(L, 1)) {
            uid = static_cast<std::uint32_t>(lua_tointeger(L, 1));
        } else if (lua_isstring(L, 1)) {
            id = lua_tostring(L, 1);
        } else if (lua_istable(L, 1)) {
            lua_getfield(L, 1, "row");
            lua_getfield(L, 1, "col");
            if (lua_isinteger(L, -2) && lua_isinteger(L, -1)) {
                pos = {static_cast<int>(lua_tointeger(L, -2)), static_cast<int>(lua_tointeger(L, -1))};
            }
            lua_pop(L, 2);
        }
        for (const auto& d : Self(L)->View().DeviceStates()) {
            if ((uid && d.instance_uid == *uid) ||
                (pos && d.row == pos->first && d.col == pos->second) ||
                (!uid && !pos && !id.empty() && d.id == id)) {
                PushDeviceTable(L, d);
                return 1;
            }
        }
        lua_pushnil(L);
        return 1;
    }

    static int LuaDevices(lua_State* L) {
        const auto devices = Self(L)->View().DeviceStates();
        lua_newtable(L);
        for (std::size_t i = 0; i < devices.size(); ++i) {
            PushDeviceTable(L, devices[i]);
            lua_rawseti(L, -2, static_cast<lua_Integer>(i + 1));
        }
        return 1;
    }

    static void PushCheck(lua_State* L, const ActionOutcome& result) {
        lua_newtable(L);
        lua_pushboolean(L, result.ok);
        lua_setfield(L, -2, "ok");
        lua_pushstring(L, result.code.c_str());
        lua_setfield(L, -2, "reason");
    }

    static int LuaCanDeploy(lua_State* L) {
        auto* self = Self(L);
        if (!self->controller) return luaL_error(L, "can_deploy requires an active tick");
        const int row = static_cast<int>(luaL_checkinteger(L, 2));
        const int col = static_cast<int>(luaL_checkinteger(L, 3));
        auto [uid, id] = ReadRef(L, 1);
        BattleActionExecutor exec(*self->runtime, self->controller);
        BattleActionExecutor::DeployCheck details;
        const auto state = self->View().ReadGlobal();
        PushCheck(L, exec.CanDeploy(uid, id, row, col, details));
        lua_pushinteger(L, state.cost);
        lua_setfield(L, -2, "cost");
        lua_pushinteger(L, state.remaining_deploy_limit);
        lua_setfield(L, -2, "remaining_deploy_limit");
        if (details.required_cost) {
            lua_pushinteger(L, *details.required_cost);
            lua_setfield(L, -2, "required_cost");
        }
        if (details.card_in_hand) {
            lua_pushboolean(L, *details.card_in_hand);
            lua_setfield(L, -2, "card_in_hand");
        }
        if (details.respawn_remaining_seconds) {
            lua_pushnumber(L, *details.respawn_remaining_seconds);
            lua_setfield(L, -2, "respawn_remaining_seconds");
        }
        if (details.tile_buildable) {
            lua_pushboolean(L, *details.tile_buildable);
            lua_setfield(L, -2, "tile_buildable");
        }
        if (details.occupant_uid) {
            lua_pushinteger(L, *details.occupant_uid);
            lua_setfield(L, -2, "occupant_uid");
            lua_pushstring(L, details.occupant_id.c_str());
            lua_setfield(L, -2, "occupant_id");
        }
        return 1;
    }

    static int LuaCanSkill(lua_State* L) {
        auto* self = Self(L);
        if (!self->controller) return luaL_error(L, "can_skill requires an active tick");
        auto [uid, id] = ReadRef(L, 1);
        BattleActionExecutor exec(*self->runtime, self->controller);
        BattleActionExecutor::SkillCheck details;
        PushCheck(L, exec.CanSkill(uid, id, details));
        lua_pushboolean(L, details.can_trigger_skill);
        lua_setfield(L, -2, "can_trigger_skill");
        lua_pushboolean(L, details.can_retrigger_skill);
        lua_setfield(L, -2, "can_retrigger_skill");
        if (!details.skill_state.empty()) {
            lua_pushstring(L, details.skill_state.c_str());
            lua_setfield(L, -2, "skill_state");
        }
        if (details.sp) {
            lua_pushnumber(L, *details.sp);
            lua_setfield(L, -2, "sp");
        }
        if (details.max_sp) {
            lua_pushinteger(L, *details.max_sp);
            lua_setfield(L, -2, "max_sp");
        }
        return 1;
    }

    static int LuaDeploy(lua_State* L) {
        auto* self = Self(L);
        auto [uid, id] = ReadRef(L, 1);
        const int row = static_cast<int>(luaL_checkinteger(L, 2));
        const int col = static_cast<int>(luaL_checkinteger(L, 3));
        const char* dir = luaL_checkstring(L, 4);
        const char* reason = luaL_optstring(L, 5, "");
        const char* phase = luaL_optstring(L, 6, "paused_ui");
        const bool immediate = std::string_view(phase) != "queue" || self->batch_pause != nullptr;

        BattleActionExecutor exec(*self->runtime, self->controller);
        const auto out = exec.Deploy(uid, id, row, col, dir, immediate);
        if (!out.ok) {
            self->RecordActionError("deploy", out.code, out.message);
            lua_pushnil(L);
            lua_pushlstring(L, out.code.data(), out.code.size());
            lua_pushlstring(L, out.message.data(), out.message.size());
            return 3;
        }
        self->RecordAction("deploy", out, row, col, dir, {}, reason);
        if (out.instance_uid > 0) lua_pushinteger(L, static_cast<lua_Integer>(out.instance_uid));
        else lua_pushboolean(L, 1);
        return 1;
    }

    static int LuaSkill(lua_State* L) {
        auto* self = Self(L);
        auto [uid, id] = ReadRef(L, 1);
        const char* extra = luaL_optstring(L, 2, "");
        const char* reason = luaL_optstring(L, 3, "");
        const char* phase = luaL_optstring(L, 4, "paused_ui");
        const bool immediate = std::string_view(phase) != "queue" || self->batch_pause != nullptr;

        BattleActionExecutor exec(*self->runtime, self->controller);
        const auto out = exec.TriggerSkill(uid, id, extra, immediate);
        if (!out.ok) {
            self->RecordActionError("skill", out.code, out.message);
            lua_pushboolean(L, 0);
            lua_pushlstring(L, out.code.data(), out.code.size());
            lua_pushlstring(L, out.message.data(), out.message.size());
            return 3;
        }
        self->RecordAction("skill", out, std::nullopt, std::nullopt, {}, extra, reason);
        lua_pushboolean(L, 1);
        return 1;
    }

    static int LuaWithdraw(lua_State* L) {
        auto* self = Self(L);
        auto [uid, id] = ReadRef(L, 1);
        const char* reason = luaL_optstring(L, 2, "");
        const char* phase = luaL_optstring(L, 3, "paused_ui");
        const bool immediate = std::string_view(phase) != "queue" || self->batch_pause != nullptr;

        BattleActionExecutor exec(*self->runtime, self->controller);
        const auto out = exec.Withdraw(uid, id, immediate);
        if (!out.ok) {
            self->RecordActionError("withdraw", out.code, out.message);
            lua_pushboolean(L, 0);
            lua_pushlstring(L, out.code.data(), out.code.size());
            lua_pushlstring(L, out.message.data(), out.message.size());
            return 3;
        }
        self->RecordAction("withdraw", out, std::nullopt, std::nullopt, {}, {}, reason);
        lua_pushboolean(L, 1);
        return 1;
    }

    static int LuaInteractDevice(lua_State* L) {
        auto* self = Self(L);
        std::optional<std::uint32_t> uid;
        std::optional<std::pair<int, int>> pos;
        if (lua_isinteger(L, 1)) {
            uid = static_cast<std::uint32_t>(lua_tointeger(L, 1));
        } else if (lua_istable(L, 1)) {
            lua_getfield(L, 1, "instance_uid");
            if (lua_isinteger(L, -1)) {
                uid = static_cast<std::uint32_t>(lua_tointeger(L, -1));
            }
            lua_pop(L, 1);
            if (!uid) {
                lua_getfield(L, 1, "row");
                lua_getfield(L, 1, "col");
                if (lua_isinteger(L, -2) && lua_isinteger(L, -1)) {
                    pos = {static_cast<int>(lua_tointeger(L, -2)), static_cast<int>(lua_tointeger(L, -1))};
                }
                lua_pop(L, 2);
            }
        }
        const char* extra = luaL_optstring(L, 2, "");
        const char* reason = luaL_optstring(L, 3, "");
        const char* phase = luaL_optstring(L, 4, "paused_ui");
        const bool immediate = std::string_view(phase) != "queue" || self->batch_pause != nullptr;

        BattleActionExecutor exec(*self->runtime, self->controller);
        const auto out = exec.InteractDevice(uid, pos, extra, immediate);
        if (!out.ok) {
            self->RecordActionError("interact_device", out.code, out.message);
            lua_pushboolean(L, 0);
            lua_pushlstring(L, out.code.data(), out.code.size());
            lua_pushlstring(L, out.message.data(), out.message.size());
            return 3;
        }
        self->RecordAction("interact_device", out,
                           pos ? std::optional<int>(pos->first) : std::nullopt,
                           pos ? std::optional<int>(pos->second) : std::nullopt,
                           {}, extra, reason);
        lua_pushboolean(L, 1);
        return 1;
    }

    static int LuaBeginBatch(lua_State* L) {
        auto* self = Self(L);
        if (!self->batch_pause) {
            self->batch_pause = std::make_unique<BattleActionExecutor::ScopedPause>(*self->runtime, self->controller);
        }
        return 0;
    }

    static int LuaEndBatch(lua_State* L) {
        Self(L)->batch_pause.reset();
        return 0;
    }

    static int LuaTile(lua_State* L) {
        auto* self = Self(L);
        if (!self->controller) return luaL_error(L, "tile requires an active tick");
        const auto row = luaL_checkinteger(L, 1);
        const auto col = luaL_checkinteger(L, 2);
        if (row < 0 || col < 0 || row > INT_MAX || col > INT_MAX) return 0;
        auto tile = self->View().Tile(static_cast<int>(row), static_cast<int>(col));
        if (!tile) return 0;
        PushTile(L, *tile);
        return 1;
    }

    static int LuaUnitStats(lua_State* L) {
        auto* self = Self(L);
        if (!self->recorder) return 0;
        auto [uid, id] = ReadRef(L, 1);
        auto* stats = self->recorder->Combat().Find(uid, id);
        if (!stats) return 0;
        lua_newtable(L);
        lua_pushinteger(L, stats->instance_uid);
        lua_setfield(L, -2, "instance_uid");
        lua_pushstring(L, stats->id.c_str());
        lua_setfield(L, -2, "id");
        lua_pushnumber(L, stats->damage_dealt.total);
        lua_setfield(L, -2, "damage_dealt");
        lua_pushnumber(L, stats->damage_taken.total);
        lua_setfield(L, -2, "damage_taken");
        lua_pushnumber(L, stats->healing_done);
        lua_setfield(L, -2, "healing_done");
        lua_pushnumber(L, stats->healing_received);
        lua_setfield(L, -2, "healing_received");
        lua_pushinteger(L, stats->kills);
        lua_setfield(L, -2, "kills");
        return 1;
    }

    static int LuaAbort(lua_State* L) {
        auto* self = Self(L);
        if (!self->recorder) return luaL_error(L, "abort requires an active tick");
        return AbortTick(L, self->abort_reason, [self] {
            self->recorder->Snapshot(self->current_frame, "aborted", self->View().SnapshotJson());
        });
    }

    static int LuaLog(lua_State* L) {
        auto* self = Self(L);
        const char* msg = luaL_optstring(L, 1, "");
        if (self->recorder) {
            self->recorder->Event(self->current_frame, "script_log", ",\"message\":" + QuoteJson(msg));
        }
        return 0;
    }

    static int LuaSnapshot(lua_State* L) {
        auto* self = Self(L);
        const char* tag = luaL_optstring(L, 1, "script");
        if (self->recorder) {
            self->recorder->Snapshot(self->current_frame, tag, self->View().SnapshotJson());
        }
        return 0;
    }

    static int LuaAssertFailed(lua_State* L) {
        auto* self = Self(L);
        const char* msg = luaL_optstring(L, 1, "assertion_failed");
        const char* src = luaL_optstring(L, 2, "");
        const int line = static_cast<int>(luaL_optinteger(L, 3, 0));
        std::string full = std::string(msg);
        if (line > 0) {
            full += " [" + std::string(src) + ":" + std::to_string(line) + "]";
        }
        if (self->recorder) {
            self->recorder->Event(self->current_frame, "assertion_failed", ",\"message\":" + QuoteJson(full));
            self->recorder->Snapshot(self->current_frame, "assertion_failed", self->View().SnapshotJson());
        }
        return 0;
    }

    static int LuaCallerLocation(lua_State* L) {
        const int level = static_cast<int>(luaL_optinteger(L, 1, 2));
        lua_Debug ar{};
        if (lua_getstack(L, level, &ar) && lua_getinfo(L, "Sl", &ar)) {
            lua_pushstring(L, ar.short_src);
            lua_pushinteger(L, ar.currentline);
            return 2;
        }
        lua_pushstring(L, "");
        lua_pushinteger(L, 0);
        return 2;
    }

    void OpenSandbox() {
        L = luaL_newstate();
        if (!L) throw std::runtime_error("Cannot allocate Lua 5.4 VM");
        luaL_requiref(L, "_G", luaopen_base, 1);
        lua_pop(L, 1);
        luaL_requiref(L, LUA_MATHLIBNAME, luaopen_math, 1);
        lua_pop(L, 1);
        luaL_requiref(L, LUA_STRLIBNAME, luaopen_string, 1);
        lua_pop(L, 1);
        luaL_requiref(L, LUA_TABLIBNAME, luaopen_table, 1);
        lua_pop(L, 1);
        luaL_requiref(L, LUA_COLIBNAME, luaopen_coroutine, 1);
        lua_pop(L, 1);
        luaL_requiref(L, LUA_UTF8LIBNAME, luaopen_utf8, 1);
        lua_pop(L, 1);

        // 移除不安全的全局加载/系统函数
        for (const char* forbidden : {"dofile", "loadfile", "load", "collectgarbage", "rawequal"}) {
            lua_pushnil(L);
            lua_setglobal(L, forbidden);
        }

        // 注册 _native 表
        lua_newtable(L);
        const std::pair<const char*, lua_CFunction> funcs[] = {
            {"frame", LuaFrame},
            {"time", LuaTime},
            {"cost", LuaCost},
            {"max_cost", LuaMaxCost},
            {"cost_rate", LuaCostRate},
            {"life_point", LuaLifePoint},
            {"max_life_point", LuaMaxLifePoint},
            {"remaining_enemies", LuaRemainingEnemies},
            {"remaining_deploy_limit", LuaRemainingDeployLimit},
            {"wave", LuaWave},
            {"unit", LuaUnit},
            {"units", LuaUnits},
            {"find_enemy", LuaFindEnemy},
            {"enemies", LuaEnemies},
            {"card", LuaCard},
            {"cards", LuaCards},
            {"device", LuaDevice},
            {"devices", LuaDevices},
            {"can_deploy", LuaCanDeploy},
            {"can_skill", LuaCanSkill},
            {"deploy", LuaDeploy},
            {"skill", LuaSkill},
            {"withdraw", LuaWithdraw},
            {"interact_device", LuaInteractDevice},
            {"begin_batch", LuaBeginBatch},
            {"end_batch", LuaEndBatch},
            {"abort", LuaAbort},
            {"tile", LuaTile},
            {"unit_stats", LuaUnitStats},
            {"log", LuaLog},
            {"snapshot", LuaSnapshot},
            {"assert_failed", LuaAssertFailed},
            {"caller_location", LuaCallerLocation},
        };
        for (const auto& [name, fn] : funcs) {
            lua_pushlightuserdata(L, this);
            lua_pushcclosure(L, fn, 1);
            lua_setfield(L, -2, name);
        }
        lua_setglobal(L, "_native");
    }

    std::string PendingCoroutinesJson() const {
        if (!L) return "";
        std::string rows;
        lua_sethook(L, InstructionLimitHook, LUA_MASKCOUNT, 50000);
        lua_getglobal(L, "__ark_pending");
        if (lua_isfunction(L, -1) && lua_pcall(L, 0, 1, 0) == LUA_OK && lua_istable(L, -1)) {
            const auto len = lua_rawlen(L, -1);
            for (lua_Unsigned i = 1; i <= len; ++i) {
                lua_rawgeti(L, -1, static_cast<lua_Integer>(i));
                if (lua_istable(L, -1)) {
                    lua_getfield(L, -1, "name");
                    const std::string name = lua_isstring(L, -1) ? lua_tostring(L, -1) : "";
                    lua_pop(L, 1);
                    lua_getfield(L, -1, "label");
                    const std::string label = lua_isstring(L, -1) ? lua_tostring(L, -1) : "";
                    lua_pop(L, 1);
                    lua_getfield(L, -1, "wait_kind");
                    const std::string kind = lua_isstring(L, -1) ? lua_tostring(L, -1) : "";
                    lua_pop(L, 1);
                    lua_getfield(L, -1, "line");
                    const int line = static_cast<int>(lua_tointeger(L, -1));
                    lua_pop(L, 1);
                    AppendJson(rows, "{\"name\":" + QuoteJson(name) +
                        ",\"label\":" + QuoteJson(label) +
                        ",\"wait_kind\":" + QuoteJson(kind) +
                        ",\"line\":" + std::to_string(line) + "}");
                }
                lua_pop(L, 1);
            }
        }
        lua_settop(L, 0);
        lua_sethook(L, nullptr, 0, 0);
        return rows;
    }
};

BattleLuaRuntime::BattleLuaRuntime() : impl_(std::make_unique<Impl>()) {}
BattleLuaRuntime::~BattleLuaRuntime() = default;

void BattleLuaRuntime::Reset() {
    impl_ = std::make_unique<Impl>();
}

void BattleLuaRuntime::Start(const LuaScriptContext& script) {
    Reset();
    impl_->script_path = script.path;
    impl_->script_sha256 = script.sha256;
    impl_->experiment_id = script.experiment_id;
    impl_->params_sha256 = script.params_sha256;
    impl_->max_instructions = script.max_instructions_per_tick > 0 ? script.max_instructions_per_tick : 200000;
    impl_->active = true;
    try {
        impl_->OpenSandbox();
        if (!lua_checkstack(impl_->L, 128)) throw std::runtime_error("Cannot allocate Lua parameter stack");
        PushParameter(impl_->L, script.params);
        lua_setglobal(impl_->L, "PARAMS");
        lua_sethook(impl_->L, InstructionLimitHook, LUA_MASKCOUNT, impl_->max_instructions);
        if (luaL_loadbuffer(impl_->L, kSchedulerBootstrap, std::strlen(kSchedulerBootstrap), "=@arkrogue_scheduler") != LUA_OK ||
            lua_pcall(impl_->L, 0, 0, 0) != LUA_OK) {
            const char* err = lua_tostring(impl_->L, -1);
            impl_->error_message = err ? err : "scheduler_bootstrap_failed";
            lua_sethook(impl_->L, nullptr, 0, 0);
            return;
        }
        const std::string chunk_name = "@" + (script.path.empty() ? std::string("script.lua") : script.path);
        if (luaL_loadbuffer(impl_->L, script.source.data(), script.source.size(), chunk_name.c_str()) != LUA_OK) {
            const char* err = lua_tostring(impl_->L, -1);
            impl_->error_message = err ? err : "lua_syntax_error";
            lua_sethook(impl_->L, nullptr, 0, 0);
            return;
        }
        if (lua_pcall(impl_->L, 0, 0, 0) != LUA_OK) {
            const char* err = lua_tostring(impl_->L, -1);
            impl_->error_message = err ? err : "lua_load_runtime_error";
            lua_sethook(impl_->L, nullptr, 0, 0);
            return;
        }
        lua_getglobal(impl_->L, "__ark_init");
        if (lua_pcall(impl_->L, 0, 0, 0) != LUA_OK) {
            const char* err = lua_tostring(impl_->L, -1);
            impl_->error_message = err ? err : "lua_init_error";
            lua_sethook(impl_->L, nullptr, 0, 0);
            return;
        }
        lua_sethook(impl_->L, nullptr, 0, 0);
        impl_->initialized = true;
    } catch (const std::exception& e) {
        impl_->error_message = e.what();
    }
}

bool BattleLuaRuntime::Active() const noexcept { return impl_->active; }
bool BattleLuaRuntime::Aborted() const noexcept { return impl_->abort_reason.has_value(); }
bool BattleLuaRuntime::HasError() const noexcept { return impl_->error_message.has_value(); }
std::string BattleLuaRuntime::ErrorMessage() const { return impl_->error_message.value_or(""); }

void BattleLuaRuntime::BeforeTick(il2cpp::Runtime& runtime, il2cpp::Object* controller,
                                  const BattleInspection& inspection,
                                  BattleEventRecorder& recorder) noexcept {
    if (!impl_->active || Aborted() || !impl_->initialized || impl_->error_message || !impl_->L) return;
    try {
        impl_->runtime = &runtime;
        impl_->controller = controller;
        impl_->inspection = &inspection;
        impl_->recorder = &recorder;
        const auto global = impl_->View().ReadGlobal();
        impl_->current_frame = global.frame;
        impl_->current_time = global.elapsed_seconds;

        lua_sethook(impl_->L, InstructionLimitHook, LUA_MASKCOUNT, static_cast<int>(impl_->max_instructions));
        lua_getglobal(impl_->L, "__ark_tick");
        if (lua_pcall(impl_->L, 0, 0, 0) != LUA_OK) {
            const char* err = lua_tostring(impl_->L, -1);
            if (!Aborted()) impl_->error_message = err ? err : "lua_tick_error";
            impl_->error_frame = global.frame;
            lua_settop(impl_->L, 0);
        }
        lua_sethook(impl_->L, nullptr, 0, 0);
        impl_->batch_pause.reset();
        impl_->runtime = nullptr;
        impl_->controller = nullptr;
        impl_->inspection = nullptr;
        impl_->recorder = nullptr;
    } catch (const std::exception& e) {
        impl_->batch_pause.reset();
        impl_->error_message = e.what();
        impl_->error_frame = impl_->current_frame;
        impl_->runtime = nullptr;
        impl_->controller = nullptr;
        impl_->inspection = nullptr;
        impl_->recorder = nullptr;
    }
}

void BattleLuaRuntime::Finish(std::filesystem::path record_path, std::uint64_t session,
                              std::string_view snapshot_sha256, std::string_view outcome,
                              const BattleEventRecorder& recorder) {
    if (!impl_->active) return;
    record_path.replace_extension(L".lua.json");
    auto temp = record_path;
    temp += L".tmp";
    const std::string effective_outcome = Aborted() ? "aborted" : impl_->error_message ? "script_error" : std::string(outcome);
    const std::string pending = impl_->PendingCoroutinesJson();

    std::string script_error_json = "null";
    if (impl_->error_message) {
        script_error_json = "{\"frame\":" + std::to_string(impl_->error_frame) +
            ",\"message\":" + QuoteJson(*impl_->error_message) + "}";
    }

    std::string diagnosis_json = "null";
    if (effective_outcome != "win" || !impl_->action_errors_.empty()) {
        diagnosis_json = "{\"leaked_enemies\":[" + recorder.LeakedJson() +
            "],\"died_units\":[" + recorder.DiedJson() +
            "],\"pending_coroutines\":[" + pending +
            "],\"action_errors\":[" + impl_->action_errors_ + "]}";
    }

    const auto battle_end_opt = recorder.BattleEndFrame();
    const unsigned effective_end = battle_end_opt ? *battle_end_opt :
        (Aborted() ? impl_->current_frame :
            (recorder.LastFrame() > impl_->current_frame ? recorder.LastFrame() : impl_->current_frame));
    const unsigned reported_duration = Aborted() ? impl_->current_frame :
        (effective_end > recorder.LastFrame() ? effective_end : recorder.LastFrame());
    const std::string battle_end_json = battle_end_opt ? std::to_string(*battle_end_opt) :
        (Aborted() || effective_outcome == "script_error" ? std::to_string(impl_->current_frame) : "null");
    try {
        std::ofstream out(temp, std::ios::binary | std::ios::trunc);
        out << "{\"schema\":\"arkrogue-lua-report-v2\""
            << ",\"pid\":" << GetCurrentProcessId()
            << ",\"session\":" << session
            << ",\"snapshot_sha256\":" << QuoteJson(snapshot_sha256)
            << ",\"script_path\":" << QuoteJson(impl_->script_path)
            << ",\"script_sha256\":" << QuoteJson(impl_->script_sha256)
            << ",\"experiment_id\":" << (impl_->experiment_id.empty() ? "null" : QuoteJson(impl_->experiment_id))
            << ",\"params_sha256\":" << (impl_->params_sha256.empty() ? "null" : QuoteJson(impl_->params_sha256))
            << ",\"outcome\":" << QuoteJson(effective_outcome)
            << ",\"battle_end_frame\":" << battle_end_json
            << ",\"terminal_summary\":" << recorder.Summary().Json()
            << ",\"recorder_diagnostics\":" << recorder.Diagnostics().Json()
            << ",\"combat_stats\":" << recorder.Combat().Json(effective_end);
        if (!recorder.Trace().filter.unit_ids.empty()) {
            out << ",\"attack_trace\":[" << recorder.Trace().Rows() << "]";
        }
        if (!recorder.CombatError().empty()) {
            out << ",\"combat_error\":" << QuoteJson(recorder.CombatError());
        }
        if (Aborted()) {
            out << ",\"aborted\":{\"frame\":" << impl_->current_frame
                << ",\"reason\":" << QuoteJson(*impl_->abort_reason) << "}";
        }
        out << ",\"duration_frames\":" << reported_duration
            << ",\"script_error\":" << script_error_json
            << ",\"failure_diagnosis\":" << diagnosis_json
            << ",\"executed_axis\":[" << impl_->executed_axis_ << "]"
            << ",\"human_steps\":[" << impl_->human_steps_ << "]"
            << ",\"events\":[" << recorder.EventsJson() << "]"
            << ",\"snapshots\":[" << recorder.SnapshotsJson() << "]}\n";
        out.close();
        if (!out) throw std::runtime_error("Cannot save lua report");
        std::filesystem::rename(temp, record_path);
        Reset();
    } catch (...) {
        std::error_code ignored;
        std::filesystem::remove(temp, ignored);
        throw;
    }
}

}  // namespace ark
