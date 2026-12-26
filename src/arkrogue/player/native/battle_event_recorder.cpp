#include "battle_event_recorder.h"
#include "configuration.h"
#include "native_bindings.h"

#include <array>
#include <cmath>
#include <fstream>
#include <stdexcept>

namespace ark {
namespace {
using il2cpp::Object;
using il2cpp::Runtime;
using native::MethodId;

void Append(std::string& rows, const std::string& item) {
    if (!rows.empty()) rows += ',';
    rows += item;
}

std::string Number(float value) {
    return std::isfinite(value) ? std::to_string(value) : "null";
}

std::string OptionalInt(std::optional<std::int32_t> value) {
    return value ? std::to_string(*value) : "null";
}

std::string OptionalUint(std::optional<unsigned> value) {
    return value ? std::to_string(*value) : "null";
}

std::string Identity(unsigned uid, std::string_view id) {
    return ",\"instance_uid\":" + std::to_string(uid) + ",\"id\":" + QuoteJson(id);
}

std::string Identity(Runtime& runtime, Object* unit) {
    return Identity(BattleInspection::UnitIdentity(runtime, unit), runtime.ReadString(runtime.Call(unit, "get_id")));
}

BattleCombatStats::Key CombatKey(Runtime& runtime, Object* unit) {
    const int side = *static_cast<const int*>(runtime.Unbox(runtime.Call(unit, "get_side")));
    return {side == 1, BattleInspection::UnitIdentity(runtime, unit)};
}

int DefaultSide(Runtime& runtime) {
    auto* type = runtime.FindClass("Torappu", "PlayerSide", "Torappu.Common");
    return runtime.GetStaticField<int>(type, "DEFAULT");
}

std::string UnitKind(Runtime& runtime, Object* unit) {
    auto* data = runtime.Call(unit, "get_data");
    if (!data) return "unknown";
    switch (runtime.GetField<int>(data, "profession")) {
    case 256: return "trap";
    case 128: return "token";
    default: return runtime.GetField<bool>(data, "isToken") ? "token" : "operator";
    }
}

void ReadLife(Runtime& runtime, Object* controller, std::optional<int>& cached_side,
              std::optional<std::int32_t>& life,
              std::optional<std::int32_t>& temp) noexcept {
    if (!controller) return;
    try {
        if (!cached_side) cached_side = DefaultSide(runtime);
        int side = *cached_side;
        std::array<void*, 1> args{&side};
        if (auto* value = runtime.Call(controller, runtime.FindBoundMethod(MethodId::GetLifePoint), args)) {
            life = *static_cast<const std::int32_t*>(runtime.Unbox(value));
        }
    } catch (...) {}
    try {
        if (!cached_side) cached_side = DefaultSide(runtime);
        int side = *cached_side;
        std::array<void*, 1> args{&side};
        if (auto* value = runtime.Call(controller, runtime.FindBoundMethod(MethodId::GetTempLifePoint), args)) {
            temp = *static_cast<const std::int32_t*>(runtime.Unbox(value));
        }
    } catch (...) {}
}

unsigned SafeFrame(Runtime& runtime, unsigned fallback) noexcept {
    try {
        return BattleInspection::FrameNumber(runtime);
    } catch (...) {
        return fallback;
    }
}
}  // namespace

std::string BattleEventRecorder::RecorderDiagnostics::Json() const {
    std::string first_json = "null";
    if (first_error.present) {
        first_json = "{\"frame\":" + std::to_string(first_error.frame) +
            ",\"callback\":" + QuoteJson(first_error.callback) +
            ",\"unit_uid\":" + OptionalUint(first_error.unit_uid) +
            ",\"unit_id\":" + (first_error.unit_id.empty() ? "null" : QuoteJson(first_error.unit_id)) +
            ",\"field\":" + (first_error.field.empty() ? "null" : QuoteJson(first_error.field)) +
            ",\"message\":" + QuoteJson(first_error.message) + "}";
    }
    std::string skipped_json = "{";
    for (const auto& [name, count] : skipped_callbacks) {
        if (skipped_json.size() > 1) skipped_json += ',';
        skipped_json += QuoteJson(name) + ":" + std::to_string(count);
    }
    skipped_json += "}";
    std::string truncated_json = "[";
    for (const auto& item : truncated_sections) {
        if (truncated_json.size() > 1) truncated_json += ',';
        truncated_json += QuoteJson(item);
    }
    truncated_json += "]";
    return "{\"first_error\":" + first_json +
        ",\"error_count\":" + std::to_string(error_count) +
        ",\"skipped_callbacks\":" + skipped_json +
        ",\"last_tick_frame\":" + OptionalUint(last_tick_frame) +
        ",\"last_snapshot_frame\":" + OptionalUint(last_snapshot_frame) +
        ",\"terminal_present\":" + (terminal_present ? "true" : "false") +
        ",\"truncated_sections\":" + truncated_json + "}";
}

std::string BattleEventRecorder::TerminalSummary::Json() const {
    if (!captured) return "null";
    return "{\"frame\":" + std::to_string(frame) +
        ",\"outcome\":" + QuoteJson(outcome.empty() ? "user_ended" : outcome) +
        ",\"life_point\":" + OptionalInt(life_point) +
        ",\"temp_life_point\":" + OptionalInt(temp_life_point) +
        ",\"max_life_point\":" + OptionalInt(max_life_point) +
        ",\"remaining_enemies\":" + OptionalInt(remaining_enemies) +
        ",\"snapshot_captured\":" + (snapshot_captured ? "true" : "false") + "}";
}

void BattleEventRecorder::RecordError(unsigned frame, std::string_view callback,
                                      std::optional<std::uint32_t> unit_uid,
                                      std::string_view unit_id, std::string_view field,
                                      std::string_view message) noexcept {
    try {
        ++diagnostics_.error_count;
        ++diagnostics_.skipped_callbacks[std::string(callback)];
        if (!diagnostics_.first_error.present) {
            diagnostics_.first_error.present = true;
            diagnostics_.first_error.frame = frame;
            diagnostics_.first_error.callback = std::string(callback);
            diagnostics_.first_error.unit_uid = unit_uid;
            diagnostics_.first_error.unit_id = std::string(unit_id);
            diagnostics_.first_error.field = std::string(field);
            diagnostics_.first_error.message = std::string(message);
        }
        if (error_.empty()) {
            error_ = std::string(callback) +
                (field.empty() ? "" : "." + std::string(field)) +
                (unit_id.empty() ? "" : " [" + std::string(unit_id) + "]") +
                ": " + std::string(message);
        }
    } catch (...) {}
}

BattleStateView::FieldDiagnostics BattleEventRecorder::MakeViewDiagnostics(unsigned frame) {
    BattleStateView::FieldDiagnostics diag;
    diag.on_error = [this, frame](std::string_view callback, std::optional<std::uint32_t> unit_uid,
                                  std::string_view unit_id, std::string_view field,
                                  std::string_view message) {
        RecordError(frame, callback, unit_uid, unit_id, field, message);
    };
    return diag;
}

void BattleEventRecorder::FlushLifeDelta(Runtime& runtime, Object* controller, const BattleInspection& inspection, unsigned frame) noexcept {
    std::optional<std::int32_t> life, temp;
    ReadLife(runtime, controller, default_side_, life, temp);
    if (!life && !temp) return;
    const bool initialized = last_life_point_.has_value() || last_temp_life_point_.has_value();
    const std::int32_t before_life = last_life_point_.value_or(life.value_or(0));
    const std::int32_t before_temp = last_temp_life_point_.value_or(temp.value_or(0));
    const std::int32_t after_life = life.value_or(before_life);
    const std::int32_t after_temp = temp.value_or(before_temp);
    if (initialized && (after_life != before_life || after_temp != before_temp)) {
        std::string exited_json = "[";
        for (auto it = exited_by_frame_.begin(); it != exited_by_frame_.end(); ) {
            if (it->first > frame) { ++it; continue; }
            for (const auto& [uid, id] : it->second) {
                if (exited_json.size() > 1) exited_json += ',';
                exited_json += "{\"frame\":" + std::to_string(it->first) + Identity(uid, id) + "}";
            }
            it = exited_by_frame_.erase(it);
        }
        exited_json += "]";
        const std::string fields = ",\"before_life\":" + std::to_string(before_life) +
            ",\"after_life\":" + std::to_string(after_life) +
            ",\"before_temp\":" + std::to_string(before_temp) +
            ",\"after_temp\":" + std::to_string(after_temp) +
            ",\"delta_life\":" + std::to_string(after_life - before_life) +
            ",\"delta_temp\":" + std::to_string(after_temp - before_temp) +
            ",\"same_frame_exited_enemies\":" + exited_json;
        Event(frame, "life_point_changed", fields);
        if (after_life < before_life || after_temp < before_temp) {
            try {
                auto diag = MakeViewDiagnostics(frame);
                Snapshot(frame, "life_lost", BattleStateView(runtime, controller, inspection).SnapshotJson(&diag));
            } catch (const std::exception& error) {
                RecordError(frame, "FlushLifeDelta", std::nullopt, "", "snapshot", error.what());
            }
        }
    } else {
        for (auto it = exited_by_frame_.begin(); it != exited_by_frame_.end(); ) {
            if (it->first < frame) it = exited_by_frame_.erase(it);
            else ++it;
        }
    }
    if (life) last_life_point_ = *life;
    if (temp) last_temp_life_point_ = *temp;
}

double BattleEventRecorder::Hp(Runtime& runtime, Object* unit) {
    auto* type = runtime.GetObjectClass(unit);
    if (type != hp_type_) {
        hp_field_ = runtime.ResolveField(type, "m_hp", false, sizeof(std::int64_t));
        hp_type_ = type;
    }
    // Torappu.FP 低 32 位为小数，屏障变化不计入生命值。
    return std::ldexp(static_cast<double>(runtime.GetFieldDirect<std::int64_t>(unit, hp_field_)), -32);
}

std::optional<BattleEventRecorder::Settlement> BattleEventRecorder::BeforeModifier(
        Runtime& runtime, Object* target, void* modifier) noexcept {
    if (!active_ || interval_ || terminal_) return {};
    try {
        auto property = [&](MethodId getter) {
            return *static_cast<const int*>(runtime.Unbox(runtime.ReadValueProperty(modifier, getter)));
        };
        if (property(MethodId::ModifierTarget) != 0) return {};
        auto identify = [&](Object* unit) {
            if (!unit) {
                combat_.Register({false, 0}, "environment_or_unknown");
                return BattleCombatStats::Key{false, 0};
            }
            const auto key = CombatKey(runtime, unit);
            if (!combat_.Has(key)) combat_.Register(key, runtime.ReadString(runtime.Call(unit, "get_id")));
            return key;
        };
        // 原版可能在 FixedUpdate 内推进帧号，首次结算时再取值。
        if (!in_tick_ || !modifier_frame_) modifier_frame_ = BattleInspection::FrameNumber(runtime);
        return Settlement{identify(runtime.ReadValueProperty(modifier, MethodId::ModifierSource)),
            identify(target), property(MethodId::ModifierDamage), Hp(runtime, target), *modifier_frame_};
    } catch (const std::exception& error) {
        if (combat_error_.empty()) combat_error_ = error.what();
        RecordError(SafeFrame(runtime, LastFrame()), "BeforeModifier", std::nullopt, "", "", error.what());
        return {};
    }
}

void BattleEventRecorder::AfterModifier(Runtime& runtime, Object* target, const Settlement& before) noexcept {
    try {
        const double hp = Hp(runtime, target);
        combat_.Record(before.frame, before.source, before.target, before.type, hp - before.hp, hp <= 0);
    } catch (const std::exception& error) {
        if (combat_error_.empty()) combat_error_ = error.what();
        RecordError(before.frame, "AfterModifier", before.target.second, "", "", error.what());
    }
}

void BattleEventRecorder::HpZero(Runtime& runtime, Object* unit) noexcept {
    if (!active_ || interval_ || terminal_) return;
    try {
        combat_.Finish(CombatKey(runtime, unit));
    } catch (const std::exception& error) {
        if (combat_error_.empty()) combat_error_ = error.what();
        RecordError(SafeFrame(runtime, LastFrame()), "HpZero", std::nullopt, "", "", error.what());
    }
}

void BattleEventRecorder::Reset(unsigned interval) {
    *this = BattleEventRecorder{};
    interval_ = interval;
    active_ = interval > 0;
    SyncFastFlags();
}

void BattleEventRecorder::Attack(Runtime& runtime, Object* unit, bool cast, Object* target) noexcept {
    if (!attack_trace_fast_) return;
    try {
        const auto frame = BattleInspection::FrameNumber(runtime);
        if (!trace_.InWindow(frame)) return;
        const auto id = runtime.ReadString(runtime.Call(unit, "get_id"));
        if (!trace_.filter.unit_ids.contains(id)) return;
        trace_.Record(frame, BattleInspection::UnitIdentity(runtime, unit), id, cast,
            target ? std::optional<unsigned>(BattleInspection::UnitIdentity(runtime, target)) : std::nullopt,
            target ? runtime.ReadString(runtime.Call(target, "get_id")) : "");
        if (trace_.Truncated()) {
            diagnostics_.truncated_sections.push_back("attack_trace");
            SyncFastFlags();
        }
    } catch (const std::exception& error) {
        RecordError(LastFrame(), "Attack", std::nullopt, "", "attack_trace", error.what());
    }
}

void BattleEventRecorder::ResetForLua(const LuaTrace& filter) {
    *this = BattleEventRecorder{};
    trace_.filter = filter;
    active_ = true;
    SyncFastFlags();
}

void BattleEventRecorder::Event(unsigned frame, std::string_view kind, const std::string& fields) {
    Append(events_, "{\"frame\":" + std::to_string(frame) + ",\"kind\":" + QuoteJson(kind) + fields + "}");
}

void BattleEventRecorder::Snapshot(unsigned frame, std::string_view tag, const std::string& state) {
    Append(snapshots_, "{\"frame\":" + std::to_string(frame) + ",\"tag\":" + QuoteJson(tag) +
           ",\"state\":" + state + "}");
    if (!diagnostics_.last_snapshot_frame || frame > *diagnostics_.last_snapshot_frame) {
        diagnostics_.last_snapshot_frame = frame;
    }
    if (tag == "terminal") {
        diagnostics_.terminal_present = true;
        terminal_summary_.snapshot_captured = true;
    }
}

void BattleEventRecorder::Tile(Runtime& runtime, Object* tile) noexcept {
    if (!active_ || terminal_) return;
    try {
        Event(BattleInspection::FrameNumber(runtime), "device_triggered",
              Identity(BattleInspection::UnitIdentity(runtime, tile), runtime.ReadString(runtime.Call(tile, "get_tileKey"))));
    } catch (const std::exception& error) {
        RecordError(SafeFrame(runtime, LastFrame()), "Tile", std::nullopt, "", "", error.what());
    }
}

void BattleEventRecorder::Wave(Runtime& runtime, int wave) noexcept {
    if (!active_ || terminal_) return;
    try {
        Event(BattleInspection::FrameNumber(runtime), "wave_started", ",\"wave\":" + std::to_string(wave));
    } catch (const std::exception& error) {
        RecordError(SafeFrame(runtime, LastFrame()), "Wave", std::nullopt, "", "", error.what());
    }
}

void BattleEventRecorder::Enemy(Runtime& runtime, Object* controller, const BattleInspection&,
                                Object* enemy, bool exiting) noexcept {
    if (!active_ || terminal_) return;
    std::optional<std::uint32_t> uid;
    std::string id;
    unsigned frame = LastFrame();
    try {
        frame = BattleInspection::FrameNumber(runtime);
        uid = BattleInspection::UnitIdentity(runtime, enemy);
        id = runtime.ReadString(runtime.Call(enemy, "get_id"));
        auto fields = Identity(*uid, id);
        if (exiting) {
            if (!exited_.insert(*uid).second) return;
            std::optional<std::int32_t> life_before, temp_before;
            ReadLife(runtime, controller, default_side_, life_before, temp_before);
            exited_by_frame_[frame].emplace_back(*uid, id);
            try {
                auto* hp = runtime.Call(runtime.Call(enemy, "get_hp"), "AsFloat");
                const auto hp_val = hp ? Number(*static_cast<const float*>(runtime.Unbox(hp))) : "null";
                fields += ",\"source\":\"exit_hook\",\"hp\":" + hp_val;
            } catch (const std::exception& error) {
                fields += ",\"source\":\"exit_hook\",\"hp\":null";
                RecordError(frame, "Enemy", uid, id, "hp", error.what());
            }
            if (life_before) fields += ",\"life_point_before\":" + std::to_string(*life_before);
            if (temp_before) fields += ",\"temp_life_point_before\":" + std::to_string(*temp_before);
            Append(leaked_, "{\"frame\":" + std::to_string(frame) + fields + "}");
        }
        Event(frame, exiting ? "enemy_leaked" : "enemy_spawned", fields);
    } catch (const std::exception& error) {
        RecordError(frame, "Enemy", uid, id, "", error.what());
    }
}

void BattleEventRecorder::Character(Runtime& runtime, Object* controller, const BattleInspection& inspection,
                                    Object* unit, std::string_view event, int reason) noexcept {
    if (!active_ || terminal_) return;
    std::optional<std::uint32_t> uid;
    std::string id;
    unsigned frame = LastFrame();
    try {
        frame = BattleInspection::FrameNumber(runtime);
        uid = BattleInspection::UnitIdentity(runtime, unit);
        id = runtime.ReadString(runtime.Call(unit, "get_id"));
        auto fields = Identity(*uid, id);
        if (event == "unit_deployed") {
            try {
                if (auto* boxed = runtime.Call(unit, "get_gridPosition")) {
                    const auto grid = *static_cast<const native::GridPosition*>(runtime.Unbox(boxed));
                    fields += ",\"row\":" + std::to_string(grid.row) + ",\"col\":" + std::to_string(grid.col);
                }
            } catch (const std::exception& error) {
                RecordError(frame, "Character", uid, id, "gridPosition", error.what());
            }
        }
        bool is_operator = false;
        try {
            const auto kind = UnitKind(runtime, unit);
            is_operator = kind == "operator";
            fields += ",\"unit_kind\":" + QuoteJson(kind);
            const auto card_uid = *static_cast<const std::uint32_t*>(runtime.Unbox(runtime.Call(unit, "get_cardUid")));
            fields += ",\"card_uid\":" + std::to_string(card_uid);
            if (event == "unit_deployed" && card_uid != 0) {
                card_uid_to_uid_[card_uid] = *uid;
            }
            if (kind == "token" || kind == "trap") {
                const auto host = *static_cast<const std::uint32_t*>(runtime.Unbox(runtime.Call(unit, "get_tokenOrHostUid")));
                if (host != 0 && host != card_uid) {
                    fields += ",\"owner_card_uid\":" + std::to_string(host);
                    auto it = card_uid_to_uid_.find(host);
                    if (it != card_uid_to_uid_.end() && it->second != *uid) {
                        fields += ",\"owner_uid\":" + std::to_string(it->second);
                    }
                }
            }
        } catch (const std::exception& error) {
            RecordError(frame, "Character", uid, id, "meta", error.what());
        }
        if (!interval_ && (event == "skill_started" || event == "skill_ended" || event == "finish")) {
            const auto key = CombatKey(runtime, unit);
            combat_.Register(key, id);
            combat_.Skill(key, frame, event == "skill_started");
        }
        if (event == "finish") {
            // Entity.FinishReason distinguishes HP loss and falls from withdrawal or replacement.
            fields += ",\"finish_reason\":" + std::to_string(reason);
            switch (reason) {
            case 2: case 3: case 8:
                event = "unit_died";
                Append(died_, "{\"frame\":" + std::to_string(frame) + fields + "}");
                if (!is_operator) break;
                try {
                    auto diag = MakeViewDiagnostics(frame);
                    Snapshot(frame, event, BattleStateView(runtime, controller, inspection).SnapshotJson(&diag));
                } catch (const std::exception& error) {
                    RecordError(frame, "Character", uid, id, "snapshot", error.what());
                }
                break;
            case 4: event = "unit_withdrawn"; break;
            default: event = "unit_removed"; break;
            }
        }
        Event(frame, event, fields);
        if (event == "skill_started") {
            try {
                if (runtime.IsInstance(unit, runtime.FindClass("Torappu.Battle", "Trap"))) {
                    Event(frame, "device_triggered", fields);
                }
            } catch (const std::exception& error) {
                RecordError(frame, "Character", uid, id, "trap_check", error.what());
            }
        }
    } catch (const std::exception& error) {
        RecordError(frame, "Character", uid, id, "", error.what());
    }
}

void BattleEventRecorder::Compare(unsigned frame, const Unit& unit, bool is_character,
                                  BattleStateView& view, BattleStateView::FieldDiagnostics* diag) {
    const auto old = previous_.find(BattleStateView::UnitKey(is_character, unit.uid));
    const auto* prior = old == previous_.end() ? nullptr : &old->second;
    if (!is_character && unit.finish_reason == 1 && exited_.insert(unit.uid).second) {
        exited_by_frame_[frame].emplace_back(unit.uid, unit.id);
        const auto extra = Identity(unit.uid, unit.id) + ",\"hp\":" + Number(unit.hp) +
            ",\"source\":\"finish_reason\"";
        Event(frame, "enemy_leaked", extra);
        Append(leaked_, "{\"frame\":" + std::to_string(frame) + extra + "}");
    }
    if (!is_character && prior && unit.mode_index && prior->mode_index && unit.mode_index != prior->mode_index) {
        Event(frame, "enemy_mode_changed", Identity(unit.uid, unit.id) +
              ",\"previous_mode_index\":" + std::to_string(*prior->mode_index) +
              ",\"mode_index\":" + std::to_string(*unit.mode_index));
        try {
            Snapshot(frame, "enemy_mode_changed", view.SnapshotJson(diag));
        } catch (const std::exception& error) {
            RecordError(frame, "Compare", unit.uid, unit.id, "mode_snapshot", error.what());
        }
    }
    auto added = unit.abnormal_mask & ~(prior ? prior->abnormal_mask : 0);
    for (unsigned i = 0; added; ++i, added >>= 1) {
        if (added & 1) {
            auto flag = BattleStateView::kAbnormalFlags[i].first;
            Event(frame, "abnormal_applied", Identity(unit.uid, unit.id) + ",\"flag\":" + QuoteJson(flag));
        }
    }
}

void BattleEventRecorder::AfterTick(Runtime& runtime, Object* controller, const BattleInspection& inspection,
                                    std::optional<unsigned> known_frame) noexcept {
    if (!active_ || terminal_) return;
    unsigned frame = LastFrame();
    try {
        frame = known_frame.value_or(0);
        if (!known_frame) frame = BattleInspection::FrameNumber(runtime);
        if (frame_ == frame) return;
        frame_ = frame;
        diagnostics_.last_tick_frame = frame;
        auto diag = MakeViewDiagnostics(frame);
        BattleStateView view(runtime, controller, inspection);
        current_.clear();
        std::string positions;
        const bool sample_pos = interval_ > 0 && frame % interval_ == 0;
        auto batch = view.EventUnitsAll(sample_pos, &diag, &unit_meta_);
        const auto process_group = [&](bool is_character, std::vector<Unit>& units) {
            for (auto& unit : units) {
                if (!interval_) {
                    try {
                        combat_.Register({unit.friendly, unit.uid}, unit.id);
                    } catch (const std::exception& error) {
                        if (combat_error_.empty()) combat_error_ = error.what();
                        RecordError(frame, "AfterTick", unit.uid, unit.id, "combat_register", error.what());
                    }
                }
                Compare(frame, unit, is_character, view, &diag);
                if (!is_character && sample_pos) {
                    Append(positions, "{\"world_x\":" + Number(unit.world_x) + ",\"world_y\":" + Number(unit.world_y) +
                           ",\"row\":" + std::to_string(unit.row) + ",\"col\":" + std::to_string(unit.col) +
                           Identity(unit.uid, unit.id) + "}");
                }
                current_.emplace(BattleStateView::UnitKey(is_character, unit.uid),
                                 EventUnitState{unit.mode_index, unit.abnormal_mask});
            }
        };
        process_group(true, batch.characters);
        process_group(false, batch.enemies);
        previous_.swap(current_);
        FlushLifeDelta(runtime, controller, inspection, frame);
        if (sample_pos) {
            Append(samples_, "{\"frame\":" + std::to_string(frame) + ",\"enemies\":[" + positions + "]}");
        }
    } catch (const std::exception& error) {
        RecordError(frame, "AfterTick", std::nullopt, "", "", error.what());
    }
}

void BattleEventRecorder::CaptureTerminalSummary(Runtime& runtime, Object* controller,
                                                 const BattleInspection& inspection,
                                                 std::string_view outcome) noexcept {
    if (!active_) return;
    unsigned frame = LastFrame();
    if (controller) {
        frame = SafeFrame(runtime, frame);
        FlushLifeDelta(runtime, controller, inspection, frame);
    }
    if (!frame_ || frame > *frame_) frame_ = frame;
    if (!battle_end_frame_ || frame > *battle_end_frame_) battle_end_frame_ = frame;
    terminal_summary_.captured = true;
    terminal_summary_.frame = *battle_end_frame_;
    if (!outcome.empty()) terminal_summary_.outcome = std::string(outcome);
    if (!controller) return;
    ReadLife(runtime, controller, default_side_, terminal_summary_.life_point, terminal_summary_.temp_life_point);
    try {
        if (auto* value = runtime.Call(controller, "get_maxLifePoint")) {
            terminal_summary_.max_life_point = *static_cast<const std::int32_t*>(runtime.Unbox(value));
        }
    } catch (const std::exception& error) {
        RecordError(frame, "CaptureTerminalSummary", std::nullopt, "", "max_life_point", error.what());
    }
    try {
        if (auto* value = runtime.Call(controller, "get_remainingEnemiesCnt")) {
            terminal_summary_.remaining_enemies = *static_cast<const std::int32_t*>(runtime.Unbox(value));
        }
    } catch (const std::exception& error) {
        RecordError(frame, "CaptureTerminalSummary", std::nullopt, "", "remaining_enemies", error.what());
    }
}

void BattleEventRecorder::Terminal(Runtime& runtime, Object* controller, const BattleInspection& inspection,
                                   std::string_view outcome) noexcept {
    if (!active_ || terminal_) return;
    CaptureTerminalSummary(runtime, controller, inspection, outcome);
    const unsigned frame = battle_end_frame_.value_or(LastFrame());
    terminal_ = true;
    SyncFastFlags();
    try {
        auto diag = MakeViewDiagnostics(frame);
        Snapshot(frame, "terminal", BattleStateView(runtime, controller, inspection).SnapshotJson(&diag));
    } catch (const std::exception& error) {
        RecordError(frame, "Terminal", std::nullopt, "", "snapshot", error.what());
    }
}

void BattleEventRecorder::Finish(std::filesystem::path path, std::uint64_t session,
                                 std::string_view digest, std::string_view outcome) {
    if (!interval_) return;
    path.replace_extension(L".scout.json");
    auto temp = path;
    temp += L".tmp";
    if (!terminal_ && error_.empty()) error_ = "Battle ended without a terminal observation";
    try {
        std::ofstream out(temp, std::ios::binary | std::ios::trunc);
        out << "{\"schema\":\"arkrogue-scout-report-v1\",\"session\":" << session
            << ",\"pid\":" << GetCurrentProcessId() << ",\"snapshot_sha256\":" << QuoteJson(digest)
            << ",\"outcome\":" << QuoteJson(outcome) << ",\"sample_interval\":" << interval_
            << ",\"duration_frames\":" << battle_end_frame_.value_or(frame_.value_or(0))
            << ",\"error\":" << (error_.empty() ? "null" : QuoteJson(error_))
            << ",\"events\":[" << events_ << "],\"samples\":[" << samples_
            << "],\"snapshots\":[" << snapshots_ << "]}\n";
        out.close();
        if (!out) throw std::runtime_error("Cannot save scout report");
        std::filesystem::rename(temp, path);
        Reset(0);
    } catch (...) {
        std::error_code ignored;
        std::filesystem::remove(temp, ignored);
        throw;
    }
}
}  // namespace ark
