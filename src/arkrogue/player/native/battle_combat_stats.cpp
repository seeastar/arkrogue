#include "battle_combat_stats.h"
#include "configuration.h"

#include <algorithm>
#include <vector>

namespace ark {
namespace {
using std::to_string;
using Damage = BattleCombatStats::Damage;

const char* TypeName(int type) {
    switch (type) {
    case 1: return "physical";
    case 2: return "arts";
    case 3: return "true";
    case 5: return "elemental";
    default: return "unknown";
    }
}

std::string DamageJson(const Damage& damage) {
    return "{\"physical\":" + to_string(damage.physical) + ",\"arts\":" + to_string(damage.arts) +
           ",\"true\":" + to_string(damage.pure) + ",\"elemental\":" + to_string(damage.elemental) +
           ",\"unknown\":" + to_string(damage.unknown) + ",\"total\":" + to_string(damage.total) + "}";
}
}  // namespace

void BattleCombatStats::Damage::Add(int type, double amount) {
    total += amount;
    switch (type) {
    case 1: physical += amount; break;
    case 2: arts += amount; break;
    case 3: pure += amount; break;
    case 5: elemental += amount; break;
    default: unknown += amount; break;
    }
}

void BattleCombatStats::Register(Key key, std::string_view id) {
    auto [it, inserted] = units_.try_emplace(key);
    if (!inserted) return;
    auto& unit = it->second;
    unit.friendly = key.first;
    unit.instance_uid = key.second;
    unit.id = id;
}

void BattleCombatStats::Record(unsigned frame, Key source, Key target, int type, double delta, bool lethal) {
    auto& attacker = units_.at(source);
    // Count applied damage modifiers even when the target loses no HP.
    if (delta < 0 || (delta == 0 && (type == 1 || type == 2 || type == 3 || type == 5))) {
        ++attacker.hit_count;
        auto& hit = attacker.targets[target];
        ++hit.hits;
        hit.amount -= delta;
    }
    if (delta == 0) return;
    auto& victim = units_.at(target);
    victim.lethal = delta < 0 && lethal;
    if (delta > 0) {
        attacker.healing_done += delta;
        victim.healing_received += delta;
        return;
    }
    attacker.damage_dealt.Add(type, -delta);
    victim.damage_taken.Add(type, -delta);
    auto& contribution = victim.sources[source];
    contribution.amount -= delta;
    ++contribution.hits;
    if (victim.recent_hits.size() == 8) victim.recent_hits.pop_front();
    victim.recent_hits.push_back({frame, source, -delta, type});
    CreditKill(victim);
}

// OnFinish 可能在原版扣血调用返回之前触发，两个信号齐备后才记击杀。
void BattleCombatStats::Finish(Key target) {
    auto it = units_.find(target);
    if (it == units_.end()) return;
    it->second.finished = true;
    CreditKill(it->second);
}

void BattleCombatStats::CreditKill(Stats& target) {
    if (!target.lethal || !target.finished || target.recent_hits.empty()) return;
    ++units_.at(target.recent_hits.back().source).kills;
    target.lethal = false;
    target.finished = false;
}

const BattleCombatStats::Stats* BattleCombatStats::Find(std::optional<unsigned> uid, std::string_view id) const {
    const Stats* found = nullptr;
    for (const auto& [key, unit] : units_) {
        if (uid ? key.second != *uid : unit.id != id) continue;
        if (!found || key.second > found->instance_uid) found = &unit;
    }
    return found;
}

unsigned BattleCombatStats::Stats::ActiveFrames(unsigned frame) const {
    return skill_active_frames + (skill_start && frame > *skill_start ? frame - *skill_start : 0);
}

void BattleCombatStats::Skill(Key key, unsigned frame, bool started) {
    auto& unit = units_.at(key);
    if (started && !unit.skill_start) {
        unit.skill_start = frame;
        ++unit.skill_activation_count;
    } else if (!started && unit.skill_start) {
        unit.skill_active_frames = unit.ActiveFrames(frame);
        unit.skill_start.reset();
    }
}

void AttackTrace::Record(unsigned frame, unsigned uid, const std::string& id, bool cast,
                         std::optional<unsigned> target, std::string_view target_id) {
    if (!Enabled() || !InWindow(frame) || !filter.unit_ids.contains(id)) return;
    if (cast) {
        auto [it, first] = last_target_.try_emplace(uid, target);
        if (!first && it->second == target) return;
        it->second = target;
    }
    std::string item = "{\"frame\":" + to_string(frame) + ",\"instance_uid\":" + to_string(uid) +
        ",\"id\":" + QuoteJson(id) + ",\"kind\":" + QuoteJson(cast ? "target_changed" : "attack_started") +
        ",\"target_uid\":" + (target ? to_string(*target) : "null") +
        ",\"target_id\":" + (target ? QuoteJson(target_id) : "null") + "}";
    if (rows_.size() + item.size() + 3 > 256 * 1024) {
        truncated_ = true;
        return;
    }
    if (!rows_.empty()) rows_ += ',';
    rows_ += item;
}

std::string BattleCombatStats::Json(unsigned frame) const {
    std::string result = "[";
    for (const auto& [key, unit] : units_) {
        if (result.size() > 1) result += ',';
        result += "{\"friendly\":" + std::string(key.first ? "true" : "false") +
            ",\"instance_uid\":" + to_string(key.second) + ",\"id\":" + QuoteJson(unit.id) +
            ",\"damage_dealt\":" + DamageJson(unit.damage_dealt) + ",\"damage_taken\":" + DamageJson(unit.damage_taken) +
            ",\"healing_done\":" + to_string(unit.healing_done) + ",\"healing_received\":" + to_string(unit.healing_received) +
            ",\"kills\":" + to_string(unit.kills) +
            ",\"skill_active_frames\":" + to_string(unit.ActiveFrames(frame)) +
            ",\"skill_activation_count\":" + to_string(unit.skill_activation_count) +
            ",\"hit_count\":" + to_string(unit.hit_count) +
            ",\"distinct_targets_hit\":" + to_string(unit.targets.size()) + ",\"damage_by_target\":[";
        std::vector<std::pair<Key, Source>> targets(unit.targets.begin(), unit.targets.end());
        const auto count = std::min<std::size_t>(5, targets.size());
        std::partial_sort(targets.begin(), targets.begin() + count, targets.end(), [](const auto& a, const auto& b) {
            return a.second.amount != b.second.amount ? a.second.amount > b.second.amount : a.first < b.first;
        });
        for (std::size_t i = 0; i < count; ++i) {
            const auto& [target, hit] = targets[i];
            if (i) result += ',';
            result += "{\"uid\":" + to_string(target.second) + ",\"id\":" + QuoteJson(units_.at(target).id) +
                ",\"amount\":" + to_string(hit.amount) + ",\"hits\":" + to_string(hit.hits) + "}";
        }
        result += "],\"recent_hits\":[";
        bool first = true;
        for (const auto& hit : unit.recent_hits) {
            if (!first) result += ',';
            first = false;
            result += "{\"frame\":" + to_string(hit.frame) + ",\"source_uid\":" + to_string(hit.source.second) +
                ",\"source_id\":" + QuoteJson(units_.at(hit.source).id) + ",\"damage\":" + to_string(hit.damage) +
                ",\"type\":" + QuoteJson(TypeName(hit.type)) + "}";
        }
        result += key.first ? "],\"top_damage_sources\":[" : "],\"damage_taken_by\":[";
        std::vector<std::pair<Key, Source>> sources(unit.sources.begin(), unit.sources.end());
        std::stable_sort(sources.begin(), sources.end(), [](const auto& a, const auto& b) {
            return a.second.amount > b.second.amount;
        });
        if (key.first && sources.size() > 3) sources.resize(3);
        first = true;
        for (const auto& [source, contribution] : sources) {
            if (!first) result += ',';
            first = false;
            result += "{\"uid\":" + to_string(source.second) + ",\"id\":" + QuoteJson(units_.at(source).id) +
                ",\"amount\":" + to_string(contribution.amount) + ",\"hits\":" + to_string(contribution.hits) + "}";
        }
        result += "]}";
    }
    return result + "]";
}
}  // namespace ark
