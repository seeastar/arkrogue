#pragma once

#include "il2cpp.h"

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>

namespace ark {

struct ActionOutcome {
    bool ok = false;
    std::string code;
    std::string message;
    std::uint32_t instance_uid = 0;
    std::uint32_t card_uid = 0;
    std::string target_id;
    std::string phase;
};

// 统一封装原版合法操作路径：部署、技能开/关、撤退、装置交互与同帧暂停批操作。
class BattleActionExecutor {
public:
    class ScopedPause final {
    public:
        ScopedPause(il2cpp::Runtime& runtime, il2cpp::Object* controller);
        ~ScopedPause();
        ScopedPause(const ScopedPause&) = delete;
        ScopedPause& operator=(const ScopedPause&) = delete;

    private:
        il2cpp::Runtime& runtime_;
        il2cpp::Object* controller_ = nullptr;
        std::int32_t pause_key_ = 0;
        bool restore_ = false;
    };

    BattleActionExecutor(il2cpp::Runtime& runtime, il2cpp::Object* controller)
        : runtime_(runtime), controller_(controller) {}

    struct DeployCheck {
        std::optional<int> required_cost;
        std::optional<bool> card_in_hand;
        std::optional<float> respawn_remaining_seconds;
        std::optional<std::uint32_t> occupant_uid;
        std::string occupant_id;
        std::optional<bool> tile_buildable;
    };
    struct SkillCheck {
        std::string skill_state;
        std::optional<float> sp;
        std::optional<int> max_sp;
        bool can_trigger_skill = false;
        bool can_retrigger_skill = false;
    };

    ActionOutcome CanDeploy(std::optional<std::uint32_t> uid, std::string_view id,
                            int row, int col, DeployCheck& details, il2cpp::Object* resolved = nullptr);
    ActionOutcome CanSkill(std::optional<std::uint32_t> uid, std::string_view id,
                           SkillCheck& details, il2cpp::Object* resolved = nullptr);

    ActionOutcome Deploy(std::optional<std::uint32_t> card_uid, std::string_view char_id,
                         std::int32_t row, std::int32_t col, std::string_view direction,
                         bool immediate_paused = true);
    ActionOutcome TriggerSkill(std::optional<std::uint32_t> unit_uid, std::string_view char_id,
                               std::string_view extra = {}, bool immediate_paused = false);
    ActionOutcome Withdraw(std::optional<std::uint32_t> unit_uid, std::string_view char_id,
                           bool immediate_paused = false);
    ActionOutcome InteractDevice(std::optional<std::uint32_t> device_uid,
                                 std::optional<std::pair<std::int32_t, std::int32_t>> pos,
                                 std::string_view extra = {}, bool immediate_paused = false);

private:
    ActionOutcome CheckDeploy(std::optional<std::uint32_t> uid, std::string_view id,
                              int row, int col, il2cpp::Object*& tile, DeployCheck* details, il2cpp::Object* resolved = nullptr);
    ActionOutcome CheckSkill(std::optional<std::uint32_t> uid, std::string_view id,
                             il2cpp::Object*& unit, SkillCheck* details);
    il2cpp::Runtime& runtime_;
    il2cpp::Object* controller_;
};

}  // namespace ark
