#include "battle_state_view.h"
#include "configuration.h"
#include "native_bindings.h"

#include <charconv>
#include <cmath>
#include <stdexcept>

namespace ark {
namespace {
using il2cpp::Object;
using il2cpp::Runtime;
using native::MethodId;
using std::to_string;

std::string Number(float value) {
    if (!std::isfinite(value)) return "null";
    char buffer[32];
    auto result = std::to_chars(buffer, buffer + sizeof(buffer), value);
    if (result.ec != std::errc{}) throw std::runtime_error("Cannot encode battle number");
    return {buffer, result.ptr};
}

std::string Bool(bool value) { return value ? "true" : "false"; }

std::string Array(const std::vector<std::string>& values) {
    std::string result = "[";
    for (const auto& value : values) {
        if (result.size() > 1) result += ',';
        result += value;
    }
    return result + "]";
}

template <typename T>
T Value(Runtime& runtime, Object* value) {
    if (!value) throw std::runtime_error("Missing battle state value");
    return *static_cast<const T*>(runtime.Unbox(value));
}

// Player 每进程只绑定一个 domain。缓存方法声明，避免每帧为每个单位遍历类的全部方法。
Object* Get(Runtime& runtime, Object* object, std::string_view name) {
    auto* type = runtime.GetObjectClass(object);
    static thread_local std::map<il2cpp::Class*, std::map<std::string, const il2cpp::Method*, std::less<>>> methods;
    auto& table = methods[type];
    auto it = table.find(name);
    if (it == table.end()) it = table.emplace(name, runtime.FindMethod(type, name, 0)).first;
    return runtime.Call(object, it->second);
}

template <typename T>
T Read(Runtime& runtime, Object* object, std::string_view name) {
    return Value<T>(runtime, Get(runtime, object, name));
}

float Fixed(Runtime& runtime, Object* boxed) {
    return Read<float>(runtime, boxed, "AsFloat");
}

std::string Text(Runtime& runtime, Object* object) {
    return object ? runtime.ReadString(object) : "";
}

int Side(Runtime& runtime) {
    auto* type = runtime.FindClass("Torappu", "PlayerSide", "Torappu.Common");
    return runtime.GetStaticField<int>(type, "DEFAULT");
}

std::string Kind(Runtime& runtime, Object* data) {
    if (!data) return "unknown";
    // Torappu.ProfessionCategory
    switch (runtime.GetField<int>(data, "profession")) {
    case 256: return "trap";
    case 128: return "token";
    default: return runtime.GetField<bool>(data, "isToken") ? "token" : "operator";
    }
}

std::string Grid(Runtime& runtime, Object* tile) {
    const auto pos = Read<native::GridPosition>(runtime, tile, "get_gridPosition");
    return "\"row\":" + to_string(pos.row) + ",\"col\":" + to_string(pos.col);
}

template <typename F>
void Each(Runtime& runtime, Object* list, F visit, std::string_view getter = "get_Count") {
    if (!list) return;
    const int count = Read<int>(runtime, list, getter);
    if (!count) return;
    const auto* method = runtime.FindMethod(runtime.GetObjectClass(list), "get_Item", 1);
    for (int i = 0; i < count; ++i) {
        std::array<void*, 1> args{&i};
        if (auto* item = runtime.Call(list, method, args)) visit(item);
    }
}

Object* Collection(Runtime& runtime, Object* controller, bool character) {
    auto* manager = Get(runtime, controller, "get_unitManager");
    return manager ? Get(runtime, manager, character ? "get_characters" : "get_enemies") : nullptr;
}

std::string Uid(Runtime& runtime, Object* entity) {
    return entity ? to_string(Read<unsigned>(runtime, entity, "get_instanceUid")) : "null";
}

template <typename F>
std::string TryJsonField(BattleStateView::FieldDiagnostics* diag, std::string_view callback,
                         std::optional<std::uint32_t> uid, std::string_view unit_id,
                         std::string_view field, F&& fn) {
    try {
        return fn();
    } catch (const std::exception& error) {
        if (diag) diag->Report(callback, uid, unit_id, field, error.what());
        return "null";
    }
}

template <typename F>
void TryOptional(BattleStateView::FieldDiagnostics* diag, std::string_view callback,
                 std::optional<std::uint32_t> uid, std::string_view unit_id,
                 std::string_view field, F&& fn) {
    try {
        fn();
    } catch (const std::exception& error) {
        if (diag) diag->Report(callback, uid, unit_id, field, error.what());
    }
}

std::string Buffs(Runtime& runtime, Object* unit, std::uint32_t uid, std::string_view unit_id,
                  BattleStateView::FieldDiagnostics* diag) {
    return TryJsonField(diag, "SnapshotJson", uid, unit_id, "buffs", [&] {
        auto* container = Get(runtime, unit, "get_buffContainer");
        if (!container) return std::string("null");
        auto* map = runtime.GetField<Object*>(container, "m_buffUidMap");
        if (!map) return std::string("null");
        auto* entries = runtime.GetField<Object*>(map, "_entries");
        if (!entries) return std::string("null");
        const int count = runtime.GetField<int>(map, "_count");
        std::vector<std::string> buffs;
        for (int i = 0; i < count; ++i) {
            TryOptional(diag, "SnapshotJson", uid, unit_id, "buffs.entry", [&] {
                auto* entry = runtime.ArrayGetValue(entries, i);
                if (!entry || runtime.GetField<int>(entry, "hashCode") < 0) return;
                auto* buff = runtime.GetField<Object*>(entry, "value");
                if (!buff || !Read<bool>(runtime, buff, "get_isValid")) return;
                buffs.push_back("{\"key\":" + QuoteJson(Text(runtime, Get(runtime, buff, "get_key"))) +
                    ",\"source_uid\":" + Uid(runtime, Get(runtime, buff, "get_source")) +
                    ",\"stack\":" + to_string(Read<int>(runtime, buff, "get_stackCnt")) +
                    ",\"remaining_seconds\":" + Number(Fixed(runtime, Get(runtime, buff, "get_remainingTime"))) +
                    ",\"enabled\":" + Bool(Read<bool>(runtime, buff, "get_isEnabled")) + "}");
            });
        }
        return Array(buffs);
    });
}

std::string Elements(Runtime& runtime, Object* unit, std::uint32_t uid, std::string_view unit_id,
                     BattleStateView::FieldDiagnostics* diag) {
    return TryJsonField(diag, "SnapshotJson", uid, unit_id, "elemental_damage", [&] {
        auto* values = Get(runtime, unit, "get_epArray");
        if (!values) return std::string("null");
        std::vector<std::string> ep;
        for (std::size_t i = 0; i < runtime.ArrayLength(values); ++i) {
            ep.push_back(Number(Fixed(runtime, runtime.ArrayGetValue(values, i))));
        }
        const bool recovering = Read<bool>(runtime, unit, "get_isInEpBreakRecovery");
        std::string remaining = "null";
        if (auto* controller = Get(runtime, unit, "get_epController"); recovering && controller) {
            remaining = TryJsonField(diag, "SnapshotJson", uid, unit_id, "elemental_damage.recovery_remaining_seconds", [&] {
                return Number(Fixed(runtime, runtime.GetFieldValue(controller, "m_epRecoverTotal")) -
                              Fixed(runtime, runtime.GetFieldValue(controller, "m_epRecoverElapsed")));
            });
        }
        return "{\"ep_by_type\":" + Array(ep) +
            ",\"max_ep\":" + Number(Fixed(runtime, Get(runtime, unit, "get_maxEp"))) +
            ",\"recovering\":" + Bool(recovering) +
            ",\"recovery_type\":" + to_string(Read<int>(runtime, unit, "get_epRecoveryType")) +
            ",\"recovery_remaining_seconds\":" + remaining + "}";
    });
}

std::string Abilities(Runtime& runtime, Object* unit, std::uint32_t uid, std::string_view unit_id,
                      BattleStateView::FieldDiagnostics* diag) {
    return TryJsonField(diag, "SnapshotJson", uid, unit_id, "abilities", [&] {
        std::vector<std::string> abilities;
        auto* list = runtime.GetField<Object*>(unit, "m_abilities");
        Each(runtime, list, [&](Object* ability) {
            TryOptional(diag, "SnapshotJson", uid, unit_id, "abilities.item", [&] {
                abilities.push_back("{\"uid\":" + to_string(Read<unsigned>(runtime, ability, "get_abilityUniqueId")) +
                    ",\"signal_id\":" + QuoteJson(Text(runtime, Get(runtime, ability, "get_signalId"))) +
                    ",\"cooldown\":" + Number(Fixed(runtime, Get(runtime, ability, "get_cooldown"))) +
                    ",\"remaining_seconds\":" + Number(Fixed(runtime, Get(runtime, ability, "get_remainingTime"))) +
                    ",\"ready\":" + Bool(Read<bool>(runtime, ability, "get_isReady")) +
                    ",\"casting\":" + Bool(Read<bool>(runtime, ability, "get_isCasting")) + "}");
            });
        }, "get_count");
        return Array(abilities);
    });
}

std::string EnemySkills(Runtime& runtime, Object* unit, std::uint32_t uid, std::string_view unit_id,
                        BattleStateView::FieldDiagnostics* diag) {
    return TryJsonField(diag, "SnapshotJson", uid, unit_id, "enemy_skills", [&] {
        std::vector<std::string> result;
        auto* skills = runtime.GetField<Object*>(unit, "m_allSkills");
        if (!skills) return std::string("null");
        for (std::size_t i = 0; i < runtime.ArrayLength(skills); ++i) {
            auto* skill = runtime.ArrayGetValue(skills, i);
            if (!skill) continue;
            TryOptional(diag, "SnapshotJson", uid, unit_id, "enemy_skills.item", [&] {
                auto* ability = Get(runtime, skill, "get_ability");
                auto* timer = Get(runtime, skill, "get_cooldownTimer");
                result.push_back("{\"skill_id\":" + QuoteJson(Text(runtime, Get(runtime, skill, "get_skillKey"))) +
                    ",\"ability_uid\":" + (ability ? to_string(Read<unsigned>(runtime, ability, "get_abilityUniqueId")) : "null") +
                    ",\"trigger_count\":" + to_string(runtime.GetField<int>(skill, "m_triggerCnt")) +
                    ",\"enabled\":" + Bool(Read<bool>(runtime, skill, "get_isEnabled")) +
                    ",\"used_up\":" + Bool(Read<bool>(runtime, skill, "get_isUsedUp")) +
                    ",\"cooldown\":" + (timer ? Number(Fixed(runtime, Get(runtime, timer, "get_periodTime"))) : "null") +
                    ",\"remaining_seconds\":" + (timer ? Number(Fixed(runtime, Get(runtime, timer, "get_remainingTime"))) : "null") +
                    "}");
            });
        }
        return Array(result);
    });
}

std::string RouteIndex(Runtime& runtime, Object* controller, Object* cursor,
                       std::uint32_t uid, std::string_view unit_id,
                       BattleStateView::FieldDiagnostics* diag) {
    return TryJsonField(diag, "SnapshotJson", uid, unit_id, "route_index", [&] {
        auto* route = cursor ? Get(runtime, cursor, "get_route") : nullptr;
        if (!route) return std::string("null");
        auto* map = Get(runtime, controller, "get_map");
        auto* routes = map ? runtime.GetField<Object*>(map, "m_routes") : nullptr;
        if (routes) {
            for (std::size_t i = 0; i < runtime.ArrayLength(routes); ++i) {
                if (runtime.ArrayGetValue(routes, i) == route) return to_string(i);
            }
        }
        return std::string("null");
    });
}
}  // namespace

BattleStateView::Unit BattleStateView::ReadUnit(Object* unit, bool character, bool friendly,
                                                  FieldDiagnostics* diag, ReadMode mode) const {
    auto& r = runtime_;
    Unit result{};
    const bool full = mode == ReadMode::Full;
    result.uid = Read<unsigned>(r, unit, "get_instanceUid");
    result.id = Text(r, Get(r, unit, "get_id"));
    result.kind = character ? "operator" : "enemy";
    TryOptional(diag, "ReadUnit", result.uid, result.id, "kind", [&] {
        if (character) result.kind = Kind(r, Get(r, unit, "get_data"));
    });
    if (full) result.max_hp = Fixed(r, Get(r, unit, "get_maxHp"));
    if (mode != ReadMode::Events) TryOptional(diag, "ReadUnit", result.uid, result.id, "position", [&] {
        const auto world = Read<native::Vector3>(r, unit, "get_worldPosition");
        const auto grid = Read<native::GridPosition>(r, unit, "get_gridPosition");
        result.world_x = world.x;
        result.world_y = world.y;
        result.row = grid.row;
        result.col = grid.col;
    });
    if (full || !character) TryOptional(diag, "ReadUnit", result.uid, result.id, "finish_reason", [&] {
        result.finish_reason = Read<int>(r, unit, "get_finishReason");
    });
    if (full || result.finish_reason == 1) result.hp = Fixed(r, Get(r, unit, "get_hp"));
    result.friendly = friendly;
    if (character && !full && result.kind != "operator") return result;
    if (character && full) {
        TryOptional(diag, "ReadUnit", result.uid, result.id, "skill_active", [&] {
            bool active = Read<bool>(r, unit, "get_isInSkillState");
            if (auto* skill = Get(r, unit, "get_skill")) {
                active = active || Read<bool>(r, skill, "get_isAffecting");
            }
            result.skill_active = active;
        });
    } else if (!character) {
        TryOptional(diag, "ReadUnit", result.uid, result.id, "mode_index", [&] {
            result.mode_index = Read<int>(r, unit, "get_currentModeIndex");
        });
    }
    if (!full && !character && !Read<bool>(r, unit, "get_isBoss")) return result;
    static constexpr std::pair<std::string_view, std::string_view> flags[] = {
        {"stunned", "get_isStunned"}, {"frozen", "get_isFrozen"}, {"cold", "get_isCold"},
        {"bound", "get_isGroundBound"}, {"sleeping", "get_isSleeping"}, {"silenced", "get_isSilenced"},
        {"palsy", "get_isPalsy"}, {"feared", "get_isFeared"}, {"hidden", "get_isHidden"},
        {"camouflage", "get_isCamouflage"}, {"invincible", "get_isInvincible"},
        {"target_free", "get_isTargetFree"}, {"reborn", "get_isInRebornState"},
    };
    for (const auto& [key, getter] : flags) {
        TryOptional(diag, "ReadUnit", result.uid, result.id, key, [&] {
            if (Read<bool>(r, unit, getter)) result.abnormal_flags.emplace(key);
        });
    }
    return result;
}

std::vector<BattleStateView::Unit> BattleStateView::EventUnits(bool character, bool sample_position, FieldDiagnostics* diag) const {
    const auto mode = sample_position ? ReadMode::EventsWithPosition : ReadMode::Events;
    std::vector<Unit> result;
    auto* type = runtime_.FindClass("Torappu.Battle", character ? "Character" : "Enemy");
    for (bool friendly : {true, false}) {
        TryOptional(diag, "Units", std::nullopt, "", character ? "characters" : "enemies", [&] {
            Each(runtime_, Collection(runtime_, controller_, friendly), [&](Object* unit) {
                try {
                    if (runtime_.IsInstance(unit, type)) result.push_back(ReadUnit(unit, character, friendly, diag, mode));
                } catch (const std::exception& error) {
                    std::optional<std::uint32_t> uid;
                    std::string id;
                    try { uid = Read<unsigned>(runtime_, unit, "get_instanceUid"); } catch (...) {}
                    try { id = Text(runtime_, Get(runtime_, unit, "get_id")); } catch (...) {}
                    if (diag) diag->Report("Units", uid, id, "unit", error.what());
                }
            }, "get_count");
        });
    }
    return result;
}

BattleStateView::GlobalState BattleStateView::ReadGlobal() const {
    auto& r = runtime_;
    const auto frame = inspection_.ReadFrame(r, controller_);
    int side = Side(r);
    std::array<void*, 1> args{&side};
    const auto counter = [&](MethodId method) {
        return Value<std::int32_t>(r, r.Call(controller_, r.FindBoundMethod(method), args));
    };
    const float period = Read<float>(r, controller_, "get_costTimerPeriodTime");
    const bool locked = Read<bool>(r, controller_, "get_isCostLocked");
    GlobalState state{};
    state.frame = frame.number;
    state.elapsed_seconds = frame.elapsed_seconds;
    state.cost = counter(MethodId::GetCost);
    state.max_cost = counter(MethodId::GetMaxCost);
    state.cost_timer_period_seconds = period;
    state.cost_locked = locked;
    if (locked) state.cost_rate = 0.0f;
    else if (period > 0.0f) state.cost_rate = 1.0f / period;
    state.life_point = counter(MethodId::GetLifePoint);
    state.temp_life_point = counter(MethodId::GetTempLifePoint);
    state.max_life_point = Read<std::int32_t>(r, controller_, "get_maxLifePoint");
    state.remaining_enemies = Read<std::int32_t>(r, controller_, "get_remainingEnemiesCnt");
    state.remaining_deploy_limit = counter(MethodId::GetRemainingCharacterCnt);
    state.active_wave = frame.active_wave;
    state.paused = frame.paused;
    return state;
}

BattleStateView::UnitDetail BattleStateView::ReadUnitDetail(Object* unit, bool character, bool friendly,
                                                              FieldDiagnostics* diag) const {
    auto& r = runtime_;
    UnitDetail detail{};
    detail.base = ReadUnit(unit, character, friendly, diag);
    const auto uid = detail.base.uid;
    const auto& unit_id = detail.base.id;
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "direction", [&] {
        const int dir = Read<int>(r, unit, "get_direction");
        static constexpr std::string_view directions[]{"up", "right", "down", "left"};
        if (dir >= 0 && dir < 4) detail.direction = std::string(directions[dir]);
    });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "shield", [&] { detail.shield = Fixed(r, Get(r, unit, "get_shieldToShow")); });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "barrier", [&] { detail.barrier = Fixed(r, Get(r, unit, "get_es")); });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "atk", [&] { detail.atk = Fixed(r, Get(r, unit, "get_atk")); });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "def", [&] { detail.def = Fixed(r, Get(r, unit, "get_def")); });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "magic_res", [&] { detail.magic_res = Fixed(r, Get(r, unit, "get_magicResistance")); });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "attack_speed", [&] { detail.attack_speed = Fixed(r, Get(r, unit, "get_attackSpeed")); });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "move_speed", [&] { detail.move_speed = Read<float>(r, unit, "get_moveSpeed"); });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "block_cnt", [&] { detail.block_cnt = Read<int>(r, unit, "get_blockCnt"); });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "taunt_level", [&] { detail.taunt_level = Read<int>(r, unit, "get_tauntLevel"); });
    detail.is_invincible = detail.base.abnormal_flags.contains("invincible");
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "attack_range_tiles", [&] {
        if (auto* range = Get(r, unit, "get_attackRangeTiles")) {
            detail.has_attack_range = true;
            Each(r, range, [&](Object* tile) {
                const auto pos = Read<native::GridPosition>(r, tile, "get_gridPosition");
                detail.attack_range_tiles.emplace_back(pos.row, pos.col);
            });
        }
    });
    if (!character) {
        TryOptional(diag, "ReadUnitDetail", uid, unit_id, "enemy_fields", [&] {
            auto* cursor = Get(r, unit, "get_moveCursor");
            auto* blocker = Get(r, unit, "get_blocker");
            detail.is_boss = Read<bool>(r, unit, "get_isBoss");
            detail.weight = Read<int>(r, unit, "get_massLevel");
            detail.is_transitioning = detail.base.abnormal_flags.contains("reborn");
            detail.is_blocking = blocker != nullptr;
            if (blocker) detail.blocked_by_uid = Read<unsigned>(r, blocker, "get_instanceUid");
            if (cursor) detail.distance_to_exit = Read<float>(r, cursor, "get_distToExit");
        });
        return detail;
    }
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "blocked_enemy_uids", [&] {
        Each(r, Get(r, unit, "get_blockedEnemies"), [&](Object* enemy) {
            detail.blocked_enemy_uids.push_back(Read<unsigned>(r, enemy, "get_instanceUid"));
        });
    });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "card_uid", [&] {
        detail.card_uid = Read<unsigned>(r, unit, "get_cardUid");
        detail.predefined = Read<bool>(r, unit, "get_isBuiltPredefined");
    });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "owner_uid", [&] {
        const auto host = Read<unsigned>(r, unit, "get_tokenOrHostUid");
        if ((detail.base.kind == "token" || detail.base.kind == "trap") && host != 0 && host != detail.card_uid) {
            detail.owner_card_uid = host;
            auto* char_type = r.FindClass("Torappu.Battle", "Character");
            for (bool f : {true, false}) {
                Each(r, Collection(r, controller_, f), [&](Object* candidate) {
                    if (detail.owner_uid || !r.IsInstance(candidate, char_type)) return;
                    const auto cand_uid = Read<unsigned>(r, candidate, "get_instanceUid");
                    if (cand_uid != detail.base.uid && Read<unsigned>(r, candidate, "get_cardUid") == host) {
                        detail.owner_uid = cand_uid;
                    }
                }, "get_count");
                if (detail.owner_uid) break;
            }
        }
    });
    TryOptional(diag, "ReadUnitDetail", uid, unit_id, "skill", [&] {
        auto* skill = Get(r, unit, "get_skill");
        if (!skill) return;
        detail.has_skill = true;
        TryOptional(diag, "ReadUnitDetail", uid, unit_id, "skill_id", [&] {
            auto* data = Get(r, skill, "get_data");
            auto* id = data ? r.GetField<Object*>(data, "skillId") : nullptr;
            if (id) detail.skill_id = Text(r, id);
        });
        bool unit_alive = (detail.base.finish_reason == 0);
        TryOptional(diag, "ReadUnitDetail", uid, unit_id, "alive", [&] {
            unit_alive = unit_alive && Read<bool>(r, unit, "get_alive");
        });
        detail.sp = Fixed(r, Get(r, unit, "get_sp"));
        detail.max_sp = Read<int>(r, unit, "get_maxSp");
        if (!unit_alive) {
            detail.skill_state = "ended";
            detail.can_trigger_skill = false;
            detail.can_retrigger_skill = false;
            detail.can_manual_stop = false;
            return;
        }
        int side = Side(r);
        std::array<void*, 1> args{&side};
        const bool trigger = Value<bool>(
            r, r.Call(skill, r.FindBoundMethod(MethodId::SkillIsOpTriggerable), args));
        const bool active = detail.base.skill_active.value_or(false);
        const bool retrigger = active && Value<bool>(r, r.Call(skill, "IsOpRetriggerable", args));
        const bool ready = Fixed(r, Get(r, skill, "get_progressToReady")) >= 1.0f;
        const bool locked = !Read<bool>(r, skill, "get_ownerSkillActivatable");
        detail.skill_state = active ? "active" : trigger ? "ready" : locked ? "lock" : ready ? "ready" : "charging";
        detail.skill_remaining_seconds = Fixed(r, Get(r, skill, "get_remainingTime"));
        detail.skill_remaining_progress = Fixed(r, Get(r, skill, "get_remainingProgress"));
        detail.skill_charges = Read<int>(r, skill, "get_availableCnt");
        detail.skill_trigger_count = Read<int>(r, skill, "get_triggerCnt");
        detail.skill_is_used_up = Read<bool>(r, skill, "get_isUsedUp");
        detail.can_trigger_skill = trigger;
        detail.can_retrigger_skill = retrigger;
        detail.can_manual_stop = Read<bool>(r, skill, "IsSuspendable");
        TryOptional(diag, "ReadUnitDetail", uid, unit_id, "skill_ammo", [&] {
            auto* ammo_type = r.FindClass("Torappu.Battle", "CastSkillWithLimitTimes");
            if (ammo_type && r.IsInstance(skill, ammo_type)) {
                detail.skill_is_ammo = true;
                detail.skill_ammo = Read<int>(r, skill, "get_remainingCount");
                detail.skill_max_ammo = Read<int>(r, skill, "get_maxCount");
            }
        });
        TryOptional(diag, "ReadUnitDetail", uid, unit_id, "skill_overload", [&] {
            detail.skill_is_overload = Read<bool>(r, skill, "get_isOverloadSkill");
            detail.skill_is_overloaded = Read<bool>(r, skill, "get_isOverloaded");
            if (detail.skill_is_overload) {
                detail.skill_overload_ratio = Fixed(r, Get(r, skill, "get_overloadRatio"));
                detail.skill_overload_remaining_progress = Fixed(r, Get(r, skill, "get_remainingOverloadProgress"));
            }
        });
        TryOptional(diag, "ReadUnitDetail", uid, unit_id, "skill_chant", [&] {
            detail.skill_has_chant = Read<bool>(r, skill, "get_hasChant");
            detail.skill_in_chant = Read<bool>(r, skill, "get_isInChant");
            if (detail.skill_has_chant) {
                detail.skill_chant_progress = Read<float>(r, skill, "get_chantProgress");
            }
        });
        TryOptional(diag, "ReadUnitDetail", uid, unit_id, "skill_toggled", [&] {
            auto* toggle_type = r.FindClass("Torappu.Battle", "ToggleSkill");
            if (toggle_type && r.IsInstance(skill, toggle_type)) {
                detail.skill_toggled = Read<bool>(r, skill, "get_toggled");
            }
        });
    });
    return detail;
}

std::vector<BattleStateView::UnitDetail> BattleStateView::UnitDetails(bool character) const {
    std::vector<UnitDetail> result;
    auto* type = runtime_.FindClass("Torappu.Battle", character ? "Character" : "Enemy");
    const std::string_view alive_getter = character ? "get_alive" : "get_isAlive";
    for (bool friendly : {true, false}) {
        Each(runtime_, Collection(runtime_, controller_, friendly), [&](Object* unit) {
            if (runtime_.IsInstance(unit, type) && Read<bool>(runtime_, unit, alive_getter)) {
                result.push_back(ReadUnitDetail(unit, character, friendly));
            }
        }, "get_count");
    }
    return result;
}

std::optional<BattleStateView::UnitDetail> BattleStateView::FindUnit(
        bool character, std::optional<std::uint32_t> uid, std::string_view id) const {
    auto* type = runtime_.FindClass("Torappu.Battle", character ? "Character" : "Enemy");
    const std::string_view alive_getter = character ? "get_alive" : "get_isAlive";
    std::optional<UnitDetail> found;
    for (bool friendly : {true, false}) {
        Each(runtime_, Collection(runtime_, controller_, friendly), [&](Object* unit) {
            if (found || !runtime_.IsInstance(unit, type) || !Read<bool>(runtime_, unit, alive_getter)) return;
            if (uid && Read<unsigned>(runtime_, unit, "get_instanceUid") != *uid) return;
            if (!uid && Text(runtime_, Get(runtime_, unit, "get_id")) != id) return;
            found = ReadUnitDetail(unit, character, friendly);
        }, "get_count");
        if (found) break;
    }
    return found;
}

std::vector<BattleStateView::CardState> BattleStateView::CardStates() const {
    auto& r = runtime_;
    int side = Side(r);
    std::array<void*, 1> args{&side};
    auto* deck = r.Call(controller_, r.FindBoundMethod(MethodId::GetSideDeck), args);
    auto* cards = deck ? Get(r, deck, "get_cards") : nullptr;
    std::vector<CardState> result;
    if (!cards) return result;
    for (std::size_t i = 0; i < r.ArrayLength(cards); ++i) {
        auto* card = r.ArrayGetValue(cards, i);
        if (!card) continue;
        CardState item{};
        item.card_uid = Read<unsigned>(r, card, "get_uniqueId");
        item.id = Text(r, Get(r, card, "get_key"));
        item.kind = Kind(r, Get(r, card, "get_data"));
        item.cost = Read<std::int32_t>(r, card, "get_cost");
        item.in_hand = Read<bool>(r, card, "get_isInHand");
        item.ready_to_spawn = Read<bool>(r, card, "get_readyToSpawn");
        item.respawn_remaining_seconds = Fixed(r, Get(r, card, "get_respawnRemainingTime"));
        item.remaining_count = Read<std::int32_t>(r, card, "get_remainingCnt");
        item.occupies_deploy_limit = !Read<bool>(r, card, "get_dontOccupyDeployCnt");
        result.push_back(std::move(item));
    }
    return result;
}

std::vector<BattleStateView::DeviceState> BattleStateView::DeviceStates() const {
    auto& r = runtime_;
    std::vector<DeviceState> result;
    auto* char_type = r.FindClass("Torappu.Battle", "Character");
    auto* trap_type = r.FindClass("Torappu.Battle", "Trap");
    for (bool friendly : {true, false}) {
        Each(r, Collection(r, controller_, friendly), [&](Object* unit) {
            if (!r.IsInstance(unit, char_type) || !Read<bool>(r, unit, "get_alive")) return;
            if (!r.IsInstance(unit, trap_type) && Kind(r, Get(r, unit, "get_data")) != "trap") return;
            auto* skill = Get(r, unit, "get_skill");
            int side = Side(r);
            std::array<void*, 1> args{&side};
            const bool trigger = friendly && skill &&
                Value<bool>(r, r.Call(skill, r.FindBoundMethod(MethodId::SkillIsOpTriggerable), args));
            const auto pos = Read<native::GridPosition>(r, unit, "get_gridPosition");
            DeviceState item{};
            item.instance_uid = Read<unsigned>(r, unit, "get_instanceUid");
            item.id = Text(r, Get(r, unit, "get_id"));
            item.kind = "trap";
            item.collection = friendly ? "character" : "enemy";
            item.row = pos.row;
            item.col = pos.col;
            item.predefined = Read<bool>(r, unit, "get_isBuiltPredefined");
            item.interactable = trigger;
            item.active = Read<bool>(r, unit, "get_isInSkillState") ||
                (skill && Read<bool>(r, skill, "get_isAffecting"));
            if (skill) {
                item.sp = Fixed(r, Get(r, unit, "get_sp"));
                item.charge = Read<int>(r, skill, "get_availableCnt");
            }
            result.push_back(std::move(item));
        }, "get_count");
    }
    return result;
}

std::string BattleStateView::GlobalFields(FieldDiagnostics* diag) const {
    try {
        const auto g = ReadGlobal();
        return ",\"cost\":" + to_string(g.cost) +
            ",\"max_cost\":" + to_string(g.max_cost) +
            ",\"cost_rate\":" + (g.cost_rate ? Number(*g.cost_rate) : "null") +
            ",\"cost_timer_period_seconds\":" + Number(g.cost_timer_period_seconds) +
            ",\"life_point\":" + to_string(g.life_point) +
            ",\"temp_life_point\":" + to_string(g.temp_life_point) +
            ",\"max_life_point\":" + to_string(g.max_life_point) +
            ",\"remaining_enemies\":" + to_string(g.remaining_enemies) +
            ",\"remaining_deploy_limit\":" + to_string(g.remaining_deploy_limit);
    } catch (const std::exception& error) {
        if (diag) diag->Report("SnapshotJson", std::nullopt, "", "global", error.what());
        return ",\"cost\":null,\"max_cost\":null,\"cost_rate\":null,\"cost_timer_period_seconds\":null,"
            "\"life_point\":null,\"temp_life_point\":null,\"max_life_point\":null,"
            "\"remaining_enemies\":null,\"remaining_deploy_limit\":null";
    }
}

std::string BattleStateView::UnitFields(Object* unit, bool character, FieldDiagnostics* diag) const {
    auto& r = runtime_;
    const auto d = ReadUnitDetail(unit, character, character, diag);
    const auto uid = d.base.uid;
    const auto& unit_id = d.base.id;
    std::vector<std::string> flags, tiles, targets;
    for (const auto& flag : d.base.abnormal_flags) flags.push_back(QuoteJson(flag));
    for (const auto& [row, col] : d.attack_range_tiles) {
        tiles.push_back("{\"row\":" + to_string(row) + ",\"col\":" + to_string(col) + "}");
    }
    TryOptional(diag, "SnapshotJson", uid, unit_id, "current_target_uids", [&] {
        if (auto* trigger = Get(r, unit, "get_attackTrigger")) {
            if (auto* target = Get(r, trigger, "get_target")) targets.push_back(Uid(r, target));
        }
    });
    std::string radius = "null";
    if (!character) {
        radius = TryJsonField(diag, "SnapshotJson", uid, unit_id, "attack_range_radius", [&] {
            auto* mode = Get(r, unit, "get_currentMode");
            if (!mode) return std::string("null");
            std::array<void*, 1> args{mode};
            return Number(Value<float>(r, r.Call(unit, "GetModeRangeRadius", args)));
        });
    }
    std::string range_id_json = TryJsonField(diag, "SnapshotJson", uid, unit_id, "attack_range_id", [&] {
        auto* attack = Get(r, unit, "get_attack");
        auto* range_id = attack ? Get(r, attack, "get_rangeId") : nullptr;
        return range_id ? QuoteJson(Text(r, range_id)) : std::string("null");
    });
    std::string fields = ",\"kind\":" + QuoteJson(d.base.kind) +
        ",\"world_x\":" + Number(d.base.world_x) + ",\"world_y\":" + Number(d.base.world_y) +
        ",\"row\":" + to_string(d.base.row) + ",\"col\":" + to_string(d.base.col) +
        ",\"direction\":" + (d.direction.empty() ? "null" : QuoteJson(d.direction)) +
        ",\"finish_reason\":" + to_string(d.base.finish_reason) +
        ",\"attack_range_id\":" + range_id_json +
        ",\"attack_range_radius\":" + radius +
        ",\"attack_range_tiles\":" + (d.has_attack_range ? Array(tiles) : "null") +
        ",\"current_target_uids\":" + Array(targets) +
        ",\"shield\":" + Number(d.shield) +
        ",\"barrier\":" + Number(d.barrier) +
        ",\"atk\":" + Number(d.atk) +
        ",\"def\":" + Number(d.def) +
        ",\"magic_res\":" + Number(d.magic_res) +
        ",\"attack_speed\":" + Number(d.attack_speed) +
        ",\"move_speed\":" + Number(d.move_speed) +
        ",\"block_cnt\":" + to_string(d.block_cnt) +
        ",\"taunt_level\":" + to_string(d.taunt_level) +
        ",\"is_invincible\":" + Bool(d.is_invincible) +
        ",\"abnormal_flags\":" + Array(flags) +
        ",\"elemental_damage\":" + Elements(r, unit, uid, unit_id, diag) +
        ",\"buffs\":" + Buffs(r, unit, uid, unit_id, diag);
    if (!character) {
        std::string route_json = "null";
        std::string cursor_json = "null";
        TryOptional(diag, "SnapshotJson", uid, unit_id, "moveCursor", [&] {
            auto* cursor = Get(r, unit, "get_moveCursor");
            route_json = RouteIndex(r, controller_, cursor, uid, unit_id, diag);
            if (cursor) cursor_json = to_string(Read<int>(r, cursor, "get_cursorIndex"));
        });
        return fields + ",\"is_boss\":" + Bool(d.is_boss) +
            ",\"weight\":" + to_string(d.weight) +
            ",\"mode_index\":" + to_string(d.base.mode_index.value_or(0)) +
            ",\"is_transitioning\":" + Bool(d.is_transitioning) +
            ",\"route_index\":" + route_json +
            ",\"cursor_index\":" + cursor_json +
            ",\"distance_to_exit\":" + (d.distance_to_exit ? Number(*d.distance_to_exit) : "null") +
            ",\"is_blocking\":" + Bool(d.is_blocking) +
            ",\"blocked_by_uid\":" + (d.blocked_by_uid ? to_string(*d.blocked_by_uid) : "null") +
            ",\"enemy_skills\":" + EnemySkills(r, unit, uid, unit_id, diag) +
            ",\"abilities\":" + Abilities(r, unit, uid, unit_id, diag);
    }
    std::vector<std::string> blocked;
    for (const auto blocked_uid : d.blocked_enemy_uids) blocked.push_back(to_string(blocked_uid));
    fields += ",\"blocked_enemy_uids\":" + Array(blocked) +
        ",\"card_uid\":" + to_string(d.card_uid) +
        ",\"owner_uid\":" + (d.owner_uid ? to_string(*d.owner_uid) : "null") +
        ",\"owner_card_uid\":" + (d.owner_card_uid ? to_string(*d.owner_card_uid) : "null") +
        ",\"predefined\":" + Bool(d.predefined) +
        ",\"skill_active\":" + Bool(d.base.skill_active.value_or(false));
    if (!d.has_skill) {
        return fields + ",\"skill_id\":null,\"sp\":null,\"max_sp\":null,\"skill_state\":null,"
            "\"skill_remaining_seconds\":null,\"skill_remaining_progress\":null,\"skill_charges\":null,"
            "\"skill_trigger_count\":null,\"skill_is_used_up\":false,"
            "\"can_trigger_skill\":false,\"can_retrigger_skill\":false,\"can_manual_stop\":false,"
            "\"skill_is_ammo\":false,\"skill_ammo\":null,\"skill_max_ammo\":null,"
            "\"skill_is_overload\":false,\"skill_is_overloaded\":false,"
            "\"skill_overload_ratio\":null,\"skill_overload_remaining_progress\":null,"
            "\"skill_has_chant\":false,\"skill_in_chant\":false,\"skill_chant_progress\":null,"
            "\"skill_toggled\":null";
    }
    return fields + ",\"skill_id\":" + (d.skill_id.empty() ? "null" : QuoteJson(d.skill_id)) +
        ",\"sp\":" + (d.sp ? Number(*d.sp) : "null") +
        ",\"max_sp\":" + (d.max_sp ? to_string(*d.max_sp) : "null") +
        ",\"skill_state\":" + QuoteJson(d.skill_state) +
        ",\"skill_remaining_seconds\":" + (d.skill_remaining_seconds ? Number(*d.skill_remaining_seconds) : "null") +
        ",\"skill_remaining_progress\":" + (d.skill_remaining_progress ? Number(*d.skill_remaining_progress) : "null") +
        ",\"skill_charges\":" + (d.skill_charges ? to_string(*d.skill_charges) : "null") +
        ",\"skill_trigger_count\":" + (d.skill_trigger_count ? to_string(*d.skill_trigger_count) : "null") +
        ",\"skill_is_used_up\":" + Bool(d.skill_is_used_up) +
        ",\"can_trigger_skill\":" + Bool(d.can_trigger_skill) +
        ",\"can_retrigger_skill\":" + Bool(d.can_retrigger_skill) +
        ",\"can_manual_stop\":" + Bool(d.can_manual_stop) +
        ",\"skill_is_ammo\":" + Bool(d.skill_is_ammo) +
        ",\"skill_ammo\":" + (d.skill_ammo ? to_string(*d.skill_ammo) : "null") +
        ",\"skill_max_ammo\":" + (d.skill_max_ammo ? to_string(*d.skill_max_ammo) : "null") +
        ",\"skill_is_overload\":" + Bool(d.skill_is_overload) +
        ",\"skill_is_overloaded\":" + Bool(d.skill_is_overloaded) +
        ",\"skill_overload_ratio\":" + (d.skill_overload_ratio ? Number(*d.skill_overload_ratio) : "null") +
        ",\"skill_overload_remaining_progress\":" +
            (d.skill_overload_remaining_progress ? Number(*d.skill_overload_remaining_progress) : "null") +
        ",\"skill_has_chant\":" + Bool(d.skill_has_chant) +
        ",\"skill_in_chant\":" + Bool(d.skill_in_chant) +
        ",\"skill_chant_progress\":" + (d.skill_chant_progress ? Number(*d.skill_chant_progress) : "null") +
        ",\"skill_toggled\":" + (d.skill_toggled ? Bool(*d.skill_toggled) : "null");
}

std::vector<std::string> BattleStateView::Cards(FieldDiagnostics* diag) const {
    std::vector<std::string> result;
    TryOptional(diag, "SnapshotJson", std::nullopt, "", "cards", [&] {
        for (const auto& c : CardStates()) {
            result.push_back("{\"card_uid\":" + to_string(c.card_uid) +
                ",\"id\":" + QuoteJson(c.id) +
                ",\"kind\":" + QuoteJson(c.kind) +
                ",\"cost\":" + to_string(c.cost) +
                ",\"in_hand\":" + Bool(c.in_hand) +
                ",\"ready_to_spawn\":" + Bool(c.ready_to_spawn) +
                ",\"respawn_remaining_seconds\":" + Number(c.respawn_remaining_seconds) +
                ",\"remaining_count\":" + to_string(c.remaining_count) +
                ",\"occupies_deploy_limit\":" + Bool(c.occupies_deploy_limit) + "}");
        }
    });
    return result;
}

std::vector<std::string> BattleStateView::Devices(FieldDiagnostics* diag) const {
    auto& r = runtime_;
    std::vector<std::string> result;
    auto* char_type = r.FindClass("Torappu.Battle", "Character");
    auto* trap_type = r.FindClass("Torappu.Battle", "Trap");
    for (bool friendly : {true, false}) {
        TryOptional(diag, "SnapshotJson", std::nullopt, "", "devices", [&] {
            Each(r, Collection(r, controller_, friendly), [&](Object* unit) {
                try {
                    if (!r.IsInstance(unit, char_type)) return;
                    if (!r.IsInstance(unit, trap_type) && Kind(r, Get(r, unit, "get_data")) != "trap") return;
                    auto* skill = Get(r, unit, "get_skill");
                    int side = Side(r);
                    std::array<void*, 1> args{&side};
                    bool alive = Read<int>(r, unit, "get_finishReason") == 0 && Read<bool>(r, unit, "get_alive");
                    bool trigger = friendly && alive && skill &&
                        Value<bool>(r, r.Call(skill, r.FindBoundMethod(MethodId::SkillIsOpTriggerable), args));
                    result.push_back("{\"instance_uid\":" + Uid(r, unit) +
                        ",\"id\":" + QuoteJson(Text(r, Get(r, unit, "get_id"))) +
                        ",\"kind\":\"trap\",\"collection\":" + QuoteJson(friendly ? "character" : "enemy") +
                        "," + Grid(r, unit) +
                        ",\"predefined\":" + Bool(Read<bool>(r, unit, "get_isBuiltPredefined")) +
                        ",\"interactable\":" + Bool(trigger) +
                        ",\"active\":" + Bool(Read<bool>(r, unit, "get_isInSkillState") ||
                            (skill && Read<bool>(r, skill, "get_isAffecting"))) +
                        ",\"sp\":" + (skill ? Number(Fixed(r, Get(r, unit, "get_sp"))) : "null") +
                        ",\"charge\":" + (skill ? to_string(Read<int>(r, skill, "get_availableCnt")) : "null") +
                        ",\"cooldown\":null}");
                } catch (const std::exception& error) {
                    if (diag) diag->Report("SnapshotJson", std::nullopt, "", "devices.trap", error.what());
                }
            }, "get_count");
        });
    }
    TryOptional(diag, "SnapshotJson", std::nullopt, "", "devices.tiles", [&] {
        auto* map = Get(r, controller_, "get_map");
        if (map) Each(r, Get(r, map, "get_tiles"), [&](Object* tile) {
            TryOptional(diag, "SnapshotJson", std::nullopt, "", "devices.tile", [&] {
                if (!Read<bool>(r, tile, "get_isFunctional") && !Read<bool>(r, tile, "get_triggerable")) return;
                result.push_back("{\"instance_uid\":" + Uid(r, tile) +
                    ",\"id\":" + QuoteJson(Text(r, Get(r, tile, "get_tileKey"))) +
                    ",\"kind\":\"tile\"," + Grid(r, tile) +
                    ",\"triggerable\":" + Bool(Read<bool>(r, tile, "get_triggerable")) +
                    ",\"trigger_count\":" + to_string(r.GetField<int>(tile, "m_triggerCnt")) +
                    ",\"max_trigger_count\":" + to_string(Read<int>(r, tile, "get_maxTriggerCnt")) + "}");
            });
        });
    });
    return result;
}

std::string BattleStateView::SnapshotJson(FieldDiagnostics* diag) const {
    auto& r = runtime_;
    const auto frame = inspection_.ReadFrame(r, controller_);
    std::string result = "{\"frame\":" + to_string(frame.number) +
        ",\"elapsed_seconds\":" + Number(frame.elapsed_seconds) +
        ",\"paused\":" + Bool(frame.paused) +
        ",\"active_wave\":" + (frame.active_wave ? to_string(*frame.active_wave) : "null") + GlobalFields(diag);
    auto* char_type = r.FindClass("Torappu.Battle", "Character");
    auto* enemy_type = r.FindClass("Torappu.Battle", "Enemy");
    for (bool character : {true, false}) {
        std::vector<std::string> rows;
        TryOptional(diag, "SnapshotJson", std::nullopt, "", character ? "characters" : "enemies", [&] {
            Each(r, Collection(r, controller_, character), [&](Object* unit) {
                try {
                    const bool is_char = r.IsInstance(unit, char_type);
                    if (!is_char && !r.IsInstance(unit, enemy_type)) return;
                    rows.push_back("{\"instance_uid\":" + Uid(r, unit) +
                        ",\"id\":" + QuoteJson(Text(r, Get(r, unit, "get_id"))) +
                        ",\"hp\":" + Number(Fixed(r, Get(r, unit, "get_hp"))) +
                        ",\"max_hp\":" + Number(Fixed(r, Get(r, unit, "get_maxHp"))) +
                        UnitFields(unit, is_char, diag) + "}");
                } catch (const std::exception& error) {
                    std::optional<std::uint32_t> uid;
                    std::string id;
                    try { uid = Read<unsigned>(r, unit, "get_instanceUid"); } catch (...) {}
                    try { id = Text(r, Get(r, unit, "get_id")); } catch (...) {}
                    if (diag) diag->Report("SnapshotJson", uid, id, character ? "character" : "enemy", error.what());
                }
            }, "get_count");
        });
        result += character ? ",\"characters\":" : ",\"enemies\":";
        result += Array(rows);
    }
    return result + ",\"cards\":" + Array(Cards(diag)) + ",\"devices\":" + Array(Devices(diag)) + "}";
}
std::optional<BattleStateView::TileState> BattleStateView::Tile(int row, int col) const {
    auto& r = runtime_;
    auto* map = Get(r, controller_, "get_map");
    if (!map || row < 0 || col < 0 || row >= Read<int>(r, map, "get_height") ||
            col >= Read<int>(r, map, "get_width")) return std::nullopt;
    std::array<void*, 2> args{&row, &col};
    auto* tile = r.Call(map, r.FindBoundMethod(MethodId::GetMapTile), args);
    if (!tile) return std::nullopt;
    const int type = Read<int>(r, tile, "get_buildableType");
    constexpr const char* types[] = {"NONE", "MELEE", "RANGED", "ALL"};
    TileState state{row, col, Text(r, Get(r, tile, "get_tileKey")),
        type >= 0 && type <= 3 ? types[type] : "UNKNOWN", false, {}, {}};
    if (auto* unit = Get(r, tile, "GetCharacter")) state.occupant = Read<std::uint32_t>(r, unit, "get_instanceUid");
    const bool blocked = Read<bool>(r, tile, "get_blockManuallySpawn");
    const bool hidden = Read<bool>(r, tile, "get_isHidden");
    if (blocked) state.effects.push_back("block_manually_spawn");
    if (hidden) state.effects.push_back("hidden");
    if (Read<bool>(r, tile, "get_hasEffectHolder")) state.effects.push_back("has_effect_holder");
    state.deployable = type > 0 && type <= 3 && !blocked && !hidden && !state.occupant;
    return state;
}

}  // namespace ark
