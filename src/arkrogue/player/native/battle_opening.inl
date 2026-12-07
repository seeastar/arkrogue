// Included by BattleStartup::Impl. All original objects belong to the current session.
bool IsSpecialEnemy(std::string_view key) const {
    return key == "enemy_2001_duckmi" || key == "enemy_2002_bearmi" ||
           key == "enemy_2034_sythef" || key == "enemy_2085_skzjxd" ||
           key == "enemy_2125_dylnpp";
}

bool PopulateOpeningWind(Object* system) {
    const auto& wind = configuration.topic_entry.wind_direction;
    if (wind.empty()) return false;
    if (runtime->ReadString(Call(system, "get_id")) != "env_047_rogue6_storm") return false;
    auto* blackboard = Call(system, "get_blackboard");
    if (blackboard == nullptr) throw std::runtime_error("Storm has no initialized blackboard");
    auto direction = static_cast<float>(Enum("Torappu", "SharedConsts+Direction", wind, "Torappu.Common"));
    // 原版 Assign(string,float)，避开同参数数量的 FP 与 string 重载。
    Token(blackboard, native::MethodId::AssignBlackboardFloat, {String("direction"), &direction});
    return true;
}

void ConfirmOpeningWind(std::string_view direction) {
    auto* environment = runtime->GetField<Object*>(controller, "m_globalEnvSystemController");
    auto* systems = environment ? runtime->GetField<Object*>(environment, "m_globalEnvSystems") : nullptr;
    auto* key = String("env_047_rogue6_storm");
    auto* storm = systems && ReadBox<bool>(*runtime, Call(systems, "ContainsKey", {key}))
        ? Keep(Call(systems, "get_Item", {key})) : nullptr;
    if (!storm && direction.empty()) return;
    if (storm && !direction.empty()) {
        const auto expected = Enum("Torappu", "SharedConsts+Direction", direction, "Torappu.Common");
        std::size_t matches = 0;
        for (auto* manager : ReferenceElements(runtime->GetField<Object*>(storm, "m_envManagers"))) {
            if (manager && runtime->GetObjectClass(manager) == Type("Torappu.Battle", "StormManager") &&
                    runtime->GetField<std::int32_t>(manager, "m_stormDirection") == expected) {
                ++matches;
            }
        }
        if (matches == 1) return;
    }
    throw std::runtime_error("Battle opening mismatch: storm direction");
}

void ConfirmOpening() {
    if (opening_confirmed) return;
    if (!configuration.topic_entry.wind_direction.empty()) {
        ConfirmOpeningWind(configuration.topic_entry.wind_direction);
    }
    opening_confirmed = true;
}
