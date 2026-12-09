#include "observation.h"

#include "battle.h"
#include "battle_inspection.h"
#include "bootstrap.h"
#include "configuration.h"

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <deque>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>

namespace ark {
namespace {
constexpr std::size_t kHistory = 256;
constexpr std::size_t kPage = 32;
constexpr DWORD kResponseBytes = 32768;
constexpr DWORD kRequestBytes = 256;
constexpr ULONGLONG kClientTimeoutMs = 250;

template <typename T>
std::string NullableInteger(std::optional<T> value) {
    return value ? std::to_string(*value) : "null";
}

std::string Number(float value) {
    if (!std::isfinite(value)) return "null";
    char buffer[32];
    const auto encoded = std::to_chars(buffer, buffer + sizeof(buffer), value);
    if (encoded.ec != std::errc{}) throw std::runtime_error("Cannot encode observation number");
    return {buffer, encoded.ptr};
}

std::string Flag(bool value) { return value ? "true" : "false"; }
std::string Flag(std::optional<bool> value) { return value ? Flag(*value) : "null"; }
std::string OptionalNumber(std::optional<float> value) { return value ? Number(*value) : "null"; }

// No approved settlement/departure source exists in this public adapter. Neither
// frame HP differences nor same-frame exit/life changes can upgrade these flags.
constexpr std::string_view kCoverage =
    R"({"settled_hits":false,"death_causes":false,"confirmed_leaks":false,"effect_lifetimes":false})";
constexpr int kFrozenUnitLimit = 128;
constexpr std::size_t kWatchLimit = 4;
constexpr std::size_t kTargetHistory = 32;

std::optional<float> SafeElapsed(il2cpp::Runtime& runtime) {
    try { return BattleInspection::Elapsed(runtime); } catch (const std::exception&) { return std::nullopt; }
}

std::string LiveFields(const BattleInspection::UnitRuntime& v, bool character) {
    auto grid = !v.grid ? "null" : "{\"row\":" + std::to_string(v.grid->first) +
        ",\"col\":" + std::to_string(v.grid->second) + "}";
    std::string row = ",\"alive\":" + Flag(v.alive) + ",\"grid_pos\":" + grid;
    if (character) {
        constexpr std::array<std::string_view, 4> dir{"up", "right", "down", "left"};
        row += ",\"is_token\":" + Flag(v.token) + ",\"direction\":" +
            (v.direction && *v.direction >= 0 && *v.direction < 4 ? QuoteJson(dir[*v.direction]) : "null") +
            ",\"skill\":{\"id\":" + (v.skill_id ? QuoteJson(*v.skill_id) : "null") +
            ",\"sp\":" + OptionalNumber(v.sp) + ",\"max_sp\":" + NullableInteger(v.max_sp) +
            ",\"can_manual_trigger\":" + Flag(v.skill_triggerable) + ",\"in_skill_state\":" + Flag(v.skill_state) +
            ",\"effect_active\":null,\"remaining_seconds\":null,\"target_uid\":null}";
    } else {
        auto pos = !v.map_position ? "null" : "{\"x\":" + Number(v.map_position->first) +
            ",\"y\":" + Number(v.map_position->second) + "}";
        row += ",\"map_pos\":" + pos + ",\"mode_index\":" + NullableInteger(v.mode) +
            ",\"is_hidden\":" + Flag(v.hidden) + ",\"is_disappeared\":" + Flag(v.disappeared) +
            ",\"is_blocked\":" + Flag(v.blocked) + ",\"blocker_uid\":" + NullableInteger(v.blocker_uid) +
            ",\"route\":{\"checkpoint_index\":" + NullableInteger(v.checkpoint) +
            ",\"checkpoint_count\":" + NullableInteger(v.checkpoint_count) +
            ",\"spawn_wave\":" + NullableInteger(v.spawn_wave) + ",\"spawn_group\":" + NullableInteger(v.spawn_group) +
            ",\"route_id\":null,\"eta_seconds\":null}";
    }
    return row;
}

template <typename T>
std::optional<T> ParseNumber(std::string_view value) {
    T number{};
    const auto result = std::from_chars(value.data(), value.data() + value.size(), number);
    if (result.ec != std::errc{} || result.ptr != value.data() + value.size()) return std::nullopt;
    return number;
}
}  // namespace

struct PlayerObservation::Impl {
    struct Event {
        std::uint64_t sequence;
        std::uint64_t session;
        std::optional<std::uint32_t> frame;
        std::string_view name;
        std::string fields;
        std::string_view evidence, phase;
        std::optional<float> elapsed;
    };

    using Target = std::pair<bool, std::uint32_t>;
    struct Watch {
        std::uint32_t start_frame = 0, last_frame = 0;
        std::optional<BattleInspection::TargetSample> last;
        std::deque<std::string> history;
        std::uint64_t sequence = 0;
        bool history_evicted = false, coverage_gap = false;
        void Add(std::uint32_t frame, std::string_view event, std::string fields) {
            history.push_back("{\"sequence\":" + std::to_string(++sequence) + ",\"frame\":" +
                std::to_string(frame) + ",\"from_frame\":" + std::to_string(last_frame) +
                ",\"event\":" + QuoteJson(event) + R"(,"evidence":"interval")" + fields + "}");
            if (history.size() > kTargetHistory) { history.pop_front(); history_evicted = true; }
        }
    };
    // One bounded immutable snapshot per side, containing values (never game objects).
    struct Frozen {
        std::uint64_t id, session;
        std::uint32_t frame;
        int total;
        std::vector<BattleInspection::UnitDetail> units;
    };
    std::array<std::optional<Frozen>, 2> frozen;
    std::uint64_t next_snapshot = 0;
    std::map<Target, Watch> watches;
    std::optional<std::pair<int, int>> life;
    std::optional<std::uint32_t> life_frame, last_fixed;
    bool life_error = false;
    HANDLE pipe = INVALID_HANDLE_VALUE;
    bool connected = false;
    bool answered = false;
    bool failure_logged = false;
    bool request_failure_logged = false;
    bool hook_failed = false;
    ULONGLONG connected_ms = 0;
    std::deque<Event> events;
    std::uint64_t sequence = 0;
    std::uint64_t observed_session = 0;
    std::uint64_t archived_session = 0;
    bool ready = false;
    bool started = false;
    bool finished = false;
    bool failed = false;
    const std::string pid = std::to_string(GetCurrentProcessId());
    const std::string stream_id = pid + "-" + std::to_string(GetTickCount64());

    ~Impl() { if (pipe != INVALID_HANDLE_VALUE) CloseHandle(pipe); }

    void Push(std::uint64_t session, std::optional<std::uint32_t> frame,
              std::string_view name, std::string fields = {}, std::string_view evidence = "unknown",
              std::string_view phase = "lifecycle_observation", std::optional<float> elapsed = {}) {
        events.push_back({sequence + 1, session, frame, name, std::move(fields), evidence, phase, elapsed});
        ++sequence;
        if (events.size() > kHistory) events.pop_front();
    }

    void NewSession(std::uint64_t session) {
        if (observed_session == session) return;
        observed_session = session;
        ready = started = finished = failed = false;
        watches.clear();
        frozen = {};
        life.reset();
        life_frame.reset();
        last_fixed.reset();
        life_error = false;
    }

    void Ready(std::uint64_t session, std::uint32_t frame) {
        NewSession(session);
        if (!ready) {
            Push(session, frame, "session_ready");
            ready = true;
        }
    }

    void Started(std::uint64_t session, std::uint32_t frame) {
        Ready(session, frame);
        if (!started) {
            Push(session, frame, "battle_started");
            started = true;
        }
    }

    void UpdateLifecycle(BattleStartup& battle, il2cpp::Runtime& runtime) {
        const auto session = battle.SessionNumber();
        NewSession(session);
        const auto state = battle.State();
        if (session && battle.ObservedController()) {
            if (state == BattleStartupState::Ready && !ready) {
                Ready(session, BattleInspection::FrameNumber(runtime));
            } else if (state == BattleStartupState::Running && !started) {
                Started(session, BattleInspection::FrameNumber(runtime));
            } else if (state == BattleStartupState::Finished && !finished) {
                const auto frame = BattleInspection::FrameNumber(runtime);
                Started(session, frame);
                Push(session, frame, "battle_finished");
                finished = true;
            }
        }
        if (session && state == BattleStartupState::Failed && !failed) {
            Push(session, std::nullopt, "session_failed");
            failed = true;
        }
        if (battle.LastRecordedSession() != archived_session) {
            archived_session = battle.LastRecordedSession();
            Push(archived_session, std::nullopt, "session_archived",
                ",\"outcome\":" + QuoteJson(battle.LastRecordedOutcome()));
        }
    }

    std::string Header(std::string_view kind) const {
        auto header = "{\"schema\":" + QuoteJson(PlayerObservationSchema);
        header += ",\"api\":{\"major\":1,\"minor\":1}";
        return header + ",\"kind\":" + QuoteJson(kind) + ",\"pid\":" + pid +
            ",\"stream_id\":" + QuoteJson(stream_id);
    }

    std::string Error(std::string_view error) const {
        return Header("error") + ",\"code\":" + QuoteJson(error) + "}\n";
    }

    std::string Snapshot(BattleStartup& battle, il2cpp::Runtime& runtime,
                         const BattleInspection& inspection) const {
        auto reply = Header("snapshot") + ",\"session\":" + std::to_string(battle.SessionNumber()) +
            ",\"state\":" + QuoteJson(PlayerStateName(battle.State())) +
            ",\"stage_id\":" + QuoteJson(battle.Configuration().stage_id) +
            ",\"snapshot_sha256\":" + QuoteJson(battle.Configuration().snapshot_sha256) +
            ",\"presentation_complete\":" + (battle.PresentationComplete() ? "true" : "false") +
            ",\"frame\":";
        if (auto* controller = battle.ObservedController()) {
            const auto frame = inspection.ReadFrame(runtime, controller);
            reply += "{\"number\":" + std::to_string(frame.number) +
                ",\"elapsed_seconds\":" + Number(frame.elapsed_seconds) +
                ",\"paused\":" + (frame.paused ? "true" : "false") +
                ",\"wave_count\":" + std::to_string(frame.wave_count) +
                ",\"active_wave\":" + NullableInteger(frame.active_wave) + "}";
        } else {
            reply += "null";
        }
        reply += ",\"evidence_coverage\":" + std::string(kCoverage) +
            ",\"life_interval_sample_available\":" + Flag(life.has_value()) + ",\"last_result\":";
        if (battle.LastRecordedSession()) {
            reply += "{\"session\":" + std::to_string(battle.LastRecordedSession()) +
                ",\"outcome\":" + QuoteJson(battle.LastRecordedOutcome()) + "}";
        } else {
            reply += "null";
        }
        return reply + "}\n";
    }

    std::string Units(BattleStartup& battle, il2cpp::Runtime& runtime,
                        const BattleInspection& inspection, std::string_view collection, int offset,
                        std::optional<std::uint32_t> uid = {}, bool extended = true) const {
        auto* controller = battle.ObservedController();
        if (!controller) return Error("battle_unavailable");
        const auto page = uid ? inspection.ReadOne(runtime, controller, collection == "character", *uid)
                              : inspection.ReadUnitDetails(runtime, controller, collection == "character", offset, extended);
        return EncodeUnits(page, battle.SessionNumber(), collection, offset, uid, extended);
    }

    std::string EncodeUnits(const BattleInspection::UnitDetailsPage& page, std::uint64_t session,
                            std::string_view collection, int offset, std::optional<std::uint32_t> uid,
                            bool extended, std::optional<std::uint64_t> snapshot = {}) const {
        static constexpr std::array<std::string_view, 10> names{
            "max_hp", "attack", "defense", "magic_resistance", "block_count",
            "move_speed", "attack_speed", "attack_interval", "cost", "base_attack_interval"
        };
        auto reply = Header("units") + ",\"session\":" + std::to_string(session) +
            (snapshot ? ",\"snapshot_id\":" + std::to_string(*snapshot) : "") +
            ",\"frame\":" + std::to_string(page.frame) + ",\"collection\":" + QuoteJson(collection) +
            (uid ? ",\"lookup_uid\":" + std::to_string(*uid) : "") +
            ",\"offset\":" + std::to_string(offset) + ",\"total\":" + std::to_string(page.total) +
            ",\"units\":[";
        auto next_offset = page.next_offset;
        bool first = true;
        for (const auto& detail : page.units) {
            std::string row = "{\"instance_uid\":" + std::to_string(detail.unit.uid) +
                ",\"id\":" + QuoteJson(detail.unit.id) +
                ",\"collection\":" + QuoteJson(collection) +
                ",\"hp\":" + Number(detail.unit.hp) +
                ",\"max_hp\":" + Number(detail.unit.max_hp) +
                ",\"attributes\":{";
            for (std::size_t i = 0; i < names.size(); ++i) {
                if (i) row += ',';
                row += QuoteJson(names[i]) + ":" + (detail.attributes[i] ? Number(*detail.attributes[i]) : "null");
            }
            row += "},\"baseline_attributes\":{";
            for (std::size_t i = 0; i < names.size(); ++i) {
                if (i) row += ',';
                row += QuoteJson(names[i]) + ":" + (detail.baseline[i] ? Number(*detail.baseline[i]) : "null");
            }
            row += "},\"effects_available\":false,\"effects\":[]";
            if (extended) row += LiveFields(detail.live, collection == "character");
            row += "}";
            if (reply.size() + row.size() > kResponseBytes - 64) {
                if (first) return Error("response_too_large");
                next_offset = detail.unit.collection_index;
                break;
            }
            if (!first) reply += ',';
            first = false;
            reply += row;
        }
        return reply + "],\"next_offset\":" + NullableInteger(next_offset) + "}\n";
    }

    std::string FrozenPage(const Frozen& snapshot, std::string_view collection, int offset) const {
        if (offset < 0 || offset > snapshot.total) return Error("invalid_request");
        const int end = std::min(snapshot.total, offset + static_cast<int>(kPage));
        BattleInspection::UnitDetailsPage page{snapshot.frame, snapshot.total, std::nullopt, {}};
        if (end < snapshot.total) page.next_offset = end;
        for (const auto& row : snapshot.units) {
            if (row.unit.collection_index >= offset && row.unit.collection_index < end) page.units.push_back(row);
        }
        return EncodeUnits(page, snapshot.session, collection, offset, {}, true, snapshot.id);
    }

    std::string Freeze(BattleStartup& battle, il2cpp::Runtime& runtime, const BattleInspection& inspection,
                       std::string_view collection) {
        auto* controller = battle.ObservedController();
        if (!controller) return Error("battle_unavailable");
        const bool character = collection == "character";
        auto batch = inspection.ReadUnitDetails(runtime, controller, character, 0);
        if (batch.total > kFrozenUnitLimit) return Error("snapshot_too_large");
        Frozen snapshot{++next_snapshot, battle.SessionNumber(), batch.frame, batch.total, {}};
        // All pages are read in this one synchronous observation call. Equal frame
        // numbers alone do not prove a snapshot: actions can apply while paused.
        while (true) {
            if (batch.frame != snapshot.frame || batch.total != snapshot.total) return Error("snapshot_changed");
            for (auto& row : batch.units) snapshot.units.push_back(std::move(row));
            if (!batch.next_offset) break;
            batch = inspection.ReadUnitDetails(runtime, controller, character, *batch.next_offset);
        }
        auto& slot = frozen[character ? 0 : 1];
        slot = std::move(snapshot);
        return FrozenPage(*slot, collection, 0);
    }

    std::string Waves(BattleStartup& battle, il2cpp::Runtime& runtime,
                        const BattleInspection& inspection) const {
        auto* controller = battle.ObservedController();
        if (!controller) return Error("battle_unavailable");
        const auto schedule = inspection.ReadWaveSchedule(runtime, controller);
        const auto frame = inspection.ReadFrame(runtime, controller);
        std::string reply = Header("waves") + ",\"session\":" +
            std::to_string(battle.SessionNumber()) + ",\"frame\":" + std::to_string(schedule.frame) +
            ",\"elapsed_seconds\":" + Number(schedule.elapsed_seconds) +
            ",\"active_wave\":" + NullableInteger(schedule.active_wave) + ",\"wave_count\":" +
            std::to_string(frame.wave_count) + R"(,"plan_source":"runtime_schedule","spawned_source":"observed_spawns","waves":[)";
        for (int wave = 0; wave < frame.wave_count; ++wave) {
            if (wave) reply += ',';
            reply += "{\"index\":" + std::to_string(wave) + ",\"groups\":[";
            bool first = true;
            for (const auto& spawn : schedule.spawns) {
                if (spawn.wave != wave) continue;
                std::string group = "{\"group\":" + std::to_string(spawn.group) +
                    ",\"offset_seconds\":" + Number(spawn.offset_seconds) +
                    ",\"enemy_id\":" + QuoteJson(spawn.enemy_id) +
                    ",\"enemy_name\":" + QuoteJson(spawn.enemy_name) +
                    ",\"count\":" + std::to_string(spawn.count) +
                    ",\"spawned\":" + std::to_string(spawn.spawned) +
                    ",\"random\":" + std::string(spawn.random ? "true" : "false") + "}";
                if (reply.size() + group.size() > kResponseBytes - 128) return Error("response_too_large");
                if (!first) reply += ',';
                first = false;
                reply += group;
            }
            reply += "]}";
            if (reply.size() > kResponseBytes - 128) return Error("response_too_large");
        }
        return reply + "]}\n";
    }

    std::string Events(std::uint64_t after) const {
        if (after > sequence) return Error("invalid_cursor");
        const auto oldest = events.empty() ? 0 : events.front().sequence;
        const bool gap = oldest && after < oldest - 1;
        auto reply = Header("events") + ",\"oldest_sequence\":" + std::to_string(oldest) +
            ",\"latest_sequence\":" + std::to_string(sequence) +
            ",\"gap\":" + (gap ? "true" : "false") + ",\"events\":[";
        std::uint64_t next = after;
        std::size_t count = 0;
        for (const auto& event : events) {
            if (event.sequence <= after) continue;
            if (count == kPage) break;
            auto row = "{\"sequence\":" + std::to_string(event.sequence) + ",\"session\":" +
                std::to_string(event.session) + ",\"frame\":" + NullableInteger(event.frame) +
                ",\"event\":" + QuoteJson(event.name) + ",\"evidence\":" + QuoteJson(event.evidence) +
                ",\"phase\":" + QuoteJson(event.phase) + ",\"elapsed_seconds\":" +
                OptionalNumber(event.elapsed) + event.fields + "}";
            if (reply.size() + row.size() > kResponseBytes - 64) {
                if (!count) return Error("response_too_large");
                break;
            }
            if (count++) reply += ',';
            next = event.sequence;
            reply += row;
        }
        return reply + "],\"next_cursor\":" + std::to_string(next) + "}\n";
    }

    std::string Trace(std::string_view command, BattleStartup& battle, il2cpp::Runtime& runtime,
                      std::string_view collection, std::uint32_t uid) {
        const auto session = battle.SessionNumber();
        NewSession(session);
        const Target key{collection == "character", uid};
        auto found = watches.find(key);
        if (command == "track" && found == watches.end()) {
            auto* controller = battle.ObservedController();
            if (!session || !controller || (battle.State() != BattleStartupState::Ready &&
                    battle.State() != BattleStartupState::Running)) return Error("battle_unavailable");
            if (watches.size() == kWatchLimit) return Error("target_limit");
            const auto sample = BattleInspection::SampleTarget(runtime, controller, key.first, uid);
            if (!sample.present) return Error("target_not_present");
            const auto frame = BattleInspection::FrameNumber(runtime);
            found = watches.try_emplace(key).first;
            found->second.start_frame = found->second.last_frame = frame;
            found->second.last = sample;
        }
        if (found == watches.end()) return Error("target_not_tracked");
        const auto& watch = found->second;
        auto reply = Header("target_evidence") + ",\"session\":" + std::to_string(session) +
            ",\"instance_uid\":" + std::to_string(uid) + ",\"collection\":" + QuoteJson(collection) +
            ",\"start_frame\":" + std::to_string(watch.start_frame) + ",\"last_sampled_frame\":" +
            std::to_string(watch.last_frame) + ",\"coverage_gap\":" + Flag(watch.coverage_gap) +
            ",\"history_evicted\":" + Flag(watch.history_evicted) +
            ",\"evidence_coverage\":" + std::string(kCoverage) + ",\"history\":[";
        bool first = true;
        for (const auto& row : watch.history) {
            if (!first) reply += ',';
            first = false;
            reply += row;
        }
        return reply + "]}\n";
    }

    void Fixed(std::uint64_t session, il2cpp::Runtime& runtime, il2cpp::Object* controller) {
        NewSession(session);
        const auto frame = BattleInspection::FrameNumber(runtime);
        if (last_fixed && frame == *last_fixed) return;  // rendering, pause, repeated callbacks
        if (last_fixed && frame < *last_fixed) {  // do not join across a clock reset
            life.reset();
            watches.clear();
            frozen = {};
            Push(session, frame, "capture_failed", R"(,"scope":"logic_clock_reset")");
        }
        last_fixed = frame;
        try {
            const auto current = BattleInspection::LifePoints(runtime, controller);
            if (life && life_frame && std::int64_t(current.first) + current.second <
                    std::int64_t(life->first) + life->second) {
                Push(session, frame, "life_decreased", ",\"from_frame\":" + std::to_string(*life_frame) +
                    ",\"before_life\":" + std::to_string(life->first) + ",\"after_life\":" +
                    std::to_string(current.first) + ",\"before_temp_life\":" + std::to_string(life->second) +
                    ",\"after_temp_life\":" + std::to_string(current.second),
                    "interval", "post_fixed_observation", SafeElapsed(runtime));
            }
            life = current;
            life_frame = frame;
            life_error = false;
        } catch (const std::exception&) {
            life.reset(); life_frame.reset();
            if (!life_error) Push(session, frame, "capture_failed", R"(,"scope":"life_points")");
            life_error = true;
        }
        for (auto& [key, watch] : watches) {
            if (frame == watch.last_frame && watch.last) continue;
            if (frame < watch.last_frame || frame - watch.last_frame > 1) watch.coverage_gap = true;
            try {
                const auto now = BattleInspection::SampleTarget(runtime, controller, key.first, key.second);
                if (watch.last) {
                    const auto& last = *watch.last;
                    const auto important = [&](std::string_view name, std::string fields) {
                        watch.Add(frame, name, fields);
                        Push(session, frame, name, ",\"from_frame\":" + std::to_string(watch.last_frame) +
                            ",\"collection\":" + QuoteJson(key.first ? "character" : "enemy") +
                            ",\"instance_uid\":" + std::to_string(key.second) + fields,
                            "interval", "post_fixed_observation", SafeElapsed(runtime));
                    };
                    if (last.present && !now.present) important("unit_left_collection", R"(,"cause":"unknown")");
                    if (!last.present && now.present) important("unit_entered_collection", "");
                    if (last.hp && now.hp && *last.hp != *now.hp)
                        watch.Add(frame, "hp_changed", ",\"before_hp\":" + Number(*last.hp) + ",\"after_hp\":" + Number(*now.hp));
                    if (last.skill_state && now.skill_state && *last.skill_state != *now.skill_state)
                        important("skill_state_changed", ",\"in_skill_state\":" + Flag(now.skill_state));
                    if (last.mode && now.mode && *last.mode != *now.mode)
                        important("enemy_mode_changed", ",\"mode_index\":" + NullableInteger(now.mode));
                }
                watch.last = now;
                watch.last_frame = frame;
            } catch (const std::exception&) {
                if (watch.last) Push(session, frame, "capture_failed", ",\"scope\":\"target\",\"collection\":" +
                    QuoteJson(key.first ? "character" : "enemy") + ",\"instance_uid\":" + std::to_string(key.second));
                watch.last.reset(); watch.coverage_gap = true;
            }
        }
    }

    std::string Reply(std::string_view request, BattleStartup& battle, il2cpp::Runtime& runtime,
                      const BattleInspection& inspection) {
        if (request.empty() || request.back() != '\n') return Error("invalid_request");
        request.remove_suffix(1);
        if (request == "snapshot") return Snapshot(battle, runtime, inspection);
        if (request == "waves") return Waves(battle, runtime, inspection);
        if (request.starts_with("capture-units ")) {
            const auto collection = request.substr(14);
            if (collection == "character" || collection == "enemy") return Freeze(battle, runtime, inspection, collection);
            return Error("invalid_request");
        }
        if (request.starts_with("unit-snapshot ")) {
            auto args = request.substr(14);
            const auto space = args.find(' ');
            if (space == args.npos) return Error("invalid_request");
            const auto collection = args.substr(0, space);
            args.remove_prefix(space + 1);
            const auto sep = args.find(' ');
            if (sep == args.npos || (collection != "character" && collection != "enemy")) return Error("invalid_request");
            const auto id = ParseNumber<std::uint64_t>(args.substr(0, sep));
            const auto offset = ParseNumber<int>(args.substr(sep + 1));
            if (!id || !offset) return Error("invalid_request");
            auto& slot = frozen[collection == "character" ? 0 : 1];
            if (!slot || slot->id != *id || slot->session != battle.SessionNumber()) return Error("snapshot_expired");
            return FrozenPage(*slot, collection, *offset);
        }
        if (request.starts_with("events ")) {
            const auto cursor = ParseNumber<std::uint64_t>(request.substr(7));
            if (cursor) return Events(*cursor);
        }
        for (const std::string_view verb : {"unit", "track", "evidence"}) {
            if (!request.starts_with(std::string(verb) + " ")) continue;
            auto argument = request.substr(verb.size() + 1);
            const auto space = argument.find(' ');
            if (space == argument.npos) return Error("invalid_request");
            const auto collection = argument.substr(0, space);
            const auto uid = ParseNumber<std::uint32_t>(argument.substr(space + 1));
            if (!uid || (collection != "character" && collection != "enemy")) return Error("invalid_request");
            return verb == "unit" ? Units(battle, runtime, inspection, collection, 0, *uid)
                                  : Trace(verb, battle, runtime, collection, *uid);
        }
        if (request.starts_with("units ") || request.starts_with("unit-page ")) {
            const bool extended = request.starts_with("unit-page ");
            const auto start = extended ? 10u : 6u;
            const auto separator = request.find(' ', start);
            if (separator != request.npos) {
                const auto collection = request.substr(start, separator - start);
                const auto offset = ParseNumber<int>(request.substr(separator + 1));
                if ((collection == "character" || collection == "enemy") && offset && *offset >= 0) {
                    return Units(battle, runtime, inspection, collection, *offset, {}, extended);
                }
            }
        }
        return Error("invalid_request");
    }

    void Disconnect() {
        DisconnectNamedPipe(pipe);
        connected = answered = false;
    }

    void Serve(BattleStartup& battle, il2cpp::Runtime& runtime, const BattleInspection& inspection, HANDLE log) {
        if (pipe == INVALID_HANDLE_VALUE) {
            const auto name = L"\\\\.\\pipe\\ArkRogueObserve." + std::to_wstring(GetCurrentProcessId());
            pipe = CreateNamedPipeW(name.c_str(), PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE,
                PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_NOWAIT | PIPE_REJECT_REMOTE_CLIENTS,
                1, kResponseBytes, kRequestBytes, 0, nullptr);
            if (pipe == INVALID_HANDLE_VALUE) throw std::runtime_error("Cannot create observation pipe");
        }
        if (!connected) {
            if (!ConnectNamedPipe(pipe, nullptr)) {
                const auto error = GetLastError();
                if (error == ERROR_PIPE_LISTENING) return;
                if (error == ERROR_NO_DATA) { Disconnect(); return; }
                if (error != ERROR_PIPE_CONNECTED) throw std::runtime_error("Cannot connect observation pipe");
            }
            connected = true;
            connected_ms = GetTickCount64();
        }
        std::array<char, kRequestBytes> bytes{};
        DWORD read = 0;
        if (!ReadFile(pipe, bytes.data(), static_cast<DWORD>(bytes.size()), &read, nullptr)) {
            if (GetLastError() == ERROR_NO_DATA && GetTickCount64() - connected_ms < kClientTimeoutMs) return;
            Disconnect();
            return;
        }
        if (answered) { Disconnect(); return; }
        std::string reply;
        try {
            reply = Reply({bytes.data(), read}, battle, runtime, inspection);
        } catch (const std::exception& error) {
            if (!request_failure_logged) {
                PlayerLog(log, "observation_request_error=" + std::string(error.what()));
                request_failure_logged = true;
            }
            reply = Error("observation_unavailable");
        }
        if (reply.size() > kResponseBytes) reply = Error("response_too_large");
        DWORD written = 0;
        if (!WriteFile(pipe, reply.data(), static_cast<DWORD>(reply.size()), &written, nullptr) ||
                written != reply.size()) {
            Disconnect();
            return;
        }
        answered = true;
        connected_ms = GetTickCount64();
    }
};

PlayerObservation::PlayerObservation() : impl_(std::make_unique<Impl>()) {}
PlayerObservation::~PlayerObservation() = default;

void PlayerObservation::Tick(BattleStartup& battle, il2cpp::Runtime& runtime,
                             const BattleInspection& inspection, HANDLE log) {
    const auto report = [&](const std::exception& error) {
        if (impl_->failure_logged) return;
        impl_->failure_logged = true;
        PlayerLog(log, "observation_error=" + std::string(error.what()));
    };
    try {
        impl_->UpdateLifecycle(battle, runtime);
        if (impl_->hook_failed) {
            impl_->Push(battle.SessionNumber(), std::nullopt, "capture_failed");
            impl_->hook_failed = false;
        }
    } catch (const std::exception& error) {
        report(error);
    }
    try {
        impl_->Serve(battle, runtime, inspection, log);
    } catch (const std::exception& error) {
        report(error);
    }
}

void PlayerObservation::WaveStarted(std::uint64_t session, il2cpp::Runtime& runtime, int wave) noexcept {
    try {
        const auto frame = BattleInspection::FrameNumber(runtime);
        impl_->Started(session, frame);
        impl_->Push(session, frame, "wave_started", ",\"wave\":" + std::to_string(wave),
            "direct", "wave_started", SafeElapsed(runtime));
    } catch (...) {
        impl_->hook_failed = true;
    }
}

std::optional<PlayerObservation::Birth> PlayerObservation::EnemyBorn(
        std::uint64_t session, il2cpp::Runtime& runtime, il2cpp::Object* enemy) noexcept {
    try {
        Birth birth{BattleInspection::UnitIdentity(runtime, enemy), BattleInspection::FrameNumber(runtime),
                    BattleInspection::UnitKey(runtime, enemy)};
        impl_->Started(session, birth.frame);
        impl_->Push(session, birth.frame, "enemy_born", ",\"instance_uid\":" + std::to_string(birth.uid) +
            ",\"id\":" + QuoteJson(birth.id), "direct", "birth_observed", SafeElapsed(runtime));
        return birth;
    } catch (...) {
        impl_->hook_failed = true;
        return std::nullopt;
    }
}

void PlayerObservation::EnemyReachedExit(std::uint64_t session, il2cpp::Runtime& runtime,
                                         il2cpp::Object* enemy) noexcept {
    try {
        const auto frame = BattleInspection::FrameNumber(runtime);
        impl_->Started(session, frame);
        impl_->Push(session, frame, "enemy_reached_exit", ",\"instance_uid\":" +
            std::to_string(BattleInspection::UnitIdentity(runtime, enemy)) + ",\"id\":" +
            QuoteJson(BattleInspection::UnitKey(runtime, enemy)), "direct", "exit_entered", SafeElapsed(runtime));
    } catch (...) { impl_->hook_failed = true; }
}

void PlayerObservation::EnemyVisibilityChanged(std::uint64_t session, il2cpp::Runtime& runtime,
                                                il2cpp::Object* enemy, bool disappeared) noexcept {
    try {
        const auto frame = BattleInspection::FrameNumber(runtime);
        impl_->Started(session, frame);
        impl_->Push(session, frame, "enemy_visibility_changed", ",\"instance_uid\":" +
            std::to_string(BattleInspection::UnitIdentity(runtime, enemy)) + ",\"id\":" +
            QuoteJson(BattleInspection::UnitKey(runtime, enemy)) + ",\"disappeared\":" + Flag(disappeared),
            "direct", "visibility_changed", SafeElapsed(runtime));
    } catch (...) { impl_->hook_failed = true; }
}

void PlayerObservation::AfterFixedUpdate(std::uint64_t session, il2cpp::Runtime& runtime,
                                        il2cpp::Object* controller) noexcept {
    try { if (session && controller) impl_->Fixed(session, runtime, controller); }
    catch (...) { impl_->hook_failed = true; }
}
}  // namespace ark
