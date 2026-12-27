#pragma once

#include "battle_event_recorder.h"
#include "configuration.h"
#include "il2cpp.h"

#include <cstdint>
#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <string_view>

namespace ark {

class BattleLuaRuntime {
public:
    BattleLuaRuntime();
    ~BattleLuaRuntime();
    BattleLuaRuntime(const BattleLuaRuntime&) = delete;
    BattleLuaRuntime& operator=(const BattleLuaRuntime&) = delete;

    void Reset();
    void Start(const LuaScriptContext& script);
    bool Active() const noexcept;
    bool Aborted() const noexcept;
    bool HasError() const noexcept;
    std::string ErrorMessage() const;

    void BeforeTick(il2cpp::Runtime& runtime, il2cpp::Object* controller,
                    const BattleInspection& inspection, BattleEventRecorder& recorder,
                    std::optional<unsigned> known_frame = std::nullopt) noexcept;

    void Finish(std::filesystem::path record_path, std::uint64_t session,
                std::string_view snapshot_sha256, std::string_view outcome,
                const BattleEventRecorder& recorder, bool client_clock = true,
                std::string_view runtime_options_json = {});

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

}  // namespace ark
