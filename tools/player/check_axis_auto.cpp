#include "../../src/arkrogue/player/native/axis_auto_contract.h"
#include "../../src/arkrogue/player/native/axis_clock.h"

#include <array>
#include <cassert>
#include <limits>

static void CheckClock() {
    using ark::axis_execution::FrameClock;
    auto advance = [](FrameClock& c, unsigned frame, float previous, float next) {
        c.Sample(true, frame, previous); c.Sample(false, frame + 1, next);
    };
    FrameClock ordinary, with_pause;
    for (auto* c : {&ordinary, &with_pause}) advance(*c, 0, 0, .03125f);
    with_pause.Sample(true, 1, .03125f);
    with_pause.Sample(false, 1, .03125f);  // a paused full callback is not a logical step
    for (auto* c : {&ordinary, &with_pause}) {
        advance(*c, 1, .03125f, .0625f);
        c->Terminal(2);
        assert(c->gap.empty() && c->advanced == 2);
    }
    assert(ordinary.trace == with_pause.trace);
    FrameClock missed;
    missed.Sample(true, 0, 0); missed.Sample(false, 2, .0625f);
    assert(missed.gap == "logic_frame_jump");
    FrameClock doubled;
    advance(doubled, 0, 0, .03125f); advance(doubled, 1, .03125f, .09375f);
    assert(doubled.gap == "logic_step_changed");
    FrameClock late;
    advance(late, 2, 0, .03125f);
    assert(late.gap == "opening_frame_unobserved");
    FrameClock early_end;
    advance(early_end,0,0,.03125f); early_end.Terminal(2);
    assert(early_end.gap == "terminal_frame_unobserved");
    FrameClock between;
    advance(between, 0, 0, .03125f); advance(between, 2, .0625f, .09375f);
    assert(between.gap == "unobserved_logic_transition");
    FrameClock unpaired;
    unpaired.Sample(false, 0, 0);
    assert(unpaired.gap == "unpaired_tick");
}

int main() {
    CheckClock();
    using ark::AxisNativeAutoGuard;
    using ark::AxisNativeAutoObservation;
    using ark::AxisNativeAutoSchema;
    using ark::CheckAxisNativeAutoIdentity;
    using ark::CheckAxisNativeAutoTiming;

    assert(CheckAxisNativeAutoIdentity(AxisNativeAutoSchema, "manifest-a", "manifest-a", -7, -7).empty());
    assert(CheckAxisNativeAutoIdentity("unknown", "manifest-a", "manifest-a", -7, -7) ==
        "native_auto_payload_schema");
    assert(CheckAxisNativeAutoIdentity(AxisNativeAutoSchema, "manifest-a", "manifest-b", -7, -7) ==
        "native_auto_manifest_mismatch");
    assert(CheckAxisNativeAutoIdentity(AxisNativeAutoSchema, "manifest-a", "manifest-a", -7, 7) ==
        "native_auto_seed_mismatch");

    // Deliberately equal observations; acceptance preserves representable input
    // only and cannot assert simultaneous engine consumption.
    const std::array times{0.0, 0.125, 0.125, 7.5};
    assert(CheckAxisNativeAutoTiming(times, times.size(), 9.0).empty());
    assert(CheckAxisNativeAutoTiming(times, 3, 9.0) == "native_auto_timestamp_count");
    assert(CheckAxisNativeAutoTiming({}, 0, 0.0) == "native_auto_timestamp_count");
    assert(CheckAxisNativeAutoTiming(times, times.size(), -1.0) == "native_auto_metadata_time");
    assert(CheckAxisNativeAutoTiming(times, times.size(), 7.5).empty());
    assert(CheckAxisNativeAutoTiming(times, times.size(), 7.0) == "native_auto_timestamp_beyond_reference");
    const std::array descending{0.2, 0.1};
    assert(CheckAxisNativeAutoTiming(descending, 2, 9.0) == "native_auto_timestamp_order");
    const std::array invalid{std::numeric_limits<double>::quiet_NaN()};
    assert(CheckAxisNativeAutoTiming(invalid, 1, 9.0) == "native_auto_invalid_timestamp");
    const std::array overflow{std::numeric_limits<double>::max()};
    assert(CheckAxisNativeAutoTiming(overflow, 1, 9.0) == "native_auto_invalid_timestamp");

    AxisNativeAutoGuard proxy;
    assert(proxy.Observe(false, false) == AxisNativeAutoObservation::waiting);
    assert(!proxy.SawOnlyProxyWhenPlaying());
    assert(proxy.Observe(true, true) == AxisNativeAutoObservation::active);
    assert(proxy.SawOnlyProxyWhenPlaying());
    assert(proxy.Observe(true, false, true) == AxisNativeAutoObservation::waiting);
    assert(proxy.SawOnlyProxyWhenPlaying());
    assert(proxy.Observe(true, false) == AxisNativeAutoObservation::interrupted);
    assert(proxy.Observe(true, true) == AxisNativeAutoObservation::interrupted);
    assert(proxy.Observe(true, false, true) == AxisNativeAutoObservation::interrupted);
    assert(!proxy.SawOnlyProxyWhenPlaying());

    AxisNativeAutoGuard unobserved_finish;
    assert(unobserved_finish.Observe(true, false, true) == AxisNativeAutoObservation::waiting);
    assert(!unobserved_finish.SawOnlyProxyWhenPlaying());

    AxisNativeAutoGuard missing_proxy;
    assert(missing_proxy.Observe(true, false) == AxisNativeAutoObservation::interrupted);
    assert(!missing_proxy.SawOnlyProxyWhenPlaying());
}
