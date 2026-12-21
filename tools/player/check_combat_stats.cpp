#include "../../src/arkrogue/player/native/battle_combat_stats.h"
#include <cassert>

namespace {
using Key = ark::BattleCombatStats::Key;
constexpr Key ally{true, 1}, enemy{false, 2};

void CheckHealing(bool prior_hit, bool prior_lethal, bool still_at_zero) {
    ark::BattleCombatStats combat;
    combat.Register(ally, "ally");
    combat.Register(enemy, "enemy");
    if (prior_hit) combat.Record(1, enemy, ally, 1, -10, prior_lethal);
    combat.Record(2, ally, ally, 4, 5, still_at_zero);
    combat.Finish(ally);
    const auto* victim = combat.Find(1, "");
    assert(victim && victim->healing_received == 5 && victim->healing_done == 5);
    assert(victim->recent_hits.size() == (prior_hit ? 1u : 0u));
    assert(victim->kills == 0 && combat.Find(2, "")->kills == 0);
}

void CheckKillOrder(bool finish_first) {
    ark::BattleCombatStats combat;
    combat.Register(ally, "ally");
    combat.Register(enemy, "enemy");
    if (finish_first) combat.Finish(enemy);
    combat.Record(1, ally, enemy, 1, -10, true);
    if (!finish_first) {
        assert(combat.Find(1, "")->kills == 0);
        combat.Finish(enemy);
    }
    assert(combat.Find(1, "")->kills == 1);
    combat.Finish(enemy);
    assert(combat.Find(1, "")->kills == 1);
}
}  // namespace

int main() {
    CheckHealing(false, false, true);
    CheckHealing(true, false, true);
    CheckHealing(true, true, false);
    CheckKillOrder(false);
    CheckKillOrder(true);

    ark::BattleCombatStats combat;
    combat.Register(ally, "ally");
    combat.Register(enemy, "enemy");
    for (unsigned frame = 1; frame <= 10; ++frame) combat.Record(frame, enemy, ally, 1, -1.5, false);
    combat.Record(11, ally, ally, 4, 3, false);
    combat.Finish(enemy);
    combat.Record(12, ally, enemy, 2, -20, true);
    auto* unit = combat.Find(1, "");
    assert(unit && unit->damage_taken.physical == 15 && unit->damage_dealt.arts == 20);
    assert(unit->recent_hits.size() == 8 && unit->recent_hits.front().frame == 3);
    assert(unit->healing_done == 3 && unit->healing_received == 3 && unit->kills == 1);
    assert(combat.Find({}, "enemy")->sources.at(ally).hits == 1);
    combat.Skill(ally, 1, true);
    combat.Skill(ally, 4, false);
    combat.Skill(ally, 7, true);
    assert(unit->ActiveFrames(10) == 6 && unit->skill_activation_count == 2);
    combat.Record(13, ally, enemy, 2, 0, false);
    assert(unit->hit_count == 2 && unit->targets.size() == 1 && unit->targets.at(enemy).amount == 20);
    ark::AttackTrace trace;
    trace.filter = {{"ally"}, 2, 3};
    trace.Record(1, 1, "ally", false, {}, "");
    trace.Record(2, 2, "enemy", false, {}, "");
    assert(trace.Rows().empty());
    trace.Record(2, 1, "ally", true, 2, "enemy");
    auto first = trace.Rows();
    trace.Record(3, 1, "ally", true, 2, "enemy");
    assert(!first.empty() && trace.Rows() == first);
    for (int i = 0; i < 5000; ++i) trace.Record(3, 1, "ally", false, {}, "");
    assert(trace.Truncated() && trace.Rows().size() <= 256 * 1024);
    auto json = combat.Json();
    assert(json.find("\"hits\":10") != std::string::npos);
    assert(json.find("\"damage_taken_by\":[{\"uid\":1") != std::string::npos);
}
