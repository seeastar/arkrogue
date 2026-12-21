#include "battle_action_executor.h"
#include "battle_deployment.h"
#include "native_bindings.h"

#include <array>
#include <set>
#include <stdexcept>

namespace ark {
namespace {
using il2cpp::Object;
using il2cpp::Runtime;
using native::MethodId;

template <typename T>
T Unbox(Runtime& runtime, Object* value) {
    if (!value) throw std::runtime_error("Missing native battle value");
    return *static_cast<const T*>(runtime.Unbox(value));
}

std::string OptionalString(Runtime& runtime, Object* value) {
    return value ? runtime.ReadString(value) : std::string{};
}

std::int32_t DefaultSide(Runtime& runtime) {
    auto* type = runtime.FindClass("Torappu", "PlayerSide", "Torappu.Common");
    return runtime.GetStaticField<std::int32_t>(type, "DEFAULT");
}

std::optional<std::int32_t> ParseDirection(Runtime& runtime, std::string_view direction) {
    std::string_view field;
    if (direction == "up") field = "UP";
    else if (direction == "right") field = "RIGHT";
    else if (direction == "down") field = "DOWN";
    else if (direction == "left") field = "LEFT";
    else return std::nullopt;
    auto* type = runtime.FindClass("Torappu", "SharedConsts+Direction", "Torappu.Common");
    return runtime.GetStaticField<std::int32_t>(type, field);
}

ActionOutcome Fail(std::string code, std::string message) {
    return ActionOutcome{false, std::move(code), std::move(message), 0, 0, {}, {}};
}

std::set<std::uint32_t> AliveCharacterUids(Runtime& runtime, Object* controller, std::uint32_t card_uid) {
    std::set<std::uint32_t> uids;
    auto* manager = runtime.Call(controller, "get_unitManager");
    auto* units = manager ? runtime.Call(manager, "get_characters") : nullptr;
    if (!units) return uids;
    auto* char_type = runtime.FindClass("Torappu.Battle", "Character");
    const auto count = Unbox<std::int32_t>(runtime, runtime.Call(units, "get_count"));
    for (std::int32_t i = 0; i < count; ++i) {
        std::array<void*, 1> idx{&i};
        auto* unit = runtime.Call(units, "get_Item", idx);
        if (!unit || !runtime.IsInstance(unit, char_type)) continue;
        if (!Unbox<bool>(runtime, runtime.Call(unit, "get_alive"))) continue;
        if (Unbox<std::uint32_t>(runtime, runtime.Call(unit, "get_cardUid")) == card_uid) {
            uids.insert(Unbox<std::uint32_t>(runtime, runtime.Call(unit, "get_instanceUid")));
        }
    }
    return uids;
}

std::uint32_t FindSpawnedUid(Runtime& runtime, Object* controller, std::uint32_t card_uid,
                             std::int32_t row, std::int32_t col,
                             const std::set<std::uint32_t>& before) {
    auto* manager = runtime.Call(controller, "get_unitManager");
    auto* units = manager ? runtime.Call(manager, "get_characters") : nullptr;
    if (!units) return 0;
    auto* char_type = runtime.FindClass("Torappu.Battle", "Character");
    const auto count = Unbox<std::int32_t>(runtime, runtime.Call(units, "get_count"));
    std::uint32_t fallback = 0;
    for (std::int32_t i = 0; i < count; ++i) {
        std::array<void*, 1> idx{&i};
        auto* unit = runtime.Call(units, "get_Item", idx);
        if (!unit || !runtime.IsInstance(unit, char_type)) continue;
        if (!Unbox<bool>(runtime, runtime.Call(unit, "get_alive"))) continue;
        if (Unbox<std::uint32_t>(runtime, runtime.Call(unit, "get_cardUid")) != card_uid) continue;
        const auto uid = Unbox<std::uint32_t>(runtime, runtime.Call(unit, "get_instanceUid"));
        const auto pos = Unbox<native::GridPosition>(runtime, runtime.Call(unit, "get_gridPosition"));
        if (!before.contains(uid)) {
            if (pos.row == row && pos.col == col) return uid;
            fallback = uid;
        } else if (fallback == 0 && pos.row == row && pos.col == col) {
            fallback = uid;
        }
    }
    return fallback;
}

Object* FindAliveCharacter(Runtime& runtime, Object* controller, std::optional<std::uint32_t> unit_uid,
                           std::string_view char_id, std::string& error_code, std::string& error_msg) {
    auto* manager = runtime.Call(controller, "get_unitManager");
    auto* units = manager ? runtime.Call(manager, "get_characters") : nullptr;
    if (!units) {
        error_code = "unit_not_found";
        error_msg = "Character collection is unavailable";
        return nullptr;
    }
    auto* char_type = runtime.FindClass("Torappu.Battle", "Character");
    const auto count = Unbox<std::int32_t>(runtime, runtime.Call(units, "get_count"));
    if (unit_uid) {
        for (std::int32_t i = 0; i < count; ++i) {
            std::array<void*, 1> idx{&i};
            auto* unit = runtime.Call(units, "get_Item", idx);
            if (!unit || !runtime.IsInstance(unit, char_type)) continue;
            if (!Unbox<bool>(runtime, runtime.Call(unit, "get_alive"))) continue;
            if (Unbox<std::uint32_t>(runtime, runtime.Call(unit, "get_instanceUid")) == *unit_uid) {
                return unit;
            }
        }
        error_code = "unit_not_found";
        error_msg = "No alive character with instance_uid=" + std::to_string(*unit_uid);
        return nullptr;
    }
    if (char_id.empty()) {
        error_code = "invalid_request";
        error_msg = "Target unit_uid or id is required";
        return nullptr;
    }
    Object* matched = nullptr;
    std::size_t matches = 0;
    for (std::int32_t i = 0; i < count; ++i) {
        std::array<void*, 1> idx{&i};
        auto* unit = runtime.Call(units, "get_Item", idx);
        if (!unit || !runtime.IsInstance(unit, char_type)) continue;
        if (!Unbox<bool>(runtime, runtime.Call(unit, "get_alive"))) continue;
        if (OptionalString(runtime, runtime.Call(unit, "get_id")) == char_id) {
            matched = unit;
            ++matches;
        }
    }
    if (matches == 0) {
        error_code = "unit_not_found";
        error_msg = "No alive character with id=" + std::string(char_id);
        return nullptr;
    }
    if (matches > 1) {
        error_code = "ambiguous_unit";
        error_msg = "Multiple alive units share id=" + std::string(char_id) + "; specify instance_uid";
        return nullptr;
    }
    return matched;
}

class LocalRoot final {
public:
    LocalRoot(Runtime& runtime, Object* object) : runtime_(runtime) {
        if (object) handle_ = runtime_.Root(object);
    }
    ~LocalRoot() {
        if (handle_) runtime_.Unroot(handle_);
    }
    LocalRoot(const LocalRoot&) = delete;
    LocalRoot& operator=(const LocalRoot&) = delete;

private:
    Runtime& runtime_;
    std::uint32_t handle_ = 0;
};
}  // namespace

BattleActionExecutor::ScopedPause::ScopedPause(Runtime& runtime, Object* controller)
    : runtime_(runtime), controller_(controller) {
    if (!controller_) return;
    pause_key_ = runtime_.GetStaticField<std::int32_t>(
        runtime_.FindClass("Torappu.Battle", "Consts+BattlePauseKey"), "UI_CONTROLLER");
    bool paused = Unbox<bool>(runtime_, runtime_.Call(controller_, "get_isPaused"));
    if (!paused) {
        paused = true;
        std::array<void*, 2> args{&paused, &pause_key_};
        runtime_.Call(controller_, "SetPaused", args);
        restore_ = true;
    }
}

BattleActionExecutor::ScopedPause::~ScopedPause() {
    if (!restore_ || !controller_) return;
    try {
        bool paused = false;
        std::array<void*, 2> args{&paused, &pause_key_};
        runtime_.Call(controller_, "SetPaused", args);
    } catch (...) {}
}

ActionOutcome BattleActionExecutor::CanDeploy(std::optional<std::uint32_t> uid, std::string_view id,
                                               int row, int col, DeployCheck& details, Object* resolved) {
    Object* tile = nullptr;
    return CheckDeploy(uid, id, row, col, tile, &details, resolved);
}

ActionOutcome BattleActionExecutor::CheckDeploy(std::optional<std::uint32_t> card_uid, std::string_view char_id,
                                                 int row, int col, Object*& tile, DeployCheck* details, Object* resolved) {
    if (!controller_) return Fail("battle_unavailable", "BattleController is unavailable");
    if (Unbox<bool>(runtime_, runtime_.Call(controller_, "get_isAutoReplayOn"))) {
        return Fail("auto_replay_active", "Cannot deploy while auto replay is active");
    }
    auto side = DefaultSide(runtime_);
    std::array<void*, 1> side_args{&side};
    auto* deck = runtime_.Call(controller_, runtime_.FindBoundMethod(MethodId::GetSideDeck), side_args);
    if (!deck) return Fail("deck_unavailable", "Battle deck is unavailable");

    Object* card = resolved;
    if (!card && card_uid) {
        auto uid = *card_uid;
        std::array<void*, 1> args{&uid};
        card = runtime_.Call(deck, "FindCard", args);
        if (!card) return Fail("card_not_found", "No card with card_uid=" + std::to_string(uid));
    } else if (!card) {
        auto* cards = runtime_.Call(deck, "get_cards");
        std::size_t matches = 0;
        for (std::size_t i = 0; cards && i < runtime_.ArrayLength(cards); ++i) {
            auto* candidate = runtime_.ArrayGetValue(cards, i);
            if (candidate && OptionalString(runtime_, runtime_.Call(candidate, "get_key")) == char_id) {
                card = candidate;
                ++matches;
            }
        }
        if (matches == 0) return Fail("card_not_found", "No card with id=" + std::string(char_id));
        if (matches > 1) return Fail("ambiguous_card", "Multiple cards share id=" + std::string(char_id));
    }

    const auto actual_card_uid = Unbox<std::uint32_t>(runtime_, runtime_.Call(card, "get_uniqueId"));
    const auto actual_id = OptionalString(runtime_, runtime_.Call(card, "get_key"));
    if (details) {
        details->required_cost = Unbox<int>(runtime_, runtime_.Call(card, "get_cost"));
        details->card_in_hand = Unbox<bool>(runtime_, runtime_.Call(card, "get_isInHand"));
        auto* remaining = runtime_.Call(card, "get_respawnRemainingTime");
        details->respawn_remaining_seconds = Unbox<float>(runtime_, runtime_.Call(remaining, "AsFloat"));
    }
    ActionOutcome readiness{true, "ok", {}, 0, actual_card_uid, actual_id, {}};
    if (!Unbox<bool>(runtime_, runtime_.Call(card, "get_readyToSpawn"))) {
        const bool ready_no_cost = Unbox<bool>(runtime_, runtime_.Call(card, "get_readyToSpawnWithoutCheckCost"));
        readiness = Fail(ready_no_cost ? "insufficient_cost" : "card_not_ready",
                    ready_no_cost ? "Insufficient cost for " + actual_id : "Card not ready: " + actual_id);
        if (!details) return readiness;
    }

    auto* map = runtime_.Call(controller_, "get_map");
    if (!map) return Fail("battle_unavailable", "Battle map is unavailable");
    const auto width = Unbox<std::int32_t>(runtime_, runtime_.Call(map, "get_width"));
    const auto height = Unbox<std::int32_t>(runtime_, runtime_.Call(map, "get_height"));
    if (row < 0 || row >= height || col < 0 || col >= width) {
        return Fail("invalid_tile", "Tile out of bounds");
    }
    std::array<void*, 2> tile_args{&row, &col};
    tile = runtime_.Call(map, runtime_.FindBoundMethod(MethodId::GetMapTile), tile_args);
    if (!tile) return Fail("invalid_tile", "Tile does not exist");

    bool check_host = true;
    bool manual = true;
    bool ignore_advanced = false;
    std::array<void*, 4> check_args{tile, &check_host, &manual, &ignore_advanced};
    const bool buildable = Unbox<bool>(
        runtime_, runtime_.Call(card, runtime_.FindBoundMethod(MethodId::CardCheckBuildable), check_args));
    if (details) {
        details->tile_buildable = buildable;
        if (auto* occupant = runtime_.Call(tile, "GetCharacter")) {
            details->occupant_uid = Unbox<std::uint32_t>(runtime_, runtime_.Call(occupant, "get_instanceUid"));
            details->occupant_id = OptionalString(runtime_, runtime_.Call(occupant, "get_id"));
        }
    }
    if (!readiness.ok) return readiness;
    if (!buildable) return Fail("tile_not_buildable", "Tile is not buildable for " + actual_id);
    return readiness;
}

ActionOutcome BattleActionExecutor::Deploy(std::optional<std::uint32_t> card_uid,
                                           std::string_view char_id,
                                           std::int32_t row, std::int32_t col,
                                           std::string_view direction,
                                           bool immediate_paused) {
    const auto dir = ParseDirection(runtime_, direction);
    if (!dir) return Fail("invalid_direction", "direction must be up, right, down, or left");

    Object* tile = nullptr;
    const auto check = CheckDeploy(card_uid, char_id, row, col, tile, nullptr);
    if (!check.ok) return check;
    const auto actual_card_uid = check.card_uid;
    const auto& actual_id = check.target_id;
    const auto before_uids = AliveCharacterUids(runtime_, controller_, actual_card_uid);
    auto uid_arg = actual_card_uid;
    auto dir_arg = *dir;
    std::array<void*, 3> spawn_args{&uid_arg, &dir_arg, tile};

    bool ok = false;
    std::string phase = immediate_paused ? "paused_ui" : "queue";
    if (immediate_paused) {
        ScopedPause pause(runtime_, controller_);
        auto* queue = runtime_.GetField<Object*>(controller_, "m_playerOpQueue");
        ImmediateDeployment immediate(runtime_, queue);
        if (immediate.Blocked()) return Fail("pending_operation_exists", "Pending player operation exists");
        ok = Unbox<bool>(runtime_, runtime_.Call(controller_, runtime_.FindBoundMethod(MethodId::PlayerOpSpawn), spawn_args));
    } else {
        ok = Unbox<bool>(runtime_, runtime_.Call(controller_, runtime_.FindBoundMethod(MethodId::PlayerOpSpawn), spawn_args));
    }
    if (!ok) return Fail("operation_rejected", "PlayerOp_Spawn rejected " + actual_id);

    const auto spawned_uid = immediate_paused
        ? FindSpawnedUid(runtime_, controller_, actual_card_uid, row, col, before_uids)
        : 0;
    return ActionOutcome{true, "ok", {}, spawned_uid, actual_card_uid, actual_id, phase};
}

ActionOutcome BattleActionExecutor::CanSkill(std::optional<std::uint32_t> uid, std::string_view id,
                                              SkillCheck& details, Object* resolved) {
    Object* unit = resolved;
    return CheckSkill(uid, id, unit, &details);
}

ActionOutcome BattleActionExecutor::CheckSkill(std::optional<std::uint32_t> unit_uid, std::string_view char_id,
                                                Object*& unit, SkillCheck* details) {
    if (!controller_) return Fail("battle_unavailable", "BattleController is unavailable");
    if (Unbox<bool>(runtime_, runtime_.Call(controller_, "get_isAutoReplayOn"))) {
        return Fail("auto_replay_active", "Cannot trigger skill while auto replay is active");
    }
    std::string code, message;
    if (!unit) unit = FindAliveCharacter(runtime_, controller_, unit_uid, char_id, code, message);
    if (!unit) return Fail(std::move(code), std::move(message));

    const auto actual_uid = Unbox<std::uint32_t>(runtime_, runtime_.Call(unit, "get_instanceUid"));
    const auto actual_id = OptionalString(runtime_, runtime_.Call(unit, "get_id"));
    auto* skill = runtime_.Call(unit, "get_skill");
    if (!skill) return Fail("skill_unavailable", "Unit has no skill: " + actual_id);

    auto side = DefaultSide(runtime_);
    std::array<void*, 1> side_args{&side};
    const bool triggerable = Unbox<bool>(
        runtime_, runtime_.Call(skill, runtime_.FindBoundMethod(MethodId::SkillIsOpTriggerable), side_args));
    const bool active = Unbox<bool>(runtime_, runtime_.Call(unit, "get_isInSkillState")) ||
        Unbox<bool>(runtime_, runtime_.Call(skill, "get_isAffecting"));
    const bool retriggerable = active && Unbox<bool>(runtime_, runtime_.Call(skill, "IsOpRetriggerable", side_args));
    if (details) {
        details->can_trigger_skill = triggerable;
        details->can_retrigger_skill = retriggerable;
        auto* sp = runtime_.Call(unit, "get_sp");
        details->sp = Unbox<float>(runtime_, runtime_.Call(sp, "AsFloat"));
        details->max_sp = Unbox<int>(runtime_, runtime_.Call(unit, "get_maxSp"));
        auto* progress = runtime_.Call(skill, "get_progressToReady");
        const bool ready = Unbox<float>(runtime_, runtime_.Call(progress, "AsFloat")) >= 1.0f;
        const bool locked = !Unbox<bool>(runtime_, runtime_.Call(skill, "get_ownerSkillActivatable"));
        details->skill_state = active ? "active" : triggerable ? "ready" : locked ? "lock" : ready ? "ready" : "charging";
    }
    if (!triggerable && !retriggerable) {
        return Fail("skill_not_ready", "Skill is not triggerable or retriggerable for " + actual_id);
    }

    return ActionOutcome{true, "ok", {}, actual_uid, 0, actual_id, {}};
}

ActionOutcome BattleActionExecutor::TriggerSkill(std::optional<std::uint32_t> unit_uid,
                                                 std::string_view char_id,
                                                 std::string_view extra,
                                                 bool immediate_paused) {
    Object* unit = nullptr;
    const auto check = CheckSkill(unit_uid, char_id, unit, nullptr);
    if (!check.ok) return check;
    const auto actual_uid = check.instance_uid;
    const auto& actual_id = check.target_id;
    auto* extra_obj = runtime_.NewString(std::string(extra));
    LocalRoot hold(runtime_, extra_obj);
    std::array<void*, 2> trig_args{unit, extra_obj};

    bool ok = false;
    std::string phase = immediate_paused ? "paused_ui" : "queue";
    if (immediate_paused) {
        ScopedPause pause(runtime_, controller_);
        auto* queue = runtime_.GetField<Object*>(controller_, "m_playerOpQueue");
        ImmediateDeployment immediate(runtime_, queue);
        if (immediate.Blocked()) return Fail("pending_operation_exists", "Pending player operation exists");
        ok = Unbox<bool>(runtime_, runtime_.Call(controller_, runtime_.FindBoundMethod(MethodId::PlayerOpTrigSkill), trig_args));
    } else {
        ok = Unbox<bool>(runtime_, runtime_.Call(controller_, runtime_.FindBoundMethod(MethodId::PlayerOpTrigSkill), trig_args));
    }
    if (!ok) return Fail("operation_rejected", "PlayerOp_TrigSkill rejected for " + actual_id);
    return ActionOutcome{true, "ok", {}, actual_uid, 0, actual_id, phase};
}

ActionOutcome BattleActionExecutor::Withdraw(std::optional<std::uint32_t> unit_uid,
                                             std::string_view char_id,
                                             bool immediate_paused) {
    if (!controller_) return Fail("battle_unavailable", "BattleController is unavailable");
    if (Unbox<bool>(runtime_, runtime_.Call(controller_, "get_isAutoReplayOn"))) {
        return Fail("auto_replay_active", "Cannot withdraw while auto replay is active");
    }
    std::string code, message;
    auto* unit = FindAliveCharacter(runtime_, controller_, unit_uid, char_id, code, message);
    if (!unit) return Fail(std::move(code), std::move(message));

    const auto actual_uid = Unbox<std::uint32_t>(runtime_, runtime_.Call(unit, "get_instanceUid"));
    const auto actual_id = OptionalString(runtime_, runtime_.Call(unit, "get_id"));
    if (!Unbox<bool>(runtime_, runtime_.Call(unit, "get_manuallyWithdrawable"))) {
        return Fail("not_withdrawable", "Unit cannot be manually withdrawn: " + actual_id);
    }

    std::array<void*, 1> args{unit};
    bool ok = false;
    std::string phase = immediate_paused ? "paused_ui" : "queue";
    if (immediate_paused) {
        ScopedPause pause(runtime_, controller_);
        auto* queue = runtime_.GetField<Object*>(controller_, "m_playerOpQueue");
        ImmediateDeployment immediate(runtime_, queue);
        if (immediate.Blocked()) return Fail("pending_operation_exists", "Pending player operation exists");
        ok = Unbox<bool>(runtime_, runtime_.Call(controller_, runtime_.FindBoundMethod(MethodId::PlayerOpWithdraw), args));
    } else {
        ok = Unbox<bool>(runtime_, runtime_.Call(controller_, runtime_.FindBoundMethod(MethodId::PlayerOpWithdraw), args));
    }
    if (!ok) return Fail("operation_rejected", "PlayerOp_Withdraw rejected for " + actual_id);
    return ActionOutcome{true, "ok", {}, actual_uid, 0, actual_id, phase};
}

ActionOutcome BattleActionExecutor::InteractDevice(std::optional<std::uint32_t> device_uid,
                                                   std::optional<std::pair<std::int32_t, std::int32_t>> pos,
                                                   std::string_view extra,
                                                   bool immediate_paused) {
    if (!controller_) return Fail("battle_unavailable", "BattleController is unavailable");
    if (device_uid) {
        return TriggerSkill(device_uid, {}, extra, immediate_paused);
    }
    if (!pos) return Fail("invalid_request", "interact_device requires device_uid or {row, col}");

    auto* manager = runtime_.Call(controller_, "get_unitManager");
    auto* units = manager ? runtime_.Call(manager, "get_characters") : nullptr;
    if (!units) return Fail("device_not_found", "Character collection is unavailable");
    auto* char_type = runtime_.FindClass("Torappu.Battle", "Character");
    auto* trap_type = runtime_.FindClass("Torappu.Battle", "Trap");
    const auto count = Unbox<std::int32_t>(runtime_, runtime_.Call(units, "get_count"));
    std::optional<std::uint32_t> matched_uid;
    for (std::int32_t i = 0; i < count; ++i) {
        std::array<void*, 1> idx{&i};
        auto* unit = runtime_.Call(units, "get_Item", idx);
        if (!unit || !runtime_.IsInstance(unit, char_type)) continue;
        if (!Unbox<bool>(runtime_, runtime_.Call(unit, "get_alive"))) continue;
        const auto grid = Unbox<native::GridPosition>(runtime_, runtime_.Call(unit, "get_gridPosition"));
        if (grid.row != pos->first || grid.col != pos->second) continue;
        if (runtime_.IsInstance(unit, trap_type)) {
            matched_uid = Unbox<std::uint32_t>(runtime_, runtime_.Call(unit, "get_instanceUid"));
            break;
        }
        auto* data = runtime_.Call(unit, "get_data");
        if (data && runtime_.GetField<int>(data, "profession") == 256) {
            matched_uid = Unbox<std::uint32_t>(runtime_, runtime_.Call(unit, "get_instanceUid"));
            break;
        }
    }
    if (!matched_uid) {
        return Fail("device_not_found",
                    "No interactable device at (" + std::to_string(pos->first) + ", " + std::to_string(pos->second) + ")");
    }
    return TriggerSkill(matched_uid, {}, extra, immediate_paused);
}

}  // namespace ark
