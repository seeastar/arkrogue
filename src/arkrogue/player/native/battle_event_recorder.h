#pragma once

#include "battle_state_view.h"
#include <filesystem>
#include <map>

namespace ark {
class BattleEventRecorder {
public:
    void Reset(unsigned interval);
    void Tile(il2cpp::Runtime&, il2cpp::Object* tile) noexcept;
    void Wave(il2cpp::Runtime&, int wave) noexcept;
    void Enemy(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&,
               il2cpp::Object* enemy, bool exiting) noexcept;
    void Character(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&,
                   il2cpp::Object*, std::string_view event, int reason = 0) noexcept;
    void Terminal(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&) noexcept;
    void AfterTick(il2cpp::Runtime&, il2cpp::Object* controller, const BattleInspection&) noexcept;
    void Finish(std::filesystem::path, std::uint64_t session, std::string_view digest, std::string_view outcome);
    void Snapshot(unsigned frame, std::string_view tag, const std::string& state);
    void Event(unsigned frame, std::string_view kind, const std::string& fields);

private:
    using Unit = BattleStateView::Unit;
    void Compare(unsigned frame, const Unit&, bool friendly, BattleStateView&);
    unsigned interval_ = 0;
    std::optional<unsigned> frame_;
    std::map<std::pair<bool, unsigned>, Unit> previous_;
    std::set<unsigned> exited_;
    bool terminal_ = false;
    std::string events_, samples_, snapshots_, error_;
};
}  // namespace ark
