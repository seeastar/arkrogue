#pragma once

#include <cstdint>
#include <memory>
#include <optional>
#include <string>

#include "il2cpp.h"

namespace ark {
class BattleInspection;
class BattleStartup;

// Collect and serve read-only observations on the Unity thread.
class PlayerObservation final {
public:
    PlayerObservation();
    ~PlayerObservation();
    void Tick(BattleStartup&, il2cpp::Runtime&, const BattleInspection&, HANDLE log);
    void WaveStarted(std::uint64_t session, il2cpp::Runtime&, int wave) noexcept;
    struct Birth { std::uint32_t uid, frame; std::string id; };
    std::optional<Birth> EnemyBorn(std::uint64_t session, il2cpp::Runtime&, il2cpp::Object* enemy) noexcept;

    void EnemyReachedExit(std::uint64_t session, il2cpp::Runtime&, il2cpp::Object* enemy) noexcept;
    void EnemyVisibilityChanged(std::uint64_t session, il2cpp::Runtime&, il2cpp::Object* enemy, bool disappeared) noexcept;
    void AfterFixedUpdate(std::uint64_t session, il2cpp::Runtime&, il2cpp::Object* controller) noexcept;

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}  // namespace ark
