#include "battle_dev_channel.h"

#include "battle.h"
#include "battle_deployment.h"
#include "battle_inspection.h"
#include "control_receipt.h"
#include "battle_diagnostics.h"
#include "bootstrap.h"
#include "configuration.h"
#include "il2cpp.h"
#include "native_bindings.h"
#include "protocol.h"

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <limits>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace ark {
namespace {

constexpr DWORD kRequestBufferBytes = 16384;
constexpr DWORD kResponseBufferBytes = 131072;
constexpr ULONGLONG kIdleDisconnectMs = 2000;

std::string EncodeFloat(float value) {
    if (!std::isfinite(value)) return "null";
    char buffer[32];
    const auto encoded = std::to_chars(buffer, buffer + sizeof(buffer), value);
    if (encoded.ec != std::errc{}) return "null";
    return {buffer, encoded.ptr};
}

template <typename T>
T UnboxValue(il2cpp::Runtime& runtime, il2cpp::Object* value) {
    if (value == nullptr) throw std::runtime_error("Missing managed value");
    return *static_cast<const T*>(runtime.Unbox(value));
}

std::string OptionalManagedString(il2cpp::Runtime& runtime, il2cpp::Object* value) {
    return value ? runtime.ReadString(value) : std::string{};
}

float FixedAsFloat(il2cpp::Runtime& runtime, il2cpp::Object* boxed_fp) {
    if (boxed_fp == nullptr) return 0.0f;
    return UnboxValue<float>(runtime, runtime.Call(boxed_fp, "AsFloat"));
}

std::int32_t PlayerSideDefault(il2cpp::Runtime& runtime) {
    auto* side_type = runtime.FindClass("Torappu", "PlayerSide", "Torappu.Common");
    return runtime.GetStaticField<std::int32_t>(side_type, "DEFAULT");
}

std::int32_t PauseKeyUiController(il2cpp::Runtime& runtime) {
    auto* key_type = runtime.FindClass("Torappu.Battle", "Consts+BattlePauseKey");
    return runtime.GetStaticField<std::int32_t>(key_type, "UI_CONTROLLER");
}

void SetControllerPaused(il2cpp::Runtime& runtime, il2cpp::Object* controller, bool paused) {
    auto key = PauseKeyUiController(runtime);
    std::array<void*, 2> args{&paused, &key};
    runtime.Call(controller, "SetPaused", args);
}

std::string_view DirectionName(std::int32_t value) noexcept {
    switch (value) {
    case 0: return "up";
    case 1: return "right";
    case 2: return "down";
    case 3: return "left";
    default: return "invalid";
    }
}

std::optional<std::int32_t> ParseDirection(il2cpp::Runtime& runtime, std::string_view text) {
    const char* field = nullptr;
    if (text == "up" || text == "UP") field = "UP";
    else if (text == "right" || text == "RIGHT") field = "RIGHT";
    else if (text == "down" || text == "DOWN") field = "DOWN";
    else if (text == "left" || text == "LEFT") field = "LEFT";
    else return std::nullopt;
    auto* dir_type = runtime.FindClass("Torappu", "SharedConsts+Direction", "Torappu.Common");
    return runtime.GetStaticField<std::int32_t>(dir_type, field);
}

std::string_view SpeedLevelName(std::int32_t value) noexcept {
    switch (value) {
    case 0: return "slow_motion";
    case 1: return "standard";
    case 2: return "fast";
    case 3: return "super_fast";
    default: return "unknown";
    }
}

std::string_view CardStateName(std::int32_t value) noexcept {
    switch (value) {
    case 0: return "NONE";
    case 1: return "READY";
    case 2: return "USING";
    case 3: return "RESPAWNING";
    case 4: return "QUEUING";
    default: return "UNKNOWN";
    }
}

std::string_view BuildableTypeName(std::int32_t value) noexcept {
    switch (value) {
    case 0: return "NONE";
    case 1: return "MELEE";
    case 2: return "RANGED";
    case 3: return "ALL";
    default: return "UNKNOWN";
    }
}

std::string_view PassableMaskName(std::int32_t value) noexcept {
    switch (value) {
    case 0: return "NONE";
    case 1: return "WALK_ONLY";
    case 2: return "FLY_ONLY";
    case 3: return "ALL";
    default: return "UNKNOWN";
    }
}

class RootScope final {
public:
    explicit RootScope(il2cpp::Runtime& runtime) : runtime_(runtime) {}
    ~RootScope() {
        for (auto it = roots_.rbegin(); it != roots_.rend(); ++it) {
            try {
                runtime_.Unroot(*it);
            } catch (...) {
            }
        }
    }
    RootScope(const RootScope&) = delete;
    RootScope& operator=(const RootScope&) = delete;

    il2cpp::Object* Hold(il2cpp::Object* object) {
        if (object != nullptr) roots_.push_back(runtime_.Root(object));
        return object;
    }

private:
    il2cpp::Runtime& runtime_;
    std::vector<il2cpp::RootHandle> roots_;
};

class RequestJson final {
public:
    RequestJson(il2cpp::Runtime& runtime, std::string_view text)
        : runtime_(runtime), scope_(runtime) {
        auto* type = runtime_.FindClass("Newtonsoft.Json.Linq", "JObject", "Newtonsoft.Json");
        std::array<void*, 1> args{scope_.Hold(runtime_.NewString(text))};
        root_ = scope_.Hold(runtime_.CallStatic(type, "Parse", args));
        if (root_ == nullptr || Kind(root_) != KindValue("Object")) {
            throw std::runtime_error("Request must be a JSON object");
        }
    }

    bool Has(std::string_view name) {
        return GetToken(name) != nullptr;
    }

    std::optional<std::string> OptionalString(std::string_view name) {
        auto* token = GetToken(name);
        if (token == nullptr || Kind(token) == KindValue("Null")) return std::nullopt;
        if (Kind(token) != KindValue("String")) {
            throw std::runtime_error("Expected string for field: " + std::string(name));
        }
        return runtime_.ReadString(runtime_.Call(token, "get_Value"));
    }

    bool OptionalFlag(std::string_view name) {
        auto* token = GetToken(name);
        if (!token) return false;
        if (Kind(token) != KindValue("Boolean")) throw std::runtime_error("Expected boolean: " + std::string(name));
        return UnboxValue<bool>(runtime_, runtime_.Call(token, "get_Value"));
    }

    std::string RequiredString(std::string_view name) {
        auto value = OptionalString(name);
        if (!value || value->empty()) {
            throw std::runtime_error("Missing required string field: " + std::string(name));
        }
        return *value;
    }

    std::optional<std::int64_t> OptionalInt64(std::string_view name) {
        auto* token = GetToken(name);
        if (token == nullptr || Kind(token) == KindValue("Null")) return std::nullopt;
        if (Kind(token) != KindValue("Integer")) {
            throw std::runtime_error("Expected integer for field: " + std::string(name));
        }
        const auto text = runtime_.ReadString(scope_.Hold(runtime_.Call(token, "ToString")));
        std::int64_t value = 0;
        const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value);
        if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size()) {
            throw std::runtime_error("Invalid integer for field: " + std::string(name));
        }
        return value;
    }

    std::optional<std::uint64_t> OptionalUInt64(std::string_view name) {
        auto* token = GetToken(name);
        if (token == nullptr || Kind(token) == KindValue("Null")) return std::nullopt;
        if (Kind(token) != KindValue("Integer")) {
            throw std::runtime_error("Expected unsigned integer for field: " + std::string(name));
        }
        const auto text = runtime_.ReadString(scope_.Hold(runtime_.Call(token, "ToString")));
        std::uint64_t value = 0;
        const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value);
        if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size()) {
            throw std::runtime_error("Invalid unsigned integer for field: " + std::string(name));
        }
        return value;
    }

    std::optional<double> OptionalDouble(std::string_view name) {
        auto* token = GetToken(name);
        if (token == nullptr || Kind(token) == KindValue("Null")) return std::nullopt;
        const auto kind = Kind(token);
        if (kind != KindValue("Integer") && kind != KindValue("Float")) {
            throw std::runtime_error("Expected number for field: " + std::string(name));
        }
        std::array<void*, 1> args{token};
        auto* boxed = scope_.Hold(
            runtime_.Call(nullptr, runtime_.FindBoundMethod(native::MethodId::JsonNumber), args));
        const double value = UnboxValue<double>(runtime_, boxed);
        if (!std::isfinite(value)) {
            throw std::runtime_error("Non-finite number for field: " + std::string(name));
        }
        return value;
    }

private:
    il2cpp::Object* GetToken(std::string_view name) {
        std::array<void*, 1> args{scope_.Hold(runtime_.NewString(name))};
        return runtime_.Call(root_, "GetValue", args);
    }

    std::int32_t KindValue(std::string_view name) {
        auto* type = runtime_.FindClass("Newtonsoft.Json.Linq", "JTokenType", "Newtonsoft.Json");
        return runtime_.GetStaticField<std::int32_t>(type, name);
    }

    std::int32_t Kind(il2cpp::Object* token) {
        return UnboxValue<std::int32_t>(runtime_, runtime_.Call(token, "get_Type"));
    }

    il2cpp::Runtime& runtime_;
    RootScope scope_;
    il2cpp::Object* root_ = nullptr;
};

struct CommandFailure : std::runtime_error {
    std::string code;
    CommandFailure(std::string code_value, std::string message)
        : std::runtime_error(std::move(message)), code(std::move(code_value)) {}
};

std::int32_t PendingOpsCount(il2cpp::Runtime& runtime, il2cpp::Object* controller) {
    if (controller == nullptr) return 0;
    auto* op_queue = runtime.GetField<il2cpp::Object*>(controller, "m_playerOpQueue");
    if (op_queue == nullptr) return 0;
    auto* queue = runtime.GetField<il2cpp::Object*>(op_queue, "m_queue");
    if (queue == nullptr) return 0;
    return UnboxValue<std::int32_t>(runtime, runtime.Call(queue, "get_Count"));
}

bool ControllerPlaying(il2cpp::Runtime& runtime, il2cpp::Object* controller) {
    return controller != nullptr && UnboxValue<bool>(runtime, runtime.Call(controller, "get_isPlaying"));
}

std::string SerializeDiagnosticsSummary(const BattleDiagnostics::SummaryData& summary) {
    return "{\"current_bgm\":" + QuoteJson(summary.current_bgm) +
           ",\"bgm_switch_count\":" + std::to_string(summary.bgm_switch_count) +
           ",\"log_error_count\":" + std::to_string(summary.log_error_count) +
           ",\"log_exception_count\":" + std::to_string(summary.log_exception_count) +
           ",\"resource_failure_count\":" + std::to_string(summary.resource_failure_count) +
           ",\"dropped_count\":" + std::to_string(summary.dropped_count) +
           ",\"latest_sequence\":" + std::to_string(summary.latest_sequence) + "}";
}

}  // namespace

struct BattleDevChannel::Impl {
    bool commands_enabled = false;
    bool diagnostics_enabled = false;
    HANDLE pipe = INVALID_HANDLE_VALUE;
    bool connected = false;
    bool announced = false;
    bool answered = false;
    ULONGLONG connected_ms = 0;

    using Receipt = control_receipt::Receipt;
    using Frame = control_receipt::Frame;
    control_receipt::Journal journal;
    Receipt* active = nullptr;  // only on Unity's main thread during dispatch
    struct Deployment {
        std::string id;
        std::uint32_t card;
        int direction, row, col;
    };
    std::optional<Deployment> deployment;
    struct SpawnBreak { std::string id, enemy; };
    std::optional<SpawnBreak> spawn_break;
    std::string step_id;
    bool hold_after_error = false;

    void Sync(std::uint64_t session) {
        if (!journal.Sync(session)) return;
        active = nullptr;
        deployment.reset();
        spawn_break.reset();
        step_id.clear();
        hold_after_error = false;
        ClearStep();
    }

    static std::string Number(Frame f) { return f ? std::to_string(*f) : "null"; }
    static std::string ReceiptJson(const Receipt& r) {
        return "{\"request_id\":" + QuoteJson(r.id) + ",\"operation\":" + QuoteJson(r.operation) +
            ",\"session\":" + std::to_string(r.session) + ",\"status\":" + QuoteJson(r.status) +
            ",\"reason\":" + QuoteJson(r.reason) + ",\"accepted_frame\":" + Number(r.accepted) +
            ",\"consumed_frame\":" + Number(r.consumed) + ",\"effect_frame\":" + Number(r.effect) +
            ",\"trigger_frame\":" + Number(r.trigger) + ",\"paused_frame\":" + Number(r.paused) +
            ",\"unit_uid\":" + Number(r.unit) + ",\"actual_frame\":" + Number(r.actual) + "}";
    }

    void MarkCall() {
        if (active) active->Update("unknown", "original_call_outcome_unknown");
    }
    void Accepted(Frame frame, int pending) {
        if (!active) return;
        active->accepted = frame;
        if (!active->consumed && active->status != "applied" && active->status != "rejected") {
            active->Update(pending > 0 ? "queued" : "accepted", pending > 0 ?
                "awaiting_original_queue_consumption" : "original_accepted_effect_unobserved");
        }
    }

    bool step_active = false;
    std::uint64_t step_session = 0;
    std::optional<std::uint32_t> step_target_frame;
    std::optional<float> step_target_time;

    ~Impl() {
        if (pipe != INVALID_HANDLE_VALUE) CloseHandle(pipe);
    }

    bool Enabled() const noexcept { return commands_enabled || diagnostics_enabled; }

    void ClearStep() noexcept {
        step_active = false;
        step_id.clear();
        step_session = 0;
        step_target_frame.reset();
        step_target_time.reset();
    }

    std::string Header(bool ok, std::string_view cmd) const {
        return "{\"schema\":" + QuoteJson(PlayerDevChannelSchema) +
               ",\"ok\":" + (ok ? "true" : "false") +
               ",\"cmd\":" + QuoteJson(cmd) +
               ",\"pid\":" + std::to_string(GetCurrentProcessId());
    }

    std::string ErrorReply(std::string_view cmd, std::string_view error,
                           std::string_view message) const {
        return Header(false, cmd) +
               ",\"error\":" + QuoteJson(error) +
               ",\"message\":" + QuoteJson(message) + "}\n";
    }

    il2cpp::Object* RequirePlayingController(BattleStartup& battle, il2cpp::Runtime& runtime) const {
        auto* controller = battle.ObservedController();
        if (battle.State() != BattleStartupState::Running || !ControllerPlaying(runtime, controller)) {
            throw CommandFailure("battle_not_playing",
                                 "Battle is not in Running/PLAYING state");
        }
        return controller;
    }

    il2cpp::Object* FindDeckCard(il2cpp::Runtime& runtime, il2cpp::Object* controller,
                                 std::optional<std::uint32_t> card_uid,
                                 const std::optional<std::string>& char_id) const {
        auto side = PlayerSideDefault(runtime);
        std::array<void*, 1> side_args{&side};
        auto* deck = runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetSideDeck),
                                  side_args);
        if (deck == nullptr) throw CommandFailure("deck_unavailable", "Battle deck is unavailable");

        if (card_uid) {
            std::uint32_t uid = *card_uid;
            std::array<void*, 1> args{&uid};
            auto* card = runtime.Call(deck, "FindCard", args);
            if (card == nullptr) {
                throw CommandFailure("card_not_found",
                                     "No card with unique_id=" + std::to_string(uid));
            }
            return card;
        }
        if (!char_id || char_id->empty()) {
            throw CommandFailure("invalid_request", "deploy requires card_uid or char_id");
        }
        auto* cards = runtime.Call(deck, "get_cards");
        const auto len = runtime.ArrayLength(cards);
        il2cpp::Object* matched = nullptr;
        std::size_t match_count = 0;
        for (std::size_t i = 0; i < len; ++i) {
            auto* card = runtime.ArrayGetValue(cards, i);
            if (card == nullptr) continue;
            if (OptionalManagedString(runtime, runtime.Call(card, "get_key")) == *char_id) {
                matched = card;
                ++match_count;
            }
        }
        if (match_count == 0) {
            throw CommandFailure("card_not_found", "No card with char_id=" + *char_id);
        }
        if (match_count > 1) {
            throw CommandFailure("ambiguous_card",
                                 "Multiple cards share char_id=" + *char_id + "; specify card_uid");
        }
        return matched;
    }

    il2cpp::Object* FindAliveCharacter(il2cpp::Runtime& runtime, il2cpp::Object* controller,
                                       std::optional<std::uint32_t> unit_uid,
                                       const std::optional<std::string>& char_id) const {
        auto* manager = runtime.Call(controller, "get_unitManager");
        auto* collection = manager ? runtime.Call(manager, "get_characters") : nullptr;
        if (collection == nullptr) {
            throw CommandFailure("unit_not_found", "Character collection is unavailable");
        }
        auto* char_class = runtime.FindClass("Torappu.Battle", "Character");
        const auto count = UnboxValue<std::int32_t>(runtime, runtime.Call(collection, "get_count"));

        if (unit_uid) {
            for (std::int32_t i = 0; i < count; ++i) {
                std::array<void*, 1> index{&i};
                auto* unit = runtime.Call(collection, "get_Item", index);
                if (!runtime.IsInstance(unit, char_class) ||
                    !UnboxValue<bool>(runtime, runtime.Call(unit, "get_alive"))) {
                    continue;
                }
                const auto uid = UnboxValue<std::uint32_t>(
                    runtime, runtime.Call(unit, "get_instanceUid"));
                if (uid == *unit_uid) return unit;
            }
            throw CommandFailure("unit_not_found",
                                 "No alive character with instance_uid=" + std::to_string(*unit_uid));
        }

        if (!char_id || char_id->empty()) {
            throw CommandFailure("invalid_request", "Command requires unit_uid or char_id");
        }

        il2cpp::Object* matched = nullptr;
        std::size_t match_count = 0;
        for (std::int32_t i = 0; i < count; ++i) {
            std::array<void*, 1> index{&i};
            auto* unit = runtime.Call(collection, "get_Item", index);
            if (!runtime.IsInstance(unit, char_class) ||
                !UnboxValue<bool>(runtime, runtime.Call(unit, "get_alive"))) {
                continue;
            }
            if (OptionalManagedString(runtime, runtime.Call(unit, "get_id")) == *char_id) {
                matched = unit;
                ++match_count;
            }
        }
        if (match_count == 0) {
            throw CommandFailure("unit_not_found", "No alive character with id=" + *char_id);
        }
        if (match_count > 1) {
            throw CommandFailure("ambiguous_unit",
                                 "Multiple alive units share id=" + *char_id + "; specify unit_uid");
        }
        return matched;
    }

    std::string HandleState(BattleStartup& battle, il2cpp::Runtime& runtime,
                            const BattleDiagnostics& diagnostics) const {
        auto* controller = battle.ObservedController();
        const bool is_playing = ControllerPlaying(runtime, controller);
        const auto state = battle.State();

        std::string reply = Header(true, "state") +
            ",\"session\":" + std::to_string(battle.SessionNumber()) +
            ",\"state\":" + QuoteJson(PlayerStateName(state)) +
            ",\"stage_id\":" + QuoteJson(battle.Configuration().stage_id) +
            ",\"is_playing\":" + (is_playing ? "true" : "false") +
            ",\"stepping\":" + (step_active ? "true" : "false") +
            ",\"commands_enabled\":" + (commands_enabled ? "true" : "false") +
            ",\"diagnostics_enabled\":" + (diagnostics_enabled ? "true" : "false");

        if (controller != nullptr) {
            const auto frame = UnboxValue<std::uint32_t>(
                runtime, runtime.CallStatic("Torappu.Battle", "BattleController", "get_fixedFrameCnt"));
            const float elapsed = FixedAsFloat(
                runtime, runtime.CallStatic("Torappu.Battle", "BattleController", "get_userFixedPlayTime"));
            const bool paused = UnboxValue<bool>(runtime, runtime.Call(controller, "get_isPaused"));
            const auto speed_val = UnboxValue<std::int32_t>(
                runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetSpeedLevel)));
            const auto pending = PendingOpsCount(runtime, controller);

            auto side = PlayerSideDefault(runtime);
            std::array<void*, 1> side_args{&side};
            const auto cost = UnboxValue<std::int32_t>(
                runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetCost), side_args));
            const auto max_cost = UnboxValue<std::int32_t>(
                runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetMaxCost), side_args));
            const float cost_progress = FixedAsFloat(
                runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetCostTimerProgress), side_args));
            const auto life_point = UnboxValue<std::int32_t>(
                runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetLifePoint), side_args));
            const auto temp_life_point = UnboxValue<std::int32_t>(
                runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetTempLifePoint), side_args));
            const auto char_limit = UnboxValue<std::int32_t>(
                runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetNumCharacterLimit), side_args));
            const auto rem_char_cnt = UnboxValue<std::int32_t>(
                runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetRemainingCharacterCnt), side_args));
            const auto rem_enemies = UnboxValue<std::int32_t>(
                runtime, runtime.Call(controller, "get_remainingEnemiesCnt"));

            reply += ",\"frame\":" + std::to_string(frame) +
                ",\"elapsed_seconds\":" + EncodeFloat(elapsed) +
                ",\"paused\":" + (paused ? "true" : "false") +
                ",\"speed_level\":" + QuoteJson(SpeedLevelName(speed_val)) +
                ",\"pending_ops\":" + std::to_string(pending) +
                ",\"cost\":" + std::to_string(cost) +
                ",\"max_cost\":" + std::to_string(max_cost) +
                ",\"cost_timer_progress\":" + EncodeFloat(cost_progress) +
                ",\"life_point\":" + std::to_string(life_point) +
                ",\"temp_life_point\":" + std::to_string(temp_life_point) +
                ",\"character_limit\":" + std::to_string(char_limit) +
                ",\"remaining_character_cnt\":" + std::to_string(rem_char_cnt) +
                ",\"remaining_enemies\":" + std::to_string(rem_enemies);

            // 手牌
            reply += ",\"hand\":[";
            auto* deck = runtime.Call(
                controller, runtime.FindBoundMethod(native::MethodId::GetSideDeck), side_args);
            if (deck != nullptr) {
                auto* cards = runtime.Call(deck, "get_cards");
                const auto card_len = runtime.ArrayLength(cards);
                bool first = true;
                for (std::size_t i = 0; i < card_len; ++i) {
                    auto* card = runtime.ArrayGetValue(cards, i);
                    if (card == nullptr) continue;
                    const auto uid = UnboxValue<std::uint32_t>(
                        runtime, runtime.Call(card, "get_uniqueId"));
                    const auto char_id = OptionalManagedString(runtime, runtime.Call(card, "get_key"));
                    const auto card_cost = UnboxValue<std::int32_t>(
                        runtime, runtime.Call(card, "get_cost"));
                    const auto card_state = UnboxValue<std::int32_t>(
                        runtime, runtime.Call(card, "get_state"));
                    const auto rem_cnt = UnboxValue<std::int32_t>(
                        runtime, runtime.Call(card, "get_remainingCnt"));
                    const float respawn = FixedAsFloat(
                        runtime, runtime.Call(card, "get_respawnRemainingTime"));
                    const bool ready = UnboxValue<bool>(
                        runtime, runtime.Call(card, "get_readyToSpawn"));
                    const bool ready_no_cost = UnboxValue<bool>(
                        runtime, runtime.Call(card, "get_readyToSpawnWithoutCheckCost"));
                    const bool hidden = UnboxValue<bool>(
                        runtime, runtime.Call(card, "get_isHidden"));
                    std::string row = "{\"unique_id\":" + std::to_string(uid) +
                        ",\"char_id\":" + QuoteJson(char_id) +
                        ",\"cost\":" + std::to_string(card_cost) +
                        ",\"state\":" + QuoteJson(CardStateName(card_state)) +
                        ",\"remaining_cnt\":" + std::to_string(rem_cnt) +
                        ",\"respawn_remaining\":" + EncodeFloat(respawn) +
                        ",\"ready_to_spawn\":" + (ready ? "true" : "false") +
                        ",\"ready_without_cost\":" + (ready_no_cost ? "true" : "false") +
                        ",\"hidden\":" + (hidden ? "true" : "false") + "}";
                    if (reply.size() + row.size() > kResponseBufferBytes - 256) {
                        return ErrorReply("state", "response_too_large",
                                          "State response exceeded 128 KiB buffer");
                    }
                    if (!first) reply += ',';
                    first = false;
                    reply += row;
                }
            }
            reply += "]";

            auto* manager = runtime.Call(controller, "get_unitManager");

            // 场上我方单位（含装置）
            reply += ",\"characters\":[";
            if (manager != nullptr) {
                auto* chars = runtime.Call(manager, "get_characters");
                auto* char_class = runtime.FindClass("Torappu.Battle", "Character");
                const auto count = chars ? UnboxValue<std::int32_t>(
                    runtime, runtime.Call(chars, "get_count")) : 0;
                bool first = true;
                for (std::int32_t i = 0; i < count; ++i) {
                    std::array<void*, 1> idx{&i};
                    auto* unit = runtime.Call(chars, "get_Item", idx);
                    if (!runtime.IsInstance(unit, char_class) ||
                        !UnboxValue<bool>(runtime, runtime.Call(unit, "get_alive"))) {
                        continue;
                    }
                    const auto uid = UnboxValue<std::uint32_t>(
                        runtime, runtime.Call(unit, "get_instanceUid"));
                    const auto card_uid = UnboxValue<std::uint32_t>(
                        runtime, runtime.Call(unit, "get_cardUid"));
                    const auto id = OptionalManagedString(runtime, runtime.Call(unit, "get_id"));
                    const bool is_token = UnboxValue<bool>(
                        runtime, runtime.Call(unit, "get_isToken"));
                    const bool is_player_char = UnboxValue<bool>(
                        runtime, runtime.Call(unit, "get_isPlayerCharacter"));
                    const float hp = FixedAsFloat(runtime, runtime.Call(unit, "get_hp"));
                    const float max_hp = FixedAsFloat(runtime, runtime.Call(unit, "get_maxHp"));
                    const auto grid = UnboxValue<native::GridPosition>(
                        runtime, runtime.Call(unit, "get_gridPosition"));
                    const auto dir = UnboxValue<std::int32_t>(
                        runtime, runtime.Call(unit, "get_direction"));
                    const bool withdrawable = UnboxValue<bool>(
                        runtime, runtime.Call(unit, "get_manuallyWithdrawable"));

                    auto* skill = runtime.Call(unit, "get_skill");
                    std::string skill_id_json = "null";
                    std::string sp_json = "null";
                    std::string max_sp_json = "null";
                    bool skill_ready = false;
                    bool in_skill = false;
                    if (skill != nullptr) {
                        auto* skill_data = runtime.Call(unit, "get_skillData");
                        if (skill_data != nullptr) {
                            const auto sid = OptionalManagedString(
                                runtime, runtime.GetField<il2cpp::Object*>(skill_data, "skillId"));
                            if (!sid.empty()) skill_id_json = QuoteJson(sid);
                        }
                        sp_json = EncodeFloat(FixedAsFloat(runtime, runtime.Call(unit, "get_sp")));
                        max_sp_json = std::to_string(UnboxValue<std::int32_t>(
                            runtime, runtime.Call(unit, "get_maxSp")));
                        skill_ready = UnboxValue<bool>(
                            runtime, runtime.Call(skill,
                                runtime.FindBoundMethod(native::MethodId::SkillIsOpTriggerable),
                                side_args));
                        in_skill = UnboxValue<bool>(
                            runtime, runtime.Call(unit, "get_isInSkillState"));
                    }

                    std::string row = "{\"instance_uid\":" + std::to_string(uid) +
                        ",\"card_uid\":" + std::to_string(card_uid) +
                        ",\"id\":" + QuoteJson(id) +
                        ",\"is_token\":" + (is_token ? "true" : "false") +
                        ",\"is_player_character\":" + (is_player_char ? "true" : "false") +
                        ",\"hp\":" + EncodeFloat(hp) +
                        ",\"max_hp\":" + EncodeFloat(max_hp) +
                        ",\"grid_pos\":{\"row\":" + std::to_string(grid.row) +
                        ",\"col\":" + std::to_string(grid.col) + "}" +
                        ",\"direction\":" + QuoteJson(DirectionName(dir)) +
                        ",\"withdrawable\":" + (withdrawable ? "true" : "false") +
                        ",\"skill_id\":" + skill_id_json +
                        ",\"sp\":" + sp_json +
                        ",\"max_sp\":" + max_sp_json +
                        ",\"skill_ready\":" + (skill_ready ? "true" : "false") +
                        ",\"in_skill\":" + (in_skill ? "true" : "false") + "}";
                    if (reply.size() + row.size() > kResponseBufferBytes - 256) {
                        return ErrorReply("state", "response_too_large",
                                          "State response exceeded 128 KiB buffer");
                    }
                    if (!first) reply += ',';
                    first = false;
                    reply += row;
                }
            }
            reply += "]";

            // 场上敌方单位
            reply += ",\"enemies\":[";
            if (manager != nullptr) {
                auto* enemies = runtime.Call(manager, "get_enemies");
                auto* enemy_class = runtime.FindClass("Torappu.Battle", "Enemy");
                const auto count = enemies ? UnboxValue<std::int32_t>(
                    runtime, runtime.Call(enemies, "get_count")) : 0;
                bool first = true;
                for (std::int32_t i = 0; i < count; ++i) {
                    std::array<void*, 1> idx{&i};
                    auto* unit = runtime.Call(enemies, "get_Item", idx);
                    if (!runtime.IsInstance(unit, enemy_class) ||
                        !UnboxValue<bool>(runtime, runtime.Call(unit, "get_isAlive"))) {
                        continue;
                    }
                    const auto uid = UnboxValue<std::uint32_t>(
                        runtime, runtime.Call(unit, "get_instanceUid"));
                    const auto id = OptionalManagedString(runtime, runtime.Call(unit, "get_id"));
                    const float hp = FixedAsFloat(runtime, runtime.Call(unit, "get_hp"));
                    const float max_hp = FixedAsFloat(runtime, runtime.Call(unit, "get_maxHp"));
                    const auto grid = UnboxValue<native::GridPosition>(
                        runtime, runtime.Call(unit, "get_gridPosition"));
                    const auto map_pos = UnboxValue<native::Vector2>(
                        runtime, runtime.Call(unit, "get_mapPosition"));
                    const auto mode_index = UnboxValue<std::int32_t>(
                        runtime, runtime.Call(unit, "get_currentModeIndex"));
                    const bool hidden = UnboxValue<bool>(
                        runtime, runtime.Call(unit, "get_isHidden"));
                    const bool disappeared = UnboxValue<bool>(
                        runtime, runtime.Call(unit, "get_isDisappeared"));

                    std::string row = "{\"instance_uid\":" + std::to_string(uid) +
                        ",\"id\":" + QuoteJson(id) +
                        ",\"hp\":" + EncodeFloat(hp) +
                        ",\"max_hp\":" + EncodeFloat(max_hp) +
                        ",\"grid_pos\":{\"row\":" + std::to_string(grid.row) +
                        ",\"col\":" + std::to_string(grid.col) + "}" +
                        ",\"map_pos\":{\"x\":" + EncodeFloat(map_pos.x) +
                        ",\"y\":" + EncodeFloat(map_pos.y) + "}" +
                        ",\"mode_index\":" + std::to_string(mode_index) +
                        ",\"is_hidden\":" + (hidden ? "true" : "false") +
                        ",\"is_disappeared\":" + (disappeared ? "true" : "false") + "}";
                    if (reply.size() + row.size() > kResponseBufferBytes - 256) {
                        return ErrorReply("state", "response_too_large",
                                          "State response exceeded 128 KiB buffer");
                    }
                    if (!first) reply += ',';
                    first = false;
                    reply += row;
                }
            }
            reply += "]";
        } else {
            reply += ",\"frame\":null,\"elapsed_seconds\":null,\"paused\":null,"
                "\"speed_level\":null,\"pending_ops\":0,"
                "\"cost\":null,\"max_cost\":null,\"cost_timer_progress\":null,"
                "\"life_point\":null,\"temp_life_point\":null,"
                "\"character_limit\":null,\"remaining_character_cnt\":null,"
                "\"remaining_enemies\":null,"
                "\"hand\":[],\"characters\":[],\"enemies\":[]";
        }

        if (diagnostics_enabled) {
            const auto summary_json = SerializeDiagnosticsSummary(diagnostics.Summary());
            if (reply.size() + summary_json.size() + 32 > kResponseBufferBytes) {
                return ErrorReply("state", "response_too_large",
                                  "State response exceeded 128 KiB buffer");
            }
            reply += ",\"diagnostics_summary\":" + summary_json;
        } else {
            reply += ",\"diagnostics_summary\":null";
        }
        return reply + "}\n";
    }

    std::string HandleMap(BattleStartup& battle, il2cpp::Runtime& runtime) const {
        auto* controller = battle.ObservedController();
        if (controller == nullptr) {
            throw CommandFailure("battle_unavailable", "No active BattleController");
        }
        auto* map = runtime.Call(controller, "get_map");
        if (map == nullptr) {
            throw CommandFailure("battle_unavailable", "Battle map is unavailable");
        }
        const auto width = UnboxValue<std::int32_t>(runtime, runtime.Call(map, "get_width"));
        const auto height = UnboxValue<std::int32_t>(runtime, runtime.Call(map, "get_height"));
        const auto* get_tile = runtime.FindBoundMethod(native::MethodId::GetMapTile);

        std::string reply = Header(true, "map") +
            ",\"session\":" + std::to_string(battle.SessionNumber()) +
            ",\"width\":" + std::to_string(width) +
            ",\"height\":" + std::to_string(height) +
            ",\"tiles\":[";

        bool first = true;
        for (std::int32_t row = 0; row < height; ++row) {
            for (std::int32_t col = 0; col < width; ++col) {
                std::array<void*, 2> args{&row, &col};
                auto* tile = runtime.Call(map, get_tile, args);
                if (tile == nullptr) continue;
                const auto tile_key = OptionalManagedString(runtime, runtime.Call(tile, "get_tileKey"));
                const auto buildable = UnboxValue<std::int32_t>(
                    runtime, runtime.Call(tile, "get_buildableType"));
                const auto passable = UnboxValue<std::int32_t>(
                    runtime, runtime.Call(tile, "get_passableMask"));
                const bool is_hidden = UnboxValue<bool>(
                    runtime, runtime.Call(tile, "get_isHidden"));
                const bool is_start = UnboxValue<bool>(
                    runtime, runtime.Call(tile, "get_isStartPosTile"));
                const bool is_end = UnboxValue<bool>(
                    runtime, runtime.Call(tile, "get_isEndPosTile"));
                auto* occupant = runtime.Call(tile, "GetCharacter");
                std::string occupied_json = "null";
                if (occupant != nullptr) {
                    const auto uid = UnboxValue<std::uint32_t>(
                        runtime, runtime.Call(occupant, "get_instanceUid"));
                    occupied_json = std::to_string(uid);
                }

                std::string item = "{\"row\":" + std::to_string(row) +
                    ",\"col\":" + std::to_string(col) +
                    ",\"tile_key\":" + QuoteJson(tile_key) +
                    ",\"buildable_type\":" + QuoteJson(BuildableTypeName(buildable)) +
                    ",\"passable_mask\":" + QuoteJson(PassableMaskName(passable)) +
                    ",\"is_hidden\":" + (is_hidden ? "true" : "false") +
                    ",\"is_start\":" + (is_start ? "true" : "false") +
                    ",\"is_end\":" + (is_end ? "true" : "false") +
                    ",\"occupied_uid\":" + occupied_json + "}";
                if (reply.size() + item.size() > kResponseBufferBytes - 64) {
                    return ErrorReply("map", "response_too_large",
                                      "Map response exceeded 128 KiB buffer");
                }
                if (!first) reply += ',';
                first = false;
                reply += item;
            }
        }
        return reply + "]}\n";
    }

    std::string HandleDiagnostics(const BattleDiagnostics& diagnostics, std::uint64_t after) const {
        if (!diagnostics_enabled) {
            throw CommandFailure("diagnostics_disabled",
                                 "Diagnostics channel requires --enable-diagnostics");
        }
        const auto current_summary = diagnostics.Summary();
        if (after > current_summary.latest_sequence) {
            throw CommandFailure("invalid_cursor", "Requested cursor exceeds latest sequence");
        }
        const auto page = diagnostics.ReadPage(after, 32);

        std::string head = Header(true, "diagnostics") +
            ",\"summary\":" + SerializeDiagnosticsSummary(page.summary) +
            ",\"oldest_sequence\":" + std::to_string(page.oldest_sequence) +
            ",\"latest_sequence\":" + std::to_string(page.latest_sequence) +
            ",\"gap\":" + (page.gap ? "true" : "false");

        std::string bgm_json = ",\"bgm_history\":[";
        for (std::size_t i = 0; i < page.bgm_history.size(); ++i) {
            const auto& entry = page.bgm_history[i];
            std::string item = "{\"session\":" + std::to_string(entry.session) +
                ",\"frame\":" + (entry.frame ? std::to_string(*entry.frame) : "null") +
                ",\"bank_name\":" + QuoteJson(entry.bank_name) +
                ",\"use_max_time\":" + (entry.use_max_time ? "true" : "false") +
                ",\"max_time\":" + EncodeFloat(entry.max_time) + "}";
            if (head.size() + bgm_json.size() + item.size() > kResponseBufferBytes - 512) {
                break;
            }
            if (i > 0) bgm_json += ',';
            bgm_json += item;
        }
        bgm_json += "]";

        // 逐条按 sequence 升序填充 logs 与 resource_failures，保证 128 KiB 余量且绝不截断或跳序。
        std::string logs_json;
        std::string res_json;
        bool first_log = true;
        bool first_res = true;
        std::size_t li = 0;
        std::size_t ri = 0;
        std::uint64_t effective_cursor = after;
        bool buffer_stopped = false;
        constexpr std::size_t kTailReserve = 128;

        while (li < page.logs.size() || ri < page.resource_failures.size()) {
            const bool take_log = ri >= page.resource_failures.size() ||
                (li < page.logs.size() && page.logs[li].sequence < page.resource_failures[ri].sequence);
            if (take_log) {
                const auto& entry = page.logs[li];
                std::string row = "{\"sequence\":" + std::to_string(entry.sequence) +
                    ",\"session\":" + std::to_string(entry.session) +
                    ",\"frame\":" + (entry.frame ? std::to_string(*entry.frame) : "null") +
                    ",\"type\":" + std::to_string(entry.type) +
                    ",\"level\":" + QuoteJson(entry.level) +
                    ",\"message\":" + QuoteJson(entry.message) +
                    ",\"stack\":" + QuoteJson(entry.stack) + "}";
                const std::size_t projected = head.size() + bgm_json.size() + logs_json.size() +
                    res_json.size() + row.size() + 64 + kTailReserve;
                if (projected > kResponseBufferBytes) {
                    buffer_stopped = true;
                    break;
                }
                if (!first_log) logs_json += ',';
                first_log = false;
                logs_json += row;
                effective_cursor = entry.sequence;
                ++li;
            } else {
                const auto& entry = page.resource_failures[ri];
                std::string row = "{\"sequence\":" + std::to_string(entry.sequence) +
                    ",\"session\":" + std::to_string(entry.session) +
                    ",\"frame\":" + (entry.frame ? std::to_string(*entry.frame) : "null") +
                    ",\"path\":" + QuoteJson(entry.path) +
                    ",\"source\":" + QuoteJson(entry.source) + "}";
                const std::size_t projected = head.size() + bgm_json.size() + logs_json.size() +
                    res_json.size() + row.size() + 64 + kTailReserve;
                if (projected > kResponseBufferBytes) {
                    buffer_stopped = true;
                    break;
                }
                if (!first_res) res_json += ',';
                first_res = false;
                res_json += row;
                effective_cursor = entry.sequence;
                ++ri;
            }
        }

        const bool has_more = page.has_more || buffer_stopped;
        return head + bgm_json +
            ",\"logs\":[" + logs_json + "]" +
            ",\"resource_failures\":[" + res_json + "]" +
            ",\"next_cursor\":" + std::to_string(effective_cursor) +
            ",\"has_more\":" + (has_more ? "true" : "false") + "}\n";
    }

    std::string HandlePause(BattleStartup& battle, il2cpp::Runtime& runtime, bool paused) {
        auto* controller = RequirePlayingController(battle, runtime);
        if (auto* r = journal.Find(step_id)) r->Update("rejected", "step_cancelled");
        ClearStep();
        if (spawn_break) {
            if (auto* r = journal.Find(spawn_break->id)) r->Update("rejected", "breakpoint_cancelled");
            spawn_break.reset();
        }
        const auto frame = BattleInspection::FrameNumber(runtime);
        MarkCall();
        SetControllerPaused(runtime, controller, paused);
        const bool observed = UnboxValue<bool>(runtime, runtime.Call(controller, "get_isPaused"));
        if (!paused) {
            // The caller explicitly released this gate. Do not consume unrelated pause keys.
            battle.ReleaseControlGate();
            if (!observed) hold_after_error = false;
        }
        if (active) {
            active->accepted = frame;
            active->Update(observed == paused ? "applied" : "accepted", observed == paused ?
                "pause_state_observed" : "other_pause_key_active");
            if (observed == paused) active->effect = BattleInspection::FrameNumber(runtime);
        }
        return Header(true, paused ? "pause" : "resume") +
            ",\"paused\":" + (observed ? "true" : "false") + "}\n";
    }

    std::string HandleSpeed(BattleStartup& battle, il2cpp::Runtime& runtime,
                            std::string_view level) {
        auto* controller = RequirePlayingController(battle, runtime);
        auto* speed_type = runtime.FindClass("Torappu.Battle", "SpeedLevel");
        std::int32_t speed_val = 0;
        if (level == "standard") {
            speed_val = runtime.GetStaticField<std::int32_t>(speed_type, "STANDARD");
        } else if (level == "fast") {
            speed_val = runtime.GetStaticField<std::int32_t>(speed_type, "FAST");
        } else {
            throw CommandFailure("invalid_request", "speed level must be 'standard' or 'fast'");
        }
        std::array<void*, 1> args{&speed_val};
        MarkCall();
        runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::SetSpeedLevel), args);
        if (active) {
            active->accepted = BattleInspection::FrameNumber(runtime);
            const auto observed = UnboxValue<std::int32_t>(runtime, runtime.Call(controller,
                runtime.FindBoundMethod(native::MethodId::GetSpeedLevel)));
            if (observed == speed_val) {
                active->effect = active->accepted;
                active->Update("applied", "speed_observed");
            } else active->Update("accepted", "speed_not_observed");
        }
        return Header(true, "speed") + ",\"speed_level\":" + QuoteJson(level) + "}\n";
    }

    std::string HandleStep(BattleStartup& battle, il2cpp::Runtime& runtime,
                           std::optional<std::int64_t> frames,
                           std::optional<double> seconds, std::optional<std::uint64_t> absolute) {
        if (int(frames.has_value()) + int(seconds.has_value()) + int(absolute.has_value()) != 1) {
            throw CommandFailure("invalid_request",
                                 "step requires exactly one of frames, seconds or to_frame");
        }
        auto* controller = RequirePlayingController(battle, runtime);
        const auto current_frame = UnboxValue<std::uint32_t>(
            runtime, runtime.CallStatic("Torappu.Battle", "BattleController", "get_fixedFrameCnt"));
        const float current_time = FixedAsFloat(
            runtime, runtime.CallStatic("Torappu.Battle", "BattleController", "get_userFixedPlayTime"));

        if (step_active || spawn_break) throw CommandFailure("control_busy", "A frame stop is already armed");
        if (absolute && *absolute > (std::numeric_limits<std::uint32_t>::max)()) {
            throw CommandFailure("invalid_request", "Absolute frame exceeds uint32 range");
        }
        if (active) active->actual = current_frame;
        if (absolute && *absolute < current_frame) throw CommandFailure("past_frame", "Cannot move backwards");
        ClearStep();
        if (absolute) {
            step_target_frame = static_cast<std::uint32_t>(*absolute);
        } else if (frames) {
            if (*frames < 1 || *frames > 18000) {
                throw CommandFailure("invalid_request", "step frames must be within 1..18000");
            }
            step_target_frame = control_receipt::ForwardFrame(current_frame, *frames);
            if (!step_target_frame) throw CommandFailure("invalid_request", "Frame addition would overflow");
        } else {
            if (*seconds < 0.03 || *seconds > 600.0) {
                throw CommandFailure("invalid_request", "step seconds must be within 0.03..600.0");
            }
            step_target_time = current_time + static_cast<float>(*seconds);
        }
        const bool here = step_target_frame && *step_target_frame == current_frame;
        step_session = battle.SessionNumber();
        MarkCall();
        SetControllerPaused(runtime, controller, here);
        if (!here) battle.ReleaseControlGate();
        step_active = !here;
        if (active) {
            active->accepted = current_frame;
            if (here && UnboxValue<bool>(runtime, runtime.Call(controller, "get_isPaused"))) {
                active->effect = current_frame;
                active->paused = current_frame;
                active->Update("applied", "already_at_frame");
            } else if (here) {
                hold_after_error = true;
                active->Update("unknown", "pause_not_confirmed");
            } else {
                active->Update("accepted", "step_armed");
                step_id = active->id;
            }
        }
        std::string reply = Header(true, "step") +
            ",\"stepping\":" + (step_active ? "true" : "false") + ",\"start_frame\":" + std::to_string(current_frame) +
            ",\"start_seconds\":" + EncodeFloat(current_time);
        if (step_target_frame) {
            reply += ",\"target_frame\":" + std::to_string(*step_target_frame);
        } else {
            reply += ",\"target_frame\":null";
        }
        if (step_target_time) {
            reply += ",\"target_seconds\":" + EncodeFloat(*step_target_time);
        } else {
            reply += ",\"target_seconds\":null";
        }
        return reply + "}\n";
    }

    std::string HandleDeploy(BattleStartup& battle, il2cpp::Runtime& runtime,
                             std::optional<std::uint32_t> card_uid,
                             const std::optional<std::string>& char_id,
                             std::int32_t row, std::int32_t col,
                             std::string_view direction_str, bool while_paused) {
        auto* controller = RequirePlayingController(battle, runtime);
        if (PendingOpsCount(runtime, controller) != 0) {
            throw CommandFailure("pending_operation_exists",
                                 "An un-drained player operation is already queued");
        }
        if (UnboxValue<bool>(runtime, runtime.Call(controller, "get_isAutoReplayOn"))) {
            throw CommandFailure("auto_replay_active",
                                 "Cannot deploy while auto replay is active");
        }
        const auto dir = ParseDirection(runtime, direction_str);
        if (!dir) {
            throw CommandFailure("invalid_request",
                                 "direction must be one of up, right, down, left");
        }
        auto* card = FindDeckCard(runtime, controller, card_uid, char_id);
        const auto actual_uid = UnboxValue<std::uint32_t>(
            runtime, runtime.Call(card, "get_uniqueId"));
        const auto actual_char = OptionalManagedString(runtime, runtime.Call(card, "get_key"));

        if (!UnboxValue<bool>(runtime, runtime.Call(card, "get_readyToSpawn"))) {
            if (UnboxValue<bool>(runtime, runtime.Call(card, "get_readyToSpawnWithoutCheckCost"))) {
                throw CommandFailure("insufficient_cost",
                                     "Not enough deployment cost for " + actual_char);
            }
            throw CommandFailure("card_not_ready",
                                 "Card is not ready to spawn: " + actual_char);
        }

        auto* map = runtime.Call(controller, "get_map");
        if (map == nullptr) throw CommandFailure("battle_unavailable", "Battle map is unavailable");
        const auto width = UnboxValue<std::int32_t>(runtime, runtime.Call(map, "get_width"));
        const auto height = UnboxValue<std::int32_t>(runtime, runtime.Call(map, "get_height"));
        if (row < 0 || row >= height || col < 0 || col >= width) {
            throw CommandFailure("invalid_tile",
                                 "Tile (" + std::to_string(row) + ", " + std::to_string(col) + ") is out of bounds");
        }
        std::array<void*, 2> tile_args{&row, &col};
        auto* tile = runtime.Call(map, runtime.FindBoundMethod(native::MethodId::GetMapTile), tile_args);
        if (tile == nullptr) {
            throw CommandFailure("invalid_tile",
                                 "Tile (" + std::to_string(row) + ", " + std::to_string(col) + ") does not exist");
        }
        bool check_host = true;
        bool manual = true;
        bool ignore_advanced = false;
        std::array<void*, 4> check_args{tile, &check_host, &manual, &ignore_advanced};
        if (!UnboxValue<bool>(runtime,
                runtime.Call(card, runtime.FindBoundMethod(native::MethodId::CardCheckBuildable), check_args))) {
            throw CommandFailure("tile_not_buildable",
                                 "Tile (" + std::to_string(row) + ", " + std::to_string(col) +
                                     ") is not buildable for " + actual_char);
        }

        const bool paused = UnboxValue<bool>(runtime, runtime.Call(controller, "get_isPaused"));
        if (while_paused && !paused) throw CommandFailure("battle_not_paused", "Paused deployment requires a paused battle");
        auto* op_queue = runtime.GetField<il2cpp::Object*>(controller, "m_playerOpQueue");
        if (!op_queue || !runtime.GetField<il2cpp::Object*>(op_queue, "m_queue")) {
            throw CommandFailure("queue_unavailable", "No operation queue evidence");
        }
        const auto accepted_frame = BattleInspection::FrameNumber(runtime);
        auto side = PlayerSideDefault(runtime);
        std::array<void*, 1> side_args{&side};
        auto cost = [&]() { return UnboxValue<std::int32_t>(runtime,
            runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::GetCost), side_args)); };
        const auto before_cost = while_paused ? cost() : 0;
        const auto card_cost = while_paused ? UnboxValue<std::int32_t>(runtime, runtime.Call(card, "get_cost")) : 0;
        std::optional<ImmediateDeployment> immediate;
        if (while_paused) {
            immediate.emplace(runtime, op_queue);
            if (immediate->Blocked()) throw CommandFailure("pending_operation_exists", "Queued operation must be consumed first");
        }
        auto uid_arg = actual_uid;
        auto dir_arg = *dir;
        std::array<void*, 3> spawn_args{&uid_arg, &dir_arg, tile};
        if (deployment) {
            throw CommandFailure("pending_operation_exists", "Previous deployment receipt is not settled");
        }
        if (active) deployment = Deployment{active->id, actual_uid, *dir, row, col};
        MarkCall();
        const bool queued = UnboxValue<bool>(
            runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::PlayerOpSpawn), spawn_args));
        immediate.reset();
        if (!queued) {
            deployment.reset();
            if (active) active->Update("rejected", "operation_rejected");
            throw CommandFailure("operation_rejected",
                                 "PlayerOp_Spawn rejected deployment of " + actual_char);
        }
        const auto pending = PendingOpsCount(runtime, controller);
        Accepted(accepted_frame, pending);
        if (while_paused) {
            const auto effect = BattleInspection::FrameNumber(runtime);
            if (!active || !active->consumed || *active->consumed != accepted_frame ||
                    effect != accepted_frame || !UnboxValue<bool>(runtime, runtime.Call(controller, "get_isPaused")) ||
                    pending != 0 || !battle.DeploymentObserved(actual_uid, row, col, *dir) ||
                    before_cost - cost() != card_cost) {
                if (active) { active->effect.reset(); active->Update("unknown", "paused_deployment_not_confirmed"); }
                deployment.reset();
                throw CommandFailure("action_outcome_unknown", "Do not retry: synchronous deployment evidence incomplete");
            }
            active->effect = effect;
            active->Update("applied", "paused_deployment_confirmed");
        }
        return Header(true, "deploy") +
            ",\"queued\":" + (pending > 0 ? "true" : "false") + ",\"pending_ops\":" + std::to_string(pending) +
            ",\"card_uid\":" + std::to_string(actual_uid) +
            ",\"char_id\":" + QuoteJson(actual_char) +
            ",\"row\":" + std::to_string(row) +
            ",\"col\":" + std::to_string(col) +
            ",\"direction\":" + QuoteJson(DirectionName(*dir)) + "}\n";
    }

    std::string HandleSkill(BattleStartup& battle, il2cpp::Runtime& runtime,
                            std::optional<std::uint32_t> unit_uid,
                            const std::optional<std::string>& char_id,
                            const std::string& extra) {
        auto* controller = RequirePlayingController(battle, runtime);
        if (UnboxValue<bool>(runtime, runtime.Call(controller, "get_isAutoReplayOn"))) {
            throw CommandFailure("auto_replay_active",
                                 "Cannot trigger skill while auto replay is active");
        }
        auto* unit = FindAliveCharacter(runtime, controller, unit_uid, char_id);
        const auto actual_uid = UnboxValue<std::uint32_t>(
            runtime, runtime.Call(unit, "get_instanceUid"));
        const auto actual_id = OptionalManagedString(runtime, runtime.Call(unit, "get_id"));

        auto* skill = runtime.Call(unit, "get_skill");
        if (skill == nullptr) {
            throw CommandFailure("skill_unavailable",
                                 "Unit " + actual_id + " has no active skill");
        }
        auto side = PlayerSideDefault(runtime);
        std::array<void*, 1> side_args{&side};
        if (!UnboxValue<bool>(runtime,
                runtime.Call(skill, runtime.FindBoundMethod(native::MethodId::SkillIsOpTriggerable), side_args))) {
            throw CommandFailure("skill_not_ready",
                                 "Skill is not triggerable for " + actual_id);
        }

        std::string skill_id;
        if (auto* data = runtime.Call(unit, "get_skillData")) {
            skill_id = OptionalManagedString(runtime, runtime.GetField<il2cpp::Object*>(data, "skillId"));
        }
        const auto sp = EncodeFloat(FixedAsFloat(runtime, runtime.Call(unit, "get_sp")));
        const auto frame = BattleInspection::FrameNumber(runtime);
        if (PendingOpsCount(runtime, controller) != 0) throw CommandFailure("pending_operation_exists", "Queue is not empty");
        RootScope scope(runtime);
        auto* extra_obj = scope.Hold(runtime.NewString(extra));
        std::array<void*, 2> trig_args{unit, extra_obj};
        MarkCall();
        const bool queued = UnboxValue<bool>(
            runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::PlayerOpTrigSkill), trig_args));
        if (!queued) {
            if (active) active->Update("rejected", "operation_rejected");
            throw CommandFailure("operation_rejected",
                                 "PlayerOp_TrigSkill rejected for " + actual_id);
        }
        const auto pending = PendingOpsCount(runtime, controller);
        Accepted(frame, pending);
        return Header(true, "skill") +
            ",\"skill_id\":" + (skill_id.empty() ? "null" : QuoteJson(skill_id)) + ",\"sp\":" + sp +
            ",\"skill_ready\":true,\"activation_frame\":null,\"target_uid\":null,\"duration_seconds\":null" +
            ",\"queued\":" + (pending > 0 ? "true" : "false") + ",\"pending_ops\":" + std::to_string(pending) +
            ",\"instance_uid\":" + std::to_string(actual_uid) +
            ",\"char_id\":" + QuoteJson(actual_id) + "}\n";
    }

    std::string HandleWithdraw(BattleStartup& battle, il2cpp::Runtime& runtime,
                               std::optional<std::uint32_t> unit_uid,
                               const std::optional<std::string>& char_id) {
        auto* controller = RequirePlayingController(battle, runtime);
        if (UnboxValue<bool>(runtime, runtime.Call(controller, "get_isAutoReplayOn"))) {
            throw CommandFailure("auto_replay_active",
                                 "Cannot withdraw while auto replay is active");
        }
        auto* unit = FindAliveCharacter(runtime, controller, unit_uid, char_id);
        const auto actual_uid = UnboxValue<std::uint32_t>(
            runtime, runtime.Call(unit, "get_instanceUid"));
        const auto actual_id = OptionalManagedString(runtime, runtime.Call(unit, "get_id"));

        if (!UnboxValue<bool>(runtime, runtime.Call(unit, "get_manuallyWithdrawable"))) {
            throw CommandFailure("not_withdrawable",
                                 "Unit " + actual_id + " is not manually withdrawable");
        }
        if (PendingOpsCount(runtime, controller) != 0) throw CommandFailure("pending_operation_exists", "Queue is not empty");
        const auto frame = BattleInspection::FrameNumber(runtime);
        std::array<void*, 1> args{unit};
        MarkCall();
        const bool queued = UnboxValue<bool>(
            runtime, runtime.Call(controller, runtime.FindBoundMethod(native::MethodId::PlayerOpWithdraw), args));
        if (!queued) {
            if (active) active->Update("rejected", "operation_rejected");
            throw CommandFailure("operation_rejected",
                                 "PlayerOp_Withdraw rejected for " + actual_id);
        }
        const auto pending = PendingOpsCount(runtime, controller);
        Accepted(frame, pending);
        return Header(true, "withdraw") +
            ",\"queued\":" + (pending > 0 ? "true" : "false") + ",\"pending_ops\":" + std::to_string(pending) +
            ",\"instance_uid\":" + std::to_string(actual_uid) +
            ",\"char_id\":" + QuoteJson(actual_id) + "}\n";
    }

    std::string Dispatch(const std::string& cmd_name, RequestJson& req, BattleStartup& battle,
                         il2cpp::Runtime& runtime, const BattleDiagnostics& diagnostics) {
        if (cmd_name == "state") {
            return HandleState(battle, runtime, diagnostics);
        }
        if (cmd_name == "map") {
            return HandleMap(battle, runtime);
        }
        if (cmd_name == "diagnostics") {
            const auto after = req.OptionalUInt64("after").value_or(0);
            return HandleDiagnostics(diagnostics, after);
        }

        if (!commands_enabled) {
            throw CommandFailure("commands_disabled",
                                 "Write commands require --enable-battle-commands");
        }

        if (battle.ControlGateFailed()) {
            throw CommandFailure("first_frame_gate_failed", "First-frame evidence failed; end the current battle before retrying");
        }
        if (battle.AxisOwnsBattleInputs()) {
            throw CommandFailure("axis_owns_inputs", "The active axis attempt owns battle inputs");
        }
        if (cmd_name == "breakpoint") {
            const auto kind = req.RequiredString("kind");
            if (kind != "enemy_spawn") {
                throw CommandFailure("event_evidence_unavailable", "No confirmed leak settlement or character death event source for this profile");
            }
            const auto enemy = req.RequiredString("enemy_id");
            auto* controller = RequirePlayingController(battle, runtime);
            if (!active) throw CommandFailure("request_id_required", "A breakpoint needs a receipt");
            if (step_active || spawn_break) throw CommandFailure("control_busy", "A frame stop is already armed");
            if (enemy.size() > 256) throw CommandFailure("invalid_request", "Enemy ID too long");
            const auto frame = BattleInspection::FrameNumber(runtime);
            MarkCall();
            spawn_break = SpawnBreak{active->id, enemy};
            SetControllerPaused(runtime, controller, false);
            battle.ReleaseControlGate();
            active->accepted = frame;
            active->Update("accepted", "awaiting_confirmed_enemy_spawn");
            return Header(true, cmd_name) + ",\"armed\":true}\n";
        }
        if (cmd_name == "pause") {
            return HandlePause(battle, runtime, true);
        }
        if (cmd_name == "resume") {
            return HandlePause(battle, runtime, false);
        }
        if (cmd_name == "speed") {
            const auto level = req.RequiredString("level");
            return HandleSpeed(battle, runtime, level);
        }
        if (cmd_name == "step") {
            return HandleStep(battle, runtime, req.OptionalInt64("frames"),
                              req.OptionalDouble("seconds"), req.OptionalUInt64("to_frame"));
        }
        if (cmd_name == "deploy") {
            std::optional<std::uint32_t> card_uid;
            if (auto val = req.OptionalUInt64("card_uid")) {
                if (*val > (std::numeric_limits<std::uint32_t>::max)()) {
                    throw CommandFailure("invalid_request", "card_uid out of uint32 range");
                }
                card_uid = static_cast<std::uint32_t>(*val);
            }
            auto char_id = req.OptionalString("char_id");
            const auto row = req.OptionalInt64("row");
            const auto col = req.OptionalInt64("col");
            const auto dir = req.RequiredString("direction");
            if (!row || !col ||
                *row < (std::numeric_limits<std::int32_t>::min)() ||
                *row > (std::numeric_limits<std::int32_t>::max)() ||
                *col < (std::numeric_limits<std::int32_t>::min)() ||
                *col > (std::numeric_limits<std::int32_t>::max)()) {
                throw CommandFailure("invalid_request", "deploy requires integer row and col");
            }
            return HandleDeploy(battle, runtime, card_uid, char_id,
                                static_cast<std::int32_t>(*row),
                                static_cast<std::int32_t>(*col), dir, req.OptionalFlag("while_paused"));
        }
        if (cmd_name == "skill") {
            if (req.OptionalFlag("while_paused")) throw CommandFailure("paused_action_unsupported",
                "Immediate skill is not verified; no operation was queued");
            std::optional<std::uint32_t> unit_uid;
            if (auto val = req.OptionalUInt64("unit_uid")) {
                if (*val > (std::numeric_limits<std::uint32_t>::max)()) {
                    throw CommandFailure("invalid_request", "unit_uid out of uint32 range");
                }
                unit_uid = static_cast<std::uint32_t>(*val);
            }
            auto char_id = req.OptionalString("char_id");
            auto extra = req.OptionalString("extra").value_or(std::string{});
            return HandleSkill(battle, runtime, unit_uid, char_id, extra);
        }
        if (cmd_name == "withdraw") {
            if (req.OptionalFlag("while_paused")) throw CommandFailure("paused_action_unsupported",
                "Immediate withdraw is not verified; no operation was queued");
            std::optional<std::uint32_t> unit_uid;
            if (auto val = req.OptionalUInt64("unit_uid")) {
                if (*val > (std::numeric_limits<std::uint32_t>::max)()) {
                    throw CommandFailure("invalid_request", "unit_uid out of uint32 range");
                }
                unit_uid = static_cast<std::uint32_t>(*val);
            }
            auto char_id = req.OptionalString("char_id");
            return HandleWithdraw(battle, runtime, unit_uid, char_id);
        }
        throw CommandFailure("invalid_command", "Unknown command: " + cmd_name);
    }

    std::string Execute(std::string_view raw, BattleStartup& battle, il2cpp::Runtime& runtime,
                        const BattleDiagnostics& diagnostics) {
        Sync(battle.SessionNumber());
        active = nullptr;
        std::string cmd_name, result;
        try {
            if (!raw.empty() && raw.back() == '\n') raw.remove_suffix(1);
            if (!raw.empty() && raw.back() == '\r') raw.remove_suffix(1);
            if (raw.empty()) {
                return ErrorReply("", "invalid_request", "Empty request");
            }
            RequestJson req(runtime, raw);
            cmd_name = req.RequiredString("cmd");

            if (cmd_name == "capabilities") {
                return Header(true, cmd_name) + ",\"session\":" + std::to_string(journal.session) +
                    ",\"control_contract\":\"frame-evidence-v1\",\"control_enabled\":" +
                    (commands_enabled ? "true" : "false") + ",\"while_paused\":[\"deploy\"],\"breakpoints\":[\"enemy_spawn\"]}\n";
            }
            if (cmd_name == "receipt") {
                auto id = req.RequiredString("id");
                auto* r = journal.Find(id);
                if (!r) throw CommandFailure("receipt_not_found", "Request not found in this session");
                return Header(true, cmd_name) + ",\"receipt\":" + ReceiptJson(*r) + "}\n";
            }
            if (auto id = req.OptionalString("request_id")) {
                if (!control_receipt::ValidId(*id)) throw CommandFailure("invalid_request_id", "Expected 32 lowercase hexadecimal digits");
                if (auto* old = journal.Find(*id)) {
                    // A retry may inspect this receipt, but must never re-execute the action.
                    return Header(false, cmd_name) + ",\"error\":\"duplicate_request\",\"message\":\"Query receipt instead of retrying\",\"receipt\":" + ReceiptJson(*old) + "}\n";
                }
                if (journal.rows.size() >= control_receipt::Journal::Limit) {
                    throw CommandFailure("receipt_capacity_reached", "This session's control command budget is exhausted");
                }
                if (auto expected = req.OptionalUInt64("session"); expected && *expected != journal.session) {
                    throw CommandFailure("stale_session", "The target session has changed; no action was taken");
                }
                auto& row = journal.rows[*id];
                row.id = *id; row.session = journal.session; row.operation = cmd_name;
                active = &row;
            }
            result = Dispatch(cmd_name, req, battle, runtime, diagnostics);
        } catch (const CommandFailure& err) {
            if (active && active->status == "rejected") active->reason = err.code;
            result = ErrorReply(cmd_name, err.code, err.what());
        } catch (const std::exception& err) {
            if (active && active->status == "rejected") active->reason = "invalid_request";
            result = ErrorReply(cmd_name, active && active->status == "unknown" ? "action_outcome_unknown" : "invalid_request", err.what());
        }
        if (active) {
            result.resize(result.size() - 2);
            result += ",\"receipt\":" + ReceiptJson(*active) + "}\n";
            active = nullptr;
        }
        return result;
    }

    void Disconnect() {
        DisconnectNamedPipe(pipe);
        connected = false;
        answered = false;
    }

    void Tick(BattleStartup& battle, il2cpp::Runtime& runtime,
              const BattleDiagnostics& diagnostics, HANDLE log) {
        if (!Enabled()) return;

        Sync(battle.SessionNumber());
        if ((step_active || spawn_break) && battle.State() != BattleStartupState::Running) {
            auto where = battle.ObservedController();
            if (auto* r = journal.Find(step_id)) {
                if (where) r->actual = BattleInspection::FrameNumber(runtime);
                r->Update("rejected", "battle_terminated_before_frame");
            }
            if (spawn_break) {
                if (auto* r = journal.Find(spawn_break->id)) r->Update("rejected", "battle_terminated_before_pause");
                spawn_break.reset();
            }
            ClearStep();
        }
        if (deployment) {
            if (battle.State() != BattleStartupState::Running) {
                if (auto* r = journal.Find(deployment->id)) r->Update("unknown", "battle_ended_consumption_unobserved");
                deployment.reset();
            } else if (auto* c = battle.ObservedController(); c && PendingOpsCount(runtime, c) == 0) {
                if (auto* r = journal.Find(deployment->id)) r->Update("unknown", "queue_drained_consumption_unobserved");
                deployment.reset();
            }
        }

        if (pipe == INVALID_HANDLE_VALUE) {
            const auto name = L"\\\\.\\pipe\\ArkRogueDev." + std::to_wstring(GetCurrentProcessId());
            pipe = CreateNamedPipeW(
                name.c_str(),
                PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE,
                PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_NOWAIT | PIPE_REJECT_REMOTE_CLIENTS,
                1, kResponseBufferBytes, kRequestBufferBytes, 0, nullptr);
            if (pipe == INVALID_HANDLE_VALUE) {
                throw std::runtime_error("Cannot create Player dev pipe: " + std::to_string(GetLastError()));
            }
        }
        battle.ControlChannelAvailable(commands_enabled, diagnostics_enabled);
        if (!announced) {
            PlayerLog(log, "dev_channel=local_pipe pid=" + std::to_string(GetCurrentProcessId()) +
                " commands=" + (commands_enabled ? "1" : "0") +
                " diagnostics=" + (diagnostics_enabled ? "1" : "0"));
            announced = true;
        }
        if (!connected) {
            if (!ConnectNamedPipe(pipe, nullptr)) {
                const auto error = GetLastError();
                if (error == ERROR_PIPE_LISTENING) return;
                if (error == ERROR_NO_DATA) { Disconnect(); return; }
                if (error != ERROR_PIPE_CONNECTED) {
                    throw std::runtime_error("Player dev pipe connect failed: " + std::to_string(error));
                }
            }
            connected = true;
            answered = false;
            connected_ms = GetTickCount64();
        }
        std::array<char, kRequestBufferBytes> buffer{};
        DWORD count = 0;
        if (!ReadFile(pipe, buffer.data(), static_cast<DWORD>(buffer.size()), &count, nullptr)) {
            const auto error = GetLastError();
            if (error == ERROR_NO_DATA && GetTickCount64() - connected_ms < kIdleDisconnectMs) return;
            if (error == ERROR_MORE_DATA) {
                const auto reply = ErrorReply("", "request_too_large", "Request exceeded 16 KiB");
                DWORD written = 0;
                WriteFile(pipe, reply.data(), static_cast<DWORD>(reply.size()), &written, nullptr);
                Disconnect();
                return;
            }
            if (error == ERROR_NO_DATA || error == ERROR_BROKEN_PIPE) {
                Disconnect();
                return;
            }
            throw std::runtime_error("Player dev pipe read failed: " + std::to_string(error));
        }
        if (answered) {
            Disconnect();
            return;
        }
        auto reply = Execute({buffer.data(), count}, battle, runtime, diagnostics);
        if (reply.size() > kResponseBufferBytes) {
            reply = ErrorReply("", "response_too_large", "Response exceeded 128 KiB");
        }
        DWORD written = 0;
        if (!WriteFile(pipe, reply.data(), static_cast<DWORD>(reply.size()), &written, nullptr) ||
            written != reply.size()) {
            const auto error = GetLastError();
            Disconnect();
            if (error != ERROR_BROKEN_PIPE && error != ERROR_NO_DATA) {
                throw std::runtime_error("Player dev pipe reply failed: " + std::to_string(error));
            }
        } else {
            answered = true;
            connected_ms = GetTickCount64();
        }
    }

    void SpawnCompleted(BattleStartup& battle, il2cpp::Runtime& runtime, il2cpp::Object* controller,
                        std::uint32_t uid, int direction, bool spawned, std::uint32_t consumed) {
        if (!deployment || journal.session != battle.SessionNumber() || controller != battle.ObservedController() ||
                deployment->card != uid || deployment->direction != direction) return;
        auto* receipt = journal.Find(deployment->id);
        if (receipt) {
            receipt->consumed = consumed;
            if (spawned && battle.DeploymentObserved(uid, deployment->row, deployment->col, direction)) {
                receipt->effect = BattleInspection::FrameNumber(runtime);
                receipt->Update("applied", "original_queued_deployment_observed");
            } else if (!spawned) receipt->Update("rejected", "original_deployment_refused");
            else receipt->Update("unknown", "deployment_effect_unconfirmed");
        }
        deployment.reset();
    }

    void EnemyBorn(std::uint64_t session, std::string_view id, std::uint32_t uid, std::uint32_t frame) {
        if (!spawn_break || session != journal.session || id != spawn_break->enemy) return;
        if (auto* r = journal.Find(spawn_break->id); r && !r->trigger) {
            r->trigger = frame;
            r->unit = uid;
        }
    }

    void StopEvidenceMissing() {
        hold_after_error = true;
        if (auto* r = journal.Find(step_id)) r->Update("unknown", "stop_evidence_unavailable");
        if (spawn_break) {
            if (auto* r = journal.Find(spawn_break->id)) r->Update("unknown", "stop_evidence_unavailable");
            spawn_break.reset();
        }
        ClearStep();
    }
    void ResolveStop(BattleStartup& battle, il2cpp::Runtime& runtime, il2cpp::Object* controller, bool before) {
        if (!commands_enabled || (!step_active && !spawn_break) || !controller ||
                controller != battle.ObservedController() || journal.session != battle.SessionNumber()) return;
        if (!ControllerPlaying(runtime, controller)) {
            if (auto* r = journal.Find(step_id)) {
                r->actual = BattleInspection::FrameNumber(runtime);
                r->Update("rejected", "battle_terminated_before_frame");
            }
            if (spawn_break) {
                if (auto* r = journal.Find(spawn_break->id)) r->Update("rejected", "battle_terminated_before_pause");
                spawn_break.reset();
            }
            ClearStep();
            return;
        }
        if (spawn_break) {
            auto* r = journal.Find(spawn_break->id);
            if (!r || !r->trigger) return;
            SetControllerPaused(runtime, controller, true);
            if (UnboxValue<bool>(runtime, runtime.Call(controller, "get_isPaused"))) {
                r->paused = BattleInspection::FrameNumber(runtime);
                r->actual = r->paused;
                r->effect = r->paused;
                r->Update("applied", *r->paused == *r->trigger ? "paused_on_spawn_frame" : "paused_after_spawn_frame");
            } else { hold_after_error = true; r->Update("unknown", "pause_not_confirmed"); }
            spawn_break.reset();
            return;
        }
        if (before) return;
        const auto current_frame = UnboxValue<std::uint32_t>(
            runtime, runtime.CallStatic("Torappu.Battle", "BattleController", "get_fixedFrameCnt"));
        const float current_time = FixedAsFloat(
            runtime, runtime.CallStatic("Torappu.Battle", "BattleController", "get_userFixedPlayTime"));
        const bool reached_frame = step_target_frame && current_frame >= *step_target_frame;
        const bool reached_time = step_target_time && current_time >= *step_target_time;
        if (reached_frame || reached_time) {
            SetControllerPaused(runtime, controller, true);
            if (auto* r = journal.Find(step_id)) {
                if (UnboxValue<bool>(runtime, runtime.Call(controller, "get_isPaused"))) {
                    r->paused = BattleInspection::FrameNumber(runtime);
                    r->actual = r->paused;
                    const bool exact = !step_target_frame || control_receipt::ReachedExact(step_target_frame, r->paused);
                    if (exact) r->effect = r->paused;
                    r->Update(exact ? "applied" : "unknown", exact ? "target_reached" : "target_frame_overshot");
                } else { hold_after_error = true; r->Update("unknown", "pause_not_confirmed"); }
            }
            ClearStep();
        }
    }
};

BattleDevChannel::BattleDevChannel() : impl_(std::make_unique<Impl>()) {}
BattleDevChannel::~BattleDevChannel() = default;

void BattleDevChannel::Configure(bool enable_commands, bool enable_diagnostics) {
    impl_->commands_enabled = enable_commands;
    impl_->diagnostics_enabled = enable_diagnostics;
}

bool BattleDevChannel::Enabled() const noexcept { return impl_->Enabled(); }
bool BattleDevChannel::CommandsEnabled() const noexcept { return impl_->commands_enabled; }
bool BattleDevChannel::DiagnosticsEnabled() const noexcept { return impl_->diagnostics_enabled; }

void BattleDevChannel::Tick(BattleStartup& battle, il2cpp::Runtime& runtime,
                            const BattleDiagnostics& diagnostics, HANDLE log) {
    impl_->Tick(battle, runtime, diagnostics, log);
}

void BattleDevChannel::OnBattleFixedUpdate(BattleStartup& battle, il2cpp::Runtime& runtime, il2cpp::Object* controller) {
    try { impl_->ResolveStop(battle, runtime, controller, false); }
    catch (...) { impl_->StopEvidenceMissing(); }
}

bool BattleDevChannel::BeforeFixedUpdate(BattleStartup& battle, il2cpp::Runtime& runtime, il2cpp::Object* controller) {
    try { impl_->ResolveStop(battle, runtime, controller, true); }
    catch (...) { impl_->StopEvidenceMissing(); }
    return !impl_->hold_after_error || battle.State() != BattleStartupState::Running ||
        impl_->journal.session != battle.SessionNumber() || controller != battle.ObservedController();
}

void BattleDevChannel::EnemyBorn(std::uint64_t session, std::string_view id, std::uint32_t uid, std::uint32_t frame) noexcept {
    impl_->EnemyBorn(session, id, uid, frame);
}

bool BattleDevChannel::WatchingDeployment() const noexcept { return impl_->deployment.has_value(); }

void BattleDevChannel::SpawnCompleted(BattleStartup& battle, il2cpp::Runtime& runtime, il2cpp::Object* controller,
                                     std::uint32_t uid, int direction, bool spawned, std::uint32_t consumed) noexcept {
    try { impl_->SpawnCompleted(battle, runtime, controller, uid, direction, spawned, consumed); }
    catch (...) {
        if (impl_->deployment) {
            if (auto* r = impl_->journal.Find(impl_->deployment->id)) r->Update("unknown", "deployment_effect_unconfirmed");
            impl_->deployment.reset();
        }
    }
}

}  // namespace ark
