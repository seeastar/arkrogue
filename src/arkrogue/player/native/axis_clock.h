#pragma once

#include <bit>
#include <cmath>
#include <cstdint>
#include <limits>
#include <initializer_list>
#include <optional>
#include <string_view>

namespace ark::axis_execution {

// Observe the two sides of the existing full fixed update, not render updates.
// Repeated snapshots of the same paused frame are not counted as game ticks.
struct FrameClock {
    std::optional<std::uint32_t> first, last, pending;
    std::optional<float> last_time, fixed_step;
    std::uint32_t advanced = 0;
    std::uint64_t trace = 0xcbf29ce484222325ULL;
    std::string_view gap;

    void Missing(std::string_view why) noexcept { if (gap.empty()) gap = why; }

    void Sample(bool before, std::uint32_t frame, float time) noexcept {
        if (!std::isfinite(time) || time < 0) { Missing("invalid_logic_clock"); return; }
        if (before) {
            if (pending) Missing("unpaired_tick");
            if (!first) {
                first = frame;
                if (frame != 0) Missing("opening_frame_unobserved");
            }
            if (last && (frame != *last || time != *last_time)) Missing("unobserved_logic_transition");
            pending = frame;
        } else {
            if (!pending) { Missing("unpaired_tick"); return; }
            if (frame < *pending || frame - *pending > 1) Missing("logic_frame_jump");
            else if (frame != *pending) {
                if (!last_time) { Missing("unpaired_clock"); return; }
                const auto dt = time - *last_time;
                if (!(dt > 0)) Missing("logic_clock_did_not_advance");
                else if (!fixed_step) fixed_step = dt;
                else if (std::abs(dt - *fixed_step) >
                        4 * std::numeric_limits<float>::epsilon() * (1.0f + time))
                    Missing("logic_step_changed");
                ++advanced;
                // Non-security fingerprint of the complete ordered logical clock. Artifact
                // identities use SHA-256 separately. Never retain a per-frame object here.
                const auto stamp = std::bit_cast<std::uint32_t>(time);
                for (auto word : {frame, stamp}) {
                    for (int byte = 0; byte != 4; ++byte) {
                        trace ^= (word >> (8 * byte)) & 0xffu;
                        trace *= 0x100000001b3ULL;
                    }
                }
            } else if (time != *last_time) Missing("clock_changed_without_frame");
            pending.reset();
        }
        last = frame;
        last_time = time;
    }

    void Terminal(std::uint32_t frame) noexcept {
        if (pending || !first || !last || !advanced || frame != *last || advanced != *last)
            Missing("terminal_frame_unobserved");
    }
};
}  // namespace ark::axis_execution
