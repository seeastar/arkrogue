#pragma once

#include "battle_state_view.h"
#include "battle_combat_stats.h"
#include <cstdint>
#include <filesystem>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace ark {
class BattleEventRecorder {
public:
    struct Settlement {
        BattleCombatStats::Key source, target;
        int type;
        double hp;
        unsigned frame;
    };
    struct FirstError {
        bool present = false;
        unsigned frame = 0;
        std::string callback;
        std::optional<std::uint32_t> unit_uid;
        std::string unit_id;
        std::string field;
        std::string message;
    };
    struct RecorderDiagnostics {
        FirstError first_error;
        std::uint64_t error_count = 0;
        std::map<std::string, std::uint64_t> skipped_callbacks;
        std::optional<unsigned> last_tick_frame;
        std::optional<unsigned> last_snapshot_frame;
        bool terminal_present = false;
        std::vector<std::string> truncated_sections;
        std::string Json() const;
    };
    struct TerminalSummary {
        bool captured = false;
        unsigned frame = 0;
        std::string outcome;
        std::optional<std::int32_t> life_point;
        std::optional<std::int32_t> temp_life_point;
        std::optional<std::int32_t> max_life_point;
        std::optional<std::int32_t> remaining_enemies;
        bool snapshot_captured = false;
        std::string Json() const;
    };

    const BattleCombatStats& Combat() const noexcept { return combat_; }
    const std::string& CombatError() const noexcept { return combat_error_; }
    std::optional<Settlement> BeforeModifier(il2cpp::Runtime&, il2cpp::Object*, void*) noexcept;
    void AfterModifier(il2cpp::Runtime&, il2cpp::Object*, const Settlement&) noexcept;
    void HpZero(il2cpp::Runtime&, il2cpp::Object*) noexcept;
    void BeginTickFrame() noexcept { in_tick_ = true; modifier_frame_.reset(); }
    void EndTickFrame() noexcept { in_tick_ = false; }
    void Reset(unsigned interval);
    void ResetForLua(const LuaTrace& filter);
    void Attack(il2cpp::Runtime&, il2cpp::Object*, bool cast, il2cpp::Object* target) noexcept;
    const AttackTrace& Trace() const { return trace_; }
    void Tile(il2cpp::Runtime&, il2cpp::Object* tile) noexcept;
    void Wave(il2cpp::Runtime&, int wave) noexcept;
    void Enemy(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&,
               il2cpp::Object* enemy, bool exiting) noexcept;
    void Character(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&,
                   il2cpp::Object*, std::string_view event, int reason = 0) noexcept;
    void CaptureTerminalSummary(il2cpp::Runtime&, il2cpp::Object* controller,
                                const BattleInspection&, std::string_view outcome) noexcept;
    void Terminal(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&,
                  std::string_view outcome = "") noexcept;
    void AfterTick(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&,
                   std::optional<unsigned> known_frame = std::nullopt) noexcept;
    void Finish(std::filesystem::path, std::uint64_t session, std::string_view digest, std::string_view outcome);
    void Snapshot(unsigned frame, std::string_view tag, const std::string& state);
    void Event(unsigned frame, std::string_view kind, const std::string& fields);
    bool Active() const noexcept { return active_; }
    bool FastAttackTraceActive() const noexcept { return attack_trace_fast_; }
    bool FastModifierActive() const noexcept { return modifier_fast_; }
    bool HasTerminalSnapshot() const noexcept { return terminal_summary_.snapshot_captured; }
    bool HasTerminalSummary() const noexcept { return terminal_summary_.captured; }
    const std::string& EventsJson() const noexcept { return events_; }
    const std::string& SnapshotsJson() const noexcept { return snapshots_; }
    const std::string& LeakedJson() const noexcept { return leaked_; }
    const std::string& DiedJson() const noexcept { return died_; }
    const std::string& Error() const noexcept { return error_; }
    const RecorderDiagnostics& Diagnostics() const noexcept { return diagnostics_; }
    const TerminalSummary& Summary() const noexcept { return terminal_summary_; }
    std::optional<unsigned> BattleEndFrame() const noexcept { return battle_end_frame_; }
    unsigned LastFrame() const noexcept { return frame_.value_or(0); }

private:
    using Unit = BattleStateView::Unit;
    void RecordError(unsigned frame, std::string_view callback, std::optional<std::uint32_t> unit_uid,
                     std::string_view unit_id, std::string_view field, std::string_view message) noexcept;
    BattleStateView::FieldDiagnostics MakeViewDiagnostics(unsigned frame);
    void FlushLifeDelta(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&, unsigned frame) noexcept;
    void Compare(unsigned frame, const Unit&, bool friendly, BattleStateView&, BattleStateView::FieldDiagnostics*);

    void SyncFastFlags() noexcept {
        attack_trace_fast_ = active_ && !terminal_ && trace_.Enabled();
        modifier_fast_ = active_ && !interval_ && !terminal_;
    }

    AttackTrace trace_;
    BattleCombatStats combat_;
    std::string combat_error_;
    bool active_ = false;
    bool attack_trace_fast_ = false;
    bool modifier_fast_ = false;
    unsigned interval_ = 0;
    std::optional<unsigned> frame_;
    std::optional<unsigned> battle_end_frame_;
    std::optional<std::int32_t> last_life_point_;
    std::optional<std::int32_t> last_temp_life_point_;
    std::map<unsigned, std::vector<std::pair<std::uint32_t, std::string>>> exited_by_frame_;
    std::map<std::uint32_t, std::uint32_t> card_uid_to_uid_;
    struct EventUnitState {
        std::optional<int> mode_index;
        std::uint16_t abnormal_mask;
    };
    std::unordered_map<std::uint64_t, EventUnitState> previous_, current_;
    BattleStateView::UnitMetaCache unit_meta_;
    std::optional<int> default_side_;
    std::optional<unsigned> modifier_frame_;
    bool in_tick_ = false;
    il2cpp::Class* hp_type_ = nullptr;
    il2cpp::Field* hp_field_ = nullptr;
    double Hp(il2cpp::Runtime&, il2cpp::Object*);
    std::set<unsigned> exited_;
    bool terminal_ = false;
    TerminalSummary terminal_summary_;
    RecorderDiagnostics diagnostics_;
    std::string events_, samples_, snapshots_, leaked_, died_, error_;
};
}  // namespace ark
