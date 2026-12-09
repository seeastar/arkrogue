#pragma once
#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>

namespace ark::control_receipt {

using Frame = std::optional<std::uint32_t>;
struct Receipt {
    std::string id, operation, status = "rejected", reason = "not_accepted";
    std::uint64_t session = 0;
    Frame accepted, consumed, effect, trigger, paused, unit, actual;
    // Only business observations from this request can fill effect/consumption.
    void Update(std::string_view disposition, std::string_view evidence) {
        status = disposition;
        reason = evidence;
    }
};

inline bool ValidId(std::string_view id) {
    if (id.size() != 32) return false;
    for (const char c : id) if (!(c >= 'a' && c <= 'f') && !(c >= '0' && c <= '9')) return false;
    return true;
}

// These predicates are shared by the runtime and the portable contract tests.
inline bool VerifiedOpening(Frame before, Frame after, bool paused) {
    return before && *before == 0 && after && *after == 0 && paused;
}
inline bool ReachedExact(Frame target, Frame current) { return target && current && *target == *current; }

// Fail closed at the per-session budget instead of evicting old operations
// whose identity might be replayed. Read-only receipt queries use no budget.
struct Journal {
    std::uint64_t session = 0;
    static constexpr std::size_t Limit = 8192;
    std::unordered_map<std::string, Receipt> rows;
    bool Sync(std::uint64_t next) {
        if (session == next) return false;
        rows.clear();
        session = next;
        return true;
    }
    Receipt* Find(const std::string& id) {
        auto it = rows.find(id);
        return it == rows.end() ? nullptr : &it->second;
    }
};

inline Frame ForwardFrame(std::uint32_t current, std::int64_t steps) {
    if (steps < 1 || steps > 18000 ||
            static_cast<std::uint64_t>(current) + static_cast<std::uint64_t>(steps) >
                (std::numeric_limits<std::uint32_t>::max)()) return {};
    return current + static_cast<std::uint32_t>(steps);
}

}  // namespace ark::control_receipt
