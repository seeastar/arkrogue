#include "battle_event_recorder.h"
#include "configuration.h"

#include <cmath>
#include <fstream>
#include <stdexcept>

namespace ark {
namespace {
using il2cpp::Object;
using il2cpp::Runtime;

void Append(std::string& rows, const std::string& item) {
    if (!rows.empty()) rows += ',';
    rows += item;
}

std::string Number(float value) {
    return std::isfinite(value) ? std::to_string(value) : "null";
}

std::string Identity(unsigned uid, std::string_view id) {
    return ",\"instance_uid\":" + std::to_string(uid) + ",\"id\":" + QuoteJson(id);
}

std::string Identity(Runtime& runtime, Object* unit) {
    return Identity(BattleInspection::UnitIdentity(runtime, unit), runtime.ReadString(runtime.Call(unit, "get_id")));
}
}  // namespace

void BattleEventRecorder::Reset(unsigned interval) {
    *this = BattleEventRecorder{};
    interval_ = interval;
    active_ = interval > 0;
}

void BattleEventRecorder::ResetForLua() {
    *this = BattleEventRecorder{};
    active_ = true;
}

void BattleEventRecorder::Event(unsigned frame, std::string_view kind, const std::string& fields) {
    Append(events_, "{\"frame\":" + std::to_string(frame) + ",\"kind\":" + QuoteJson(kind) + fields + "}");
}

void BattleEventRecorder::Snapshot(unsigned frame, std::string_view tag, const std::string& state) {
    Append(snapshots_, "{\"frame\":" + std::to_string(frame) + ",\"tag\":" + QuoteJson(tag) +
           ",\"state\":" + state + "}");
}

void BattleEventRecorder::Tile(Runtime& runtime, Object* tile) noexcept {
    if (!active_ || terminal_ || !error_.empty()) return;
    try {
        Event(BattleInspection::FrameNumber(runtime), "device_triggered",
              Identity(BattleInspection::UnitIdentity(runtime, tile), runtime.ReadString(runtime.Call(tile, "get_tileKey"))));
    } catch (const std::exception& error) {
        error_ = error.what();
    }
}

void BattleEventRecorder::Wave(Runtime& runtime, int wave) noexcept {
    if (!active_ || terminal_ || !error_.empty()) return;
    try {
        Event(BattleInspection::FrameNumber(runtime), "wave_started", ",\"wave\":" + std::to_string(wave));
    } catch (const std::exception& error) {
        error_ = error.what();
    }
}

void BattleEventRecorder::Enemy(Runtime& runtime, Object* controller, const BattleInspection& inspection,
                                Object* enemy, bool exiting) noexcept {
    if (!active_ || terminal_ || !error_.empty()) return;
    try {
        const auto frame = BattleInspection::FrameNumber(runtime);
        auto fields = Identity(runtime, enemy);
        if (exiting) {
            if (!exited_.insert(BattleInspection::UnitIdentity(runtime, enemy)).second) return;
            auto* hp = runtime.Call(runtime.Call(enemy, "get_hp"), "AsFloat");
            if (!hp) throw std::runtime_error("Missing exit HP");
            const auto hp_val = Number(*static_cast<const float*>(runtime.Unbox(hp)));
            fields += ",\"source\":\"exit_hook\",\"hp\":" + hp_val;
            Append(leaked_, "{\"frame\":" + std::to_string(frame) + fields + "}");
            Snapshot(frame, "before_exit", BattleStateView(runtime, controller, inspection).SnapshotJson());
        }
        Event(frame, exiting ? "enemy_leaked" : "enemy_spawned", fields);
    } catch (const std::exception& error) {
        error_ = error.what();
    }
}

void BattleEventRecorder::Character(Runtime& runtime, Object* controller, const BattleInspection& inspection,
                                    Object* unit, std::string_view event, int reason) noexcept {
    if (!active_ || terminal_ || !error_.empty()) return;
    try {
        const auto frame = BattleInspection::FrameNumber(runtime);
        auto fields = Identity(runtime, unit);
        if (event == "finish") {
            // Entity.FinishReason distinguishes HP loss and falls from withdrawal or replacement.
            fields += ",\"finish_reason\":" + std::to_string(reason);
            switch (reason) {
            case 2: case 3: case 8:
                event = "unit_died";
                Append(died_, "{\"frame\":" + std::to_string(frame) + fields + "}");
                Snapshot(frame, event, BattleStateView(runtime, controller, inspection).SnapshotJson());
                break;
            case 4: event = "unit_withdrawn"; break;
            default: event = "unit_removed"; break;
            }
        }
        Event(frame, event, fields);
        if (event == "skill_started" && runtime.IsInstance(unit, runtime.FindClass("Torappu.Battle", "Trap"))) {
            Event(frame, "device_triggered", fields);
        }
    } catch (const std::exception& error) {
        error_ = error.what();
    }
}

void BattleEventRecorder::Compare(unsigned frame, const Unit& unit, bool is_character, BattleStateView& view) {
    const auto old = previous_.find({is_character, unit.uid});
    const auto* prior = old == previous_.end() ? nullptr : &old->second;
    if (!is_character && unit.finish_reason == 1 && exited_.insert(unit.uid).second) {
        const auto extra = Identity(unit.uid, unit.id) + ",\"hp\":" + Number(unit.hp) +
            ",\"source\":\"finish_reason\"";
        Event(frame, "enemy_leaked", extra);
        Append(leaked_, "{\"frame\":" + std::to_string(frame) + extra + "}");
        Snapshot(frame, "at_exit", view.SnapshotJson());
    }
    if (!is_character && prior && unit.mode_index && prior->mode_index && unit.mode_index != prior->mode_index) {
        Event(frame, "enemy_mode_changed", Identity(unit.uid, unit.id) +
              ",\"previous_mode_index\":" + std::to_string(*prior->mode_index) +
              ",\"mode_index\":" + std::to_string(*unit.mode_index));
        Snapshot(frame, "enemy_mode_changed", view.SnapshotJson());
    }
    for (const auto& flag : unit.abnormal_flags) {
        if (!prior || !prior->abnormal_flags.contains(flag)) {
            Event(frame, "abnormal_applied", Identity(unit.uid, unit.id) + ",\"flag\":" + QuoteJson(flag));
        }
    }
}

void BattleEventRecorder::AfterTick(Runtime& runtime, Object* controller, const BattleInspection& inspection) noexcept {
    if (!active_ || terminal_ || !error_.empty()) return;
    try {
        const auto frame = BattleInspection::FrameNumber(runtime);
        if (frame_ == frame) return;
        frame_ = frame;
        BattleStateView view(runtime, controller, inspection);
        decltype(previous_) current;
        std::string positions;
        for (bool is_character : {true, false}) {
            for (auto& unit : view.Units(is_character)) {
                Compare(frame, unit, is_character, view);
                if (!is_character && interval_ > 0 && frame % interval_ == 0) {
                    Append(positions, "{\"world_x\":" + Number(unit.world_x) + ",\"world_y\":" + Number(unit.world_y) +
                           ",\"row\":" + std::to_string(unit.row) + ",\"col\":" + std::to_string(unit.col) +
                           Identity(unit.uid, unit.id) + "}");
                }
                current.emplace(std::make_pair(is_character, unit.uid), std::move(unit));
            }
        }
        previous_ = std::move(current);
        if (interval_ > 0 && frame % interval_ == 0) {
            Append(samples_, "{\"frame\":" + std::to_string(frame) + ",\"enemies\":[" + positions + "]}");
        }
    } catch (const std::exception& error) {
        error_ = error.what();
    }
}

void BattleEventRecorder::Terminal(Runtime& runtime, Object* controller, const BattleInspection& inspection) noexcept {
    if (!active_ || terminal_ || !error_.empty()) return;
    try {
        frame_ = BattleInspection::FrameNumber(runtime);
        Snapshot(*frame_, "terminal", BattleStateView(runtime, controller, inspection).SnapshotJson());
        terminal_ = true;
    } catch (const std::exception& error) {
        error_ = error.what();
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
            << ",\"duration_frames\":" << frame_.value_or(0)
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
