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

std::string Buffs(Runtime& runtime, Object* unit) {
    auto* container = Get(runtime, unit, "get_buffContainer");
    if (!container) return "null";
    auto* map = runtime.GetField<Object*>(container, "m_buffUidMap");
    if (!map) return "null";
    auto* entries = runtime.GetField<Object*>(map, "_entries");
    const int count = runtime.GetField<int>(map, "_count");
    std::vector<std::string> buffs;
    for (int i = 0; i < count; ++i) {
        auto* entry = runtime.ArrayGetValue(entries, i);
        if (runtime.GetField<int>(entry, "hashCode") < 0) continue;
        auto* buff = runtime.GetField<Object*>(entry, "value");
        if (!buff || !Read<bool>(runtime, buff, "get_isValid")) continue;
        buffs.push_back("{\"key\":" + QuoteJson(Text(runtime, Get(runtime, buff, "get_key"))) +
            ",\"source_uid\":" + Uid(runtime, Get(runtime, buff, "get_source")) +
            ",\"stack\":" + to_string(Read<int>(runtime, buff, "get_stackCnt")) +
            ",\"remaining_seconds\":" + Number(Fixed(runtime, Get(runtime, buff, "get_remainingTime"))) +
            ",\"enabled\":" + Bool(Read<bool>(runtime, buff, "get_isEnabled")) + "}");
    }
    return Array(buffs);
}

std::string Elements(Runtime& runtime, Object* unit) {
    auto* values = Get(runtime, unit, "get_epArray");
    if (!values) return "null";
    std::vector<std::string> ep;
    for (std::size_t i = 0; i < runtime.ArrayLength(values); ++i) {
        ep.push_back(Number(Fixed(runtime, runtime.ArrayGetValue(values, i))));
    }
    const bool recovering = Read<bool>(runtime, unit, "get_isInEpBreakRecovery");
    std::string remaining = "null";
    if (auto* controller = Get(runtime, unit, "get_epController"); recovering && controller) {
        remaining = Number(Fixed(runtime, runtime.GetFieldValue(controller, "m_epRecoverTotal")) -
                           Fixed(runtime, runtime.GetFieldValue(controller, "m_epRecoverElapsed")));
    }
    return "{\"ep_by_type\":" + Array(ep) +
        ",\"max_ep\":" + Number(Fixed(runtime, Get(runtime, unit, "get_maxEp"))) +
        ",\"recovering\":" + Bool(recovering) +
        ",\"recovery_type\":" + to_string(Read<int>(runtime, unit, "get_epRecoveryType")) +
        ",\"recovery_remaining_seconds\":" + remaining + "}";
}

std::string Abilities(Runtime& runtime, Object* unit) {
    std::vector<std::string> abilities;
    auto* list = runtime.GetField<Object*>(unit, "m_abilities");
    Each(runtime, list, [&](Object* ability) {
        abilities.push_back("{\"uid\":" + to_string(Read<unsigned>(runtime, ability, "get_abilityUniqueId")) +
            ",\"signal_id\":" + QuoteJson(Text(runtime, Get(runtime, ability, "get_signalId"))) +
            ",\"cooldown\":" + Number(Fixed(runtime, Get(runtime, ability, "get_cooldown"))) +
            ",\"remaining_seconds\":" + Number(Fixed(runtime, Get(runtime, ability, "get_remainingTime"))) +
            ",\"ready\":" + Bool(Read<bool>(runtime, ability, "get_isReady")) +
            ",\"casting\":" + Bool(Read<bool>(runtime, ability, "get_isCasting")) + "}");
    }, "get_count");
    return Array(abilities);
}

std::string EnemySkills(Runtime& runtime, Object* unit) {
    std::vector<std::string> result;
    auto* skills = runtime.GetField<Object*>(unit, "m_allSkills");
    if (!skills) return "null";
    for (std::size_t i = 0; i < runtime.ArrayLength(skills); ++i) {
        auto* skill = runtime.ArrayGetValue(skills, i);
        if (!skill) continue;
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
    }
    return Array(result);
}

std::string RouteIndex(Runtime& runtime, Object* controller, Object* cursor) {
    auto* route = cursor ? Get(runtime, cursor, "get_route") : nullptr;
    if (!route) return "null";
    auto* routes = runtime.GetField<Object*>(Get(runtime, controller, "get_map"), "m_routes");
    if (routes) {
        for (std::size_t i = 0; i < runtime.ArrayLength(routes); ++i) {
            if (runtime.ArrayGetValue(routes, i) == route) return to_string(i);
        }
    }
    return "null";
}
}  // namespace

BattleStateView::Unit BattleStateView::ReadUnit(Object* unit, bool character, bool friendly) const {
    auto& r = runtime_;
    Unit result{};
    result.uid = Read<unsigned>(r, unit, "get_instanceUid");
    result.id = Text(r, Get(r, unit, "get_id"));
    result.kind = character ? Kind(r, Get(r, unit, "get_data")) : "enemy";
    result.hp = Fixed(r, Get(r, unit, "get_hp"));
    result.max_hp = Fixed(r, Get(r, unit, "get_maxHp"));
    const auto world = Read<native::Vector3>(r, unit, "get_worldPosition");
    const auto grid = Read<native::GridPosition>(r, unit, "get_gridPosition");
    result.world_x = world.x;
    result.world_y = world.y;
    result.row = grid.row;
    result.col = grid.col;
    result.finish_reason = Read<int>(r, unit, "get_finishReason");
    result.friendly = friendly;
    if (character) result.skill_active = Read<bool>(r, unit, "get_isInSkillState");
    else result.mode_index = Read<int>(r, unit, "get_currentModeIndex");
    static constexpr std::pair<std::string_view, std::string_view> flags[] = {
        {"stunned", "get_isStunned"}, {"frozen", "get_isFrozen"}, {"cold", "get_isCold"},
        {"bound", "get_isGroundBound"}, {"sleeping", "get_isSleeping"}, {"silenced", "get_isSilenced"},
        {"palsy", "get_isPalsy"}, {"feared", "get_isFeared"}, {"hidden", "get_isHidden"},
        {"camouflage", "get_isCamouflage"}, {"invincible", "get_isInvincible"},
        {"target_free", "get_isTargetFree"}, {"reborn", "get_isInRebornState"},
    };
    for (const auto& [key, getter] : flags) {
        if (Read<bool>(r, unit, getter)) result.abnormal_flags.emplace(key);
    }
    return result;
}

std::vector<BattleStateView::Unit> BattleStateView::Units(bool character) const {
    std::vector<Unit> result;
    auto* type = runtime_.FindClass("Torappu.Battle", character ? "Character" : "Enemy");
    for (bool friendly : {true, false}) {
        Each(runtime_, Collection(runtime_, controller_, friendly), [&](Object* unit) {
            if (runtime_.IsInstance(unit, type)) result.push_back(ReadUnit(unit, character, friendly));
        }, "get_count");
    }
    return result;
}

std::string BattleStateView::GlobalFields() const {
    auto& r = runtime_;
    int side = Side(r);
    std::array<void*, 1> args{&side};
    const auto counter = [&](MethodId method) {
        return to_string(Value<int>(r, r.Call(controller_, r.FindBoundMethod(method), args)));
    };
    const float period = Read<float>(r, controller_, "get_costTimerPeriodTime");
    const bool locked = Read<bool>(r, controller_, "get_isCostLocked");
    return ",\"cost\":" + counter(MethodId::GetCost) +
        ",\"max_cost\":" + counter(MethodId::GetMaxCost) +
        ",\"cost_rate\":" + (locked ? "0" : period > 0 ? Number(1.0f / period) : "null") +
        ",\"cost_timer_period_seconds\":" + Number(period) +
        ",\"life_point\":" + counter(MethodId::GetLifePoint) +
        ",\"temp_life_point\":" + counter(MethodId::GetTempLifePoint) +
        ",\"max_life_point\":" + to_string(Read<int>(r, controller_, "get_maxLifePoint")) +
        ",\"remaining_enemies\":" + to_string(Read<int>(r, controller_, "get_remainingEnemiesCnt")) +
        ",\"remaining_deploy_limit\":" + counter(MethodId::GetRemainingCharacterCnt);
}

std::string BattleStateView::UnitFields(Object* unit, bool character) const {
    auto& r = runtime_;
    const auto state = ReadUnit(unit, character, character);
    std::vector<std::string> flags, tiles, targets;
    for (const auto& flag : state.abnormal_flags) flags.push_back(QuoteJson(flag));
    auto* range = Get(r, unit, "get_attackRangeTiles");
    Each(r, range, [&](Object* tile) { tiles.push_back("{" + Grid(r, tile) + "}"); });
    if (auto* trigger = Get(r, unit, "get_attackTrigger")) {
        if (auto* target = Get(r, trigger, "get_target")) targets.push_back(Uid(r, target));
    }
    auto* mode = Get(r, unit, "get_currentMode");
    std::string radius = "null";
    if (!character && mode) {
        std::array<void*, 1> args{mode};
        radius = Number(Value<float>(r, r.Call(unit, "GetModeRangeRadius", args)));
    }
    auto* attack = Get(r, unit, "get_attack");
    auto* range_id = attack ? Get(r, attack, "get_rangeId") : nullptr;
    const int dir = Read<int>(r, unit, "get_direction");
    static constexpr std::string_view directions[]{"up", "right", "down", "left"};
    std::string fields = ",\"kind\":" + QuoteJson(state.kind) +
        ",\"world_x\":" + Number(state.world_x) + ",\"world_y\":" + Number(state.world_y) +
        ",\"row\":" + to_string(state.row) + ",\"col\":" + to_string(state.col) +
        ",\"direction\":" + (dir >= 0 && dir < 4 ? QuoteJson(directions[dir]) : "null") +
        ",\"finish_reason\":" + to_string(state.finish_reason) +
        ",\"attack_range_id\":" + (range_id ? QuoteJson(Text(r, range_id)) : "null") +
        ",\"attack_range_radius\":" + radius +
        ",\"attack_range_tiles\":" + (range ? Array(tiles) : "null") +
        ",\"current_target_uids\":" + Array(targets) +
        ",\"shield\":" + Number(Fixed(r, Get(r, unit, "get_shieldToShow"))) +
        ",\"barrier\":" + Number(Fixed(r, Get(r, unit, "get_es"))) +
        ",\"atk\":" + Number(Fixed(r, Get(r, unit, "get_atk"))) +
        ",\"def\":" + Number(Fixed(r, Get(r, unit, "get_def"))) +
        ",\"magic_res\":" + Number(Fixed(r, Get(r, unit, "get_magicResistance"))) +
        ",\"attack_speed\":" + Number(Fixed(r, Get(r, unit, "get_attackSpeed"))) +
        ",\"move_speed\":" + Number(Read<float>(r, unit, "get_moveSpeed")) +
        ",\"block_cnt\":" + to_string(Read<int>(r, unit, "get_blockCnt")) +
        ",\"taunt_level\":" + to_string(Read<int>(r, unit, "get_tauntLevel")) +
        ",\"is_invincible\":" + Bool(state.abnormal_flags.contains("invincible")) +
        ",\"abnormal_flags\":" + Array(flags) +
        ",\"elemental_damage\":" + Elements(r, unit) +
        ",\"buffs\":" + Buffs(r, unit);
    if (!character) {
        auto* cursor = Get(r, unit, "get_moveCursor");
        auto* blocker = Get(r, unit, "get_blocker");
        return fields + ",\"is_boss\":" + Bool(Read<bool>(r, unit, "get_isBoss")) +
            ",\"weight\":" + to_string(Read<int>(r, unit, "get_massLevel")) +
            ",\"mode_index\":" + to_string(*state.mode_index) +
            ",\"is_transitioning\":" + Bool(state.abnormal_flags.contains("reborn")) +
            ",\"route_index\":" + RouteIndex(r, controller_, cursor) +
            ",\"cursor_index\":" + (cursor ? to_string(Read<int>(r, cursor, "get_cursorIndex")) : "null") +
            ",\"distance_to_exit\":" + (cursor ? Number(Read<float>(r, cursor, "get_distToExit")) : "null") +
            ",\"is_blocking\":" + Bool(blocker != nullptr) +
            ",\"blocked_by_uid\":" + Uid(r, blocker) +
            ",\"enemy_skills\":" + EnemySkills(r, unit) +
            ",\"abilities\":" + Abilities(r, unit);
    }
    std::vector<std::string> blocked;
    Each(r, Get(r, unit, "get_blockedEnemies"), [&](Object* enemy) { blocked.push_back(Uid(r, enemy)); });
    const auto card_uid = Read<unsigned>(r, unit, "get_cardUid");
    const auto host = Read<unsigned>(r, unit, "get_tokenOrHostUid");
    const bool has_host = (state.kind == "token" || state.kind == "trap") && host != 0 && host != card_uid;
    std::optional<unsigned> owner_uid;
    if (has_host) {
        auto* char_type = r.FindClass("Torappu.Battle", "Character");
        for (bool friendly : {true, false}) {
            Each(r, Collection(r, controller_, friendly), [&](Object* candidate) {
                if (owner_uid || !r.IsInstance(candidate, char_type)) return;
                const auto cand_uid = Read<unsigned>(r, candidate, "get_instanceUid");
                if (cand_uid != state.uid && Read<unsigned>(r, candidate, "get_cardUid") == host) {
                    owner_uid = cand_uid;
                }
            }, "get_count");
            if (owner_uid) break;
        }
    }
    fields += ",\"blocked_enemy_uids\":" + Array(blocked) +
        ",\"card_uid\":" + to_string(card_uid) +
        ",\"owner_uid\":" + (owner_uid ? to_string(*owner_uid) : "null") +
        ",\"owner_card_uid\":" + (has_host ? to_string(host) : "null") +
        ",\"predefined\":" + Bool(Read<bool>(r, unit, "get_isBuiltPredefined")) +
        ",\"skill_active\":" + Bool(*state.skill_active);
    auto* skill = Get(r, unit, "get_skill");
    if (!skill) return fields + ",\"skill_id\":null,\"sp\":null,\"max_sp\":null,\"skill_state\":null,"
        "\"skill_remaining_seconds\":null,\"skill_charges\":null,\"can_trigger_skill\":false,"
        "\"can_retrigger_skill\":false,\"can_manual_stop\":false";
    auto* data = Get(r, skill, "get_data");
    auto* id = data ? r.GetField<Object*>(data, "skillId") : nullptr;
    int side = Side(r);
    std::array<void*, 1> args{&side};
    const bool trigger = Value<bool>(r, r.Call(skill, r.FindBoundMethod(MethodId::SkillIsOpTriggerable), args));
    const bool retrigger = *state.skill_active && Value<bool>(r, r.Call(skill, "IsOpRetriggerable", args));
    const bool ready = Fixed(r, Get(r, skill, "get_progressToReady")) >= 1.0f;
    const bool locked = !Read<bool>(r, skill, "get_ownerSkillActivatable");
    return fields + ",\"skill_id\":" + (id ? QuoteJson(Text(r, id)) : "null") +
        ",\"sp\":" + Number(Fixed(r, Get(r, unit, "get_sp"))) +
        ",\"max_sp\":" + to_string(Read<int>(r, unit, "get_maxSp")) +
        ",\"skill_state\":" + QuoteJson(*state.skill_active ? "active" :
            trigger ? "ready" : locked ? "lock" : ready ? "ready" : "charging") +
        ",\"skill_remaining_seconds\":" + Number(Fixed(r, Get(r, skill, "get_remainingTime"))) +
        ",\"skill_charges\":" + to_string(Read<int>(r, skill, "get_availableCnt")) +
        ",\"can_trigger_skill\":" + Bool(trigger) +
        ",\"can_retrigger_skill\":" + Bool(retrigger) +
        ",\"can_manual_stop\":" + (retrigger ? "null" : "false");
}

std::vector<std::string> BattleStateView::Cards() const {
    auto& r = runtime_;
    int side = Side(r);
    std::array<void*, 1> args{&side};
    auto* deck = r.Call(controller_, r.FindBoundMethod(MethodId::GetSideDeck), args);
    auto* cards = deck ? Get(r, deck, "get_cards") : nullptr;
    std::vector<std::string> result;
    if (!cards) return result;
    for (std::size_t i = 0; i < r.ArrayLength(cards); ++i) {
        auto* card = r.ArrayGetValue(cards, i);
        if (!card) continue;
        result.push_back("{\"card_uid\":" + to_string(Read<unsigned>(r, card, "get_uniqueId")) +
            ",\"id\":" + QuoteJson(Text(r, Get(r, card, "get_key"))) +
            ",\"kind\":" + QuoteJson(Kind(r, Get(r, card, "get_data"))) +
            ",\"cost\":" + to_string(Read<int>(r, card, "get_cost")) +
            ",\"in_hand\":" + Bool(Read<bool>(r, card, "get_isInHand")) +
            ",\"ready_to_spawn\":" + Bool(Read<bool>(r, card, "get_readyToSpawn")) +
            ",\"respawn_remaining_seconds\":" + Number(Fixed(r, Get(r, card, "get_respawnRemainingTime"))) +
            ",\"remaining_count\":" + to_string(Read<int>(r, card, "get_remainingCnt")) +
            ",\"occupies_deploy_limit\":" + Bool(!Read<bool>(r, card, "get_dontOccupyDeployCnt")) + "}");
    }
    return result;
}

std::vector<std::string> BattleStateView::Devices() const {
    auto& r = runtime_;
    std::vector<std::string> result;
    auto* char_type = r.FindClass("Torappu.Battle", "Character");
    auto* trap_type = r.FindClass("Torappu.Battle", "Trap");
    for (bool friendly : {true, false}) {
        Each(r, Collection(r, controller_, friendly), [&](Object* unit) {
            if (!r.IsInstance(unit, char_type)) return;
            if (!r.IsInstance(unit, trap_type) && Kind(r, Get(r, unit, "get_data")) != "trap") return;
            auto* skill = Get(r, unit, "get_skill");
            int side = Side(r);
            std::array<void*, 1> args{&side};
            bool trigger = friendly && skill &&
                Value<bool>(r, r.Call(skill, r.FindBoundMethod(MethodId::SkillIsOpTriggerable), args));
            result.push_back("{\"instance_uid\":" + Uid(r, unit) +
                ",\"id\":" + QuoteJson(Text(r, Get(r, unit, "get_id"))) +
                ",\"kind\":\"trap\",\"collection\":" + QuoteJson(friendly ? "character" : "enemy") +
                "," + Grid(r, unit) +
                ",\"predefined\":" + Bool(Read<bool>(r, unit, "get_isBuiltPredefined")) +
                ",\"interactable\":" + Bool(trigger) +
                ",\"active\":" + Bool(Read<bool>(r, unit, "get_isInSkillState")) +
                ",\"sp\":" + (skill ? Number(Fixed(r, Get(r, unit, "get_sp"))) : "null") +
                ",\"charge\":" + (skill ? to_string(Read<int>(r, skill, "get_availableCnt")) : "null") +
                ",\"cooldown\":null}");
        }, "get_count");
    }
    auto* map = Get(r, controller_, "get_map");
    if (map) Each(r, Get(r, map, "get_tiles"), [&](Object* tile) {
        if (!Read<bool>(r, tile, "get_isFunctional") && !Read<bool>(r, tile, "get_triggerable")) return;
        result.push_back("{\"instance_uid\":" + Uid(r, tile) +
            ",\"id\":" + QuoteJson(Text(r, Get(r, tile, "get_tileKey"))) +
            ",\"kind\":\"tile\"," + Grid(r, tile) +
            ",\"triggerable\":" + Bool(Read<bool>(r, tile, "get_triggerable")) +
            ",\"trigger_count\":" + to_string(r.GetField<int>(tile, "m_triggerCnt")) +
            ",\"max_trigger_count\":" + to_string(Read<int>(r, tile, "get_maxTriggerCnt")) + "}");
    });
    return result;
}

std::string BattleStateView::SnapshotJson() const {
    auto& r = runtime_;
    const auto frame = inspection_.ReadFrame(r, controller_);
    std::string result = "{\"frame\":" + to_string(frame.number) +
        ",\"elapsed_seconds\":" + Number(frame.elapsed_seconds) +
        ",\"paused\":" + Bool(frame.paused) +
        ",\"active_wave\":" + (frame.active_wave ? to_string(*frame.active_wave) : "null") + GlobalFields();
    auto* char_type = r.FindClass("Torappu.Battle", "Character");
    auto* enemy_type = r.FindClass("Torappu.Battle", "Enemy");
    for (bool character : {true, false}) {
        std::vector<std::string> rows;
        Each(r, Collection(r, controller_, character), [&](Object* unit) {
            const bool is_char = r.IsInstance(unit, char_type);
            if (!is_char && !r.IsInstance(unit, enemy_type)) return;
            rows.push_back("{\"instance_uid\":" + Uid(r, unit) +
                ",\"id\":" + QuoteJson(Text(r, Get(r, unit, "get_id"))) +
                ",\"hp\":" + Number(Fixed(r, Get(r, unit, "get_hp"))) +
                ",\"max_hp\":" + Number(Fixed(r, Get(r, unit, "get_maxHp"))) +
                UnitFields(unit, is_char) + "}");
        }, "get_count");
        result += character ? ",\"characters\":" : ",\"enemies\":";
        result += Array(rows);
    }
    return result + ",\"cards\":" + Array(Cards()) + ",\"devices\":" + Array(Devices()) + "}";
}
}  // namespace ark
