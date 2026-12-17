#pragma once

#include "battle_inspection.h"

namespace ark {

// 只在当前 Unity 回调内使用。跨帧保存 Unit 副本，不保存托管对象。
class BattleStateView {
public:
    struct Unit {
        std::uint32_t uid;
        std::string id, kind;
        float hp, max_hp, world_x, world_y;
        int row, col, finish_reason;
        bool friendly;
        std::optional<int> mode_index;
        std::optional<bool> skill_active;
        std::set<std::string> abnormal_flags;
    };
    BattleStateView(il2cpp::Runtime& runtime, il2cpp::Object* controller, const BattleInspection& inspection)
        : runtime_(runtime), controller_(controller), inspection_(inspection) {}
    std::vector<Unit> Units(bool character) const;
    std::string SnapshotJson() const;
    std::string GlobalFields() const;
    std::string UnitFields(il2cpp::Object* unit, bool character) const;
    std::vector<std::string> Cards() const;
    std::vector<std::string> Devices() const;

private:
    Unit ReadUnit(il2cpp::Object* unit, bool character, bool friendly) const;
    il2cpp::Runtime& runtime_;
    il2cpp::Object* controller_;
    const BattleInspection& inspection_;
};
}  // namespace ark
