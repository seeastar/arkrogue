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
    struct GlobalState {
        std::uint32_t frame = 0;
        float elapsed_seconds = 0.0f;
        std::int32_t cost = 0;
        std::int32_t max_cost = 0;
        std::optional<float> cost_rate;
        float cost_timer_period_seconds = 0.0f;
        bool cost_locked = false;
        std::int32_t life_point = 0;
        std::int32_t temp_life_point = 0;
        std::int32_t max_life_point = 0;
        std::int32_t remaining_enemies = 0;
        std::int32_t remaining_deploy_limit = 0;
        std::optional<int> active_wave;
        bool paused = false;
    };
    struct CardState {
        std::uint32_t card_uid = 0;
        std::string id;
        std::string kind;
        std::int32_t cost = 0;
        bool in_hand = false;
        bool ready_to_spawn = false;
        float respawn_remaining_seconds = 0.0f;
        std::int32_t remaining_count = 0;
        bool occupies_deploy_limit = true;
    };
    struct DeviceState {
        std::uint32_t instance_uid = 0;
        std::string id;
        std::string kind;
        std::string collection;
        int row = 0;
        int col = 0;
        bool predefined = false;
        bool interactable = false;
        bool active = false;
        std::optional<float> sp;
        std::optional<int> charge;
    };
    struct UnitDetail {
        Unit base;
        std::string direction;
        float shield = 0.0f;
        float barrier = 0.0f;
        float atk = 0.0f;
        float def = 0.0f;
        float magic_res = 0.0f;
        float attack_speed = 0.0f;
        float move_speed = 0.0f;
        int block_cnt = 0;
        int taunt_level = 0;
        int weight = 0;
        bool has_attack_range = false;
        bool is_boss = false;
        bool is_invincible = false;
        bool is_transitioning = false;
        bool is_blocking = false;
        std::optional<std::uint32_t> blocked_by_uid;
        std::optional<float> distance_to_exit;
        std::uint32_t card_uid = 0;
        std::optional<std::uint32_t> owner_uid;
        std::optional<std::uint32_t> owner_card_uid;
        bool predefined = false;
        bool has_skill = false;
        std::string skill_id;
        std::optional<float> sp;
        std::optional<int> max_sp;
        std::string skill_state;
        std::optional<float> skill_remaining_seconds;
        std::optional<float> skill_remaining_progress;
        std::optional<int> skill_charges;
        std::optional<int> skill_trigger_count;
        bool skill_is_used_up = false;
        bool can_trigger_skill = false;
        bool can_retrigger_skill = false;
        bool can_manual_stop = false;
        bool skill_is_ammo = false;
        std::optional<int> skill_ammo;
        std::optional<int> skill_max_ammo;
        bool skill_is_overload = false;
        bool skill_is_overloaded = false;
        std::optional<float> skill_overload_ratio;
        std::optional<float> skill_overload_remaining_progress;
        bool skill_has_chant = false;
        bool skill_in_chant = false;
        std::optional<float> skill_chant_progress;
        std::optional<bool> skill_toggled;
        std::vector<std::pair<int, int>> attack_range_tiles;
        std::vector<std::uint32_t> blocked_enemy_uids;
    };
    BattleStateView(il2cpp::Runtime& runtime, il2cpp::Object* controller, const BattleInspection& inspection)
        : runtime_(runtime), controller_(controller), inspection_(inspection) {}
    std::vector<Unit> Units(bool character) const;
    GlobalState ReadGlobal() const;
    std::vector<UnitDetail> UnitDetails(bool character) const;
    std::optional<UnitDetail> FindUnit(bool character, std::optional<std::uint32_t> uid, std::string_view id) const;
    std::vector<CardState> CardStates() const;
    std::vector<DeviceState> DeviceStates() const;
    std::string SnapshotJson() const;
    std::string GlobalFields() const;
    std::string UnitFields(il2cpp::Object* unit, bool character) const;
    std::vector<std::string> Cards() const;
    std::vector<std::string> Devices() const;

private:
    Unit ReadUnit(il2cpp::Object* unit, bool character, bool friendly) const;
    UnitDetail ReadUnitDetail(il2cpp::Object* unit, bool character, bool friendly) const;
    il2cpp::Runtime& runtime_;
    il2cpp::Object* controller_;
    const BattleInspection& inspection_;
};
}  // namespace ark
