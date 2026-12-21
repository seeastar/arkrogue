#pragma once

#include "configuration.h"
#include <deque>
#include <map>
#include <optional>
#include <string>
#include <string_view>

namespace ark {
class BattleCombatStats {
public:
    using Key = std::pair<bool, unsigned>;
    struct Damage {
        double physical = 0, arts = 0, pure = 0, elemental = 0, unknown = 0, total = 0;
        void Add(int type, double amount);
    };
    struct Source {
        double amount = 0;
        unsigned hits = 0;
    };
    struct Hit {
        unsigned frame;
        Key source;
        double damage;
        int type;
    };
    struct Stats {
        bool friendly = false;
        unsigned instance_uid = 0;
        std::string id;
        Damage damage_dealt, damage_taken;
        double healing_done = 0, healing_received = 0;
        unsigned kills = 0;
        unsigned skill_active_frames = 0, skill_activation_count = 0, hit_count = 0;
        std::optional<unsigned> skill_start;
        unsigned ActiveFrames(unsigned frame) const;
        std::map<Key, Source> sources, targets;
        std::deque<Hit> recent_hits;
        bool lethal = false, finished = false;
    };

    bool Has(Key key) const noexcept { return units_.contains(key); }
    void Register(Key key, std::string_view id);
    void Record(unsigned frame, Key source, Key target, int type, double delta, bool lethal);
    void Finish(Key target);
    const Stats* Find(std::optional<unsigned> uid, std::string_view id) const;
    void Skill(Key unit, unsigned frame, bool started);
    std::string Json(unsigned frame = 0) const;

private:
    void CreditKill(Stats& target);
    std::map<Key, Stats> units_;
};

class AttackTrace {
public:
    LuaTrace filter;
    bool Enabled() const { return !filter.unit_ids.empty() && !truncated_; }
    bool InWindow(unsigned frame) const { return frame >= filter.start && frame <= filter.end; }
    bool Truncated() const { return truncated_; }
    const std::string& Rows() const { return rows_; }
    void Record(unsigned frame, unsigned uid, const std::string& id, bool cast,
                std::optional<unsigned> target, std::string_view target_id);

private:
    std::map<unsigned, std::optional<unsigned>> last_target_;
    std::string rows_;
    bool truncated_ = false;
};
}  // namespace ark
