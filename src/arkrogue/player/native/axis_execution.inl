// Included inside BattleStartup::Impl. The checks only observe our own isolated Player.
axis_execution::FrameClock axis_clock;
Object* axis_clock_controller = nullptr;
bool axis_display_ok = true, axis_speed_ok = true, axis_speed_selected = false;
std::optional<bool> axis_batch, axis_null_graphics, axis_window, axis_visible;
std::optional<ULONGLONG> axis_start_ms, axis_end_ms;
std::optional<float> axis_unity_step, axis_scale_min, axis_scale_max;
std::string_view axis_last_gear;


void ResetAxisExecution() noexcept {
    axis_clock = {};
    axis_clock_controller = nullptr;
    axis_display_ok = axis_speed_ok = true;
    axis_speed_selected = false;
    axis_batch.reset(); axis_null_graphics.reset(); axis_window.reset(); axis_visible.reset();
    axis_start_ms.reset(); axis_end_ms.reset(); axis_unity_step.reset();
    axis_scale_min.reset(); axis_scale_max.reset(); axis_last_gear = {};
}

bool AxisHeadlessCandidate() const noexcept {
    return configuration.axis.has_value() && axis_execution::RequestedMode().headless;
}

void ObserveAxisExecution(Object* current, bool before) noexcept {
    if (!current) return;
    try {
        auto* live = runtime->GetStaticField<Object*>(Type("Torappu.Battle", "BattleController"), "s_instance");
        if (live != current) return;
        if (axis_clock_controller && axis_clock_controller != current) {
            axis_clock.Missing("battle_controller_changed"); return;
        }
        const bool playing = ReadBox<bool>(*runtime, Call(current, "get_isPlaying"));
        if (!playing && (before || !axis_clock.pending)) return;
        axis_clock_controller = current;
        const auto mode = axis_execution::RequestedMode();
        const auto frame = BattleInspection::FrameNumber(*runtime);
        const auto time = ReadBox<float>(*runtime, Call(Static(Type("Torappu.Battle", "BattleController"),
                    "get_userFixedPlayTime"), "AsFloat"));
        const auto wall = GetTickCount64();
        if (!axis_start_ms) axis_start_ms = wall;
        axis_end_ms = wall;
        // Application batch mode and graphics device are process-lifetime facts.
        if (!axis_batch) {
            axis_batch = ReadBox<bool>(*runtime, Static(Type("UnityEngine", "Application", "UnityEngine.CoreModule"), "get_isBatchMode"));
            axis_null_graphics = ReadBox<std::int32_t>(*runtime, Static(Type("UnityEngine", "SystemInfo", "UnityEngine.CoreModule"), "get_graphicsDeviceType")) ==
                Enum("UnityEngine.Rendering", "GraphicsDeviceType", "Null", "UnityEngine.CoreModule");
        }
        const auto window = axis_execution::ReadPlayerWindow();
        axis_window = window.present; axis_visible = window.visible;
        if ((mode.headless && *axis_window) || axis_batch != mode.headless || axis_null_graphics != mode.headless || *axis_visible == mode.headless)
            axis_display_ok = false;

        if (!playing) {
            // Finishing the battle can reset the speed in the last fixed update.
            // Record its final frame without sampling the post-battle speed.
            axis_clock.Sample(false, frame, time);
            return;
        }

        auto expected = Enum("Torappu.Battle", "SpeedLevel", mode.speed == 2 ? "FAST" : "STANDARD");
        if (mode.headless && mode.speed == 2 && !axis_speed_selected && before && frame == 0) {
            // Request the game's existing FAST gear only before the first logical frame.
            // Never drive multiple original methods, alter fixed delta or set timeScale.
            Token(current, native::MethodId::SetSpeedLevel, {&expected});
            axis_speed_selected = true;
        }
        const auto speed = ReadBox<std::int32_t>(*runtime, Token(current, native::MethodId::GetSpeedLevel));
        axis_last_gear = speed == expected ? (mode.speed == 2 ? "fast" : "standard") : "unexpected";
        const auto paused = ReadBox<bool>(*runtime, Call(current, "get_isPaused"));
        auto* unity_time = Type("UnityEngine", "Time", "UnityEngine.CoreModule");
        const auto scale = ReadBox<float>(*runtime, Static(unity_time, "get_timeScale"));
        const auto dt = ReadBox<float>(*runtime, Static(unity_time, "get_fixedDeltaTime"));
        if (std::isfinite(scale)) {
            if (!axis_scale_min || scale < *axis_scale_min) axis_scale_min = scale;
            if (!axis_scale_max || scale > *axis_scale_max) axis_scale_max = scale;
        }
        if (!axis_unity_step && std::isfinite(dt)) axis_unity_step = dt;
        if (!(dt > 0.0f) || !std::isfinite(dt) || !axis_unity_step || dt != *axis_unity_step)
            axis_clock.Missing("unity_fixed_step_changed");
        if (speed != expected || !std::isfinite(scale) || scale < 0 ||
                (mode.speed == 1 && !(scale == 1.0f || (paused && scale <= 1.0f))) ||
                (mode.speed == 2 && !axis_speed_selected) || (mode.speed != 1 && mode.speed != 2))
            axis_speed_ok = false;
        axis_clock.Sample(before, frame, time);
    } catch (...) { axis_clock.Missing("runtime_measurement_unavailable"); }
}

std::string AxisExecutionJson() {
    std::optional<std::uint32_t> terminal;
    try {
        terminal = BattleInspection::FrameNumber(*runtime);
        axis_clock.Terminal(*terminal);
    } catch (...) { axis_clock.Missing("terminal_frame_unavailable"); }
    const auto optional = [](const auto& value) { return value ? std::to_string(*value) : std::string("null"); };
    const auto flag = [](bool v) -> std::string { return v ? "true" : "false"; };
    const auto tri = [&](const std::optional<bool>& v) { return v ? flag(*v) : std::string("null"); };
    const auto mode = axis_execution::RequestedMode();
    const auto checked = axis_clock.advanced > 0;
    char hash[17]{};
    constexpr char digits[] = "0123456789abcdef";
    for (int i = 0; i < 16; ++i) hash[15 - i] = digits[(axis_clock.trace >> (i * 4)) & 15];
    return "{\"schema\":\"arkrogue-axis-execution-v1\",\"render_mode\":" +
        QuoteJson(mode.headless ? "headless" : "visible") + ",\"speed\":" + std::to_string(mode.speed) +
        ",\"batch_mode\":" + tri(axis_batch) + ",\"null_graphics\":" + tri(axis_null_graphics) +
        ",\"window_present_last\":" + tri(axis_window) + ",\"visible_window_last\":" + tri(axis_visible) +
        ",\"display_verified\":" + flag(checked && axis_display_ok) +
        ",\"speed_verified\":" + flag(checked && axis_speed_ok) +
        ",\"speed_level_last\":" + (axis_last_gear.empty() ? "null" : QuoteJson(axis_last_gear)) +
        ",\"unity_scale_min\":" + optional(axis_scale_min) + ",\"unity_scale_max\":" + optional(axis_scale_max) +
        ",\"unity_fixed_dt\":" + optional(axis_unity_step) + ",\"observed_logic_dt\":" + optional(axis_clock.fixed_step) +
        ",\"first_frame\":" + optional(axis_clock.first) + ",\"last_frame\":" + optional(axis_clock.last) +
        ",\"terminal_frame\":" + optional(terminal) + ",\"logic_frames\":" + std::to_string(axis_clock.advanced) +
        ",\"clock_trace\":" + QuoteJson(hash) + ",\"battle_wall_ms\":" +
        (axis_start_ms && axis_end_ms ? std::to_string(*axis_end_ms - *axis_start_ms) : "null") +
        ",\"gap\":" + (axis_clock.gap.empty() ? "null" : QuoteJson(axis_clock.gap)) + "}";
}
