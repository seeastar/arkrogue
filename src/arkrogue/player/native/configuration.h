#pragma once

#include "battle_axis.h"
#include "native_bindings.h"

#include <cstdint>
#include <filesystem>
#include <optional>
#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>
#include <variant>

namespace ark::il2cpp { class Runtime; }

namespace ark {

struct ModuleInput {
    std::string id;
    std::int32_t level;
};

struct BattleMasterInput {
    std::string id;
    std::int32_t level;
};

struct OperatorInput {
    std::string id;
    std::string base_id;
    std::string template_id;
    std::string skin_id;
    std::string skill_id;
    std::int32_t phase;
    std::int32_t level;
    std::int32_t potential_rank;
    std::int32_t favor_battle_phase;
    std::int32_t skill_index;
    std::int32_t skill_level;
    std::optional<ModuleInput> module;
    std::vector<BattleMasterInput> battle_masters;
};

struct BlackboardValueInput {
    std::string key;
    float value;
    std::optional<std::string> value_string;
};

using LevelGridPosition = native::GridPosition;

struct RelicInput {
    std::string id;
    std::int32_t layer;
};

struct CharacterBuffInput {
    std::string id;
    std::vector<std::string> operators;
    std::vector<std::size_t> operator_indices;
};

struct RandomTargetInput {
    std::string feature_key;
    std::vector<std::string> operators;
    std::vector<std::size_t> operator_indices;
    std::int32_t relic_index;
    std::int32_t feature_index;
};

struct ScrapInventoryInput {
    std::int32_t count;
    std::int32_t limit;
    std::optional<std::int32_t> value;
};

struct TopicEntryInput {
    std::vector<RelicInput> extra_buffs;
    std::vector<std::string> candle_holders;
    std::string zone_type;
    std::string sp_zone_node_type;
    std::string battle_fail_display;
    std::optional<bool> fail_protect;
    std::optional<ScrapInventoryInput> scrap_inventory;
    std::string wind_direction;
    std::vector<std::size_t> fragment_carry_operator_indices;
    std::optional<bool> is_fragment_weight_limit;
    std::optional<std::int32_t> fragment_count;
    std::optional<bool> has_inspiration;
    std::optional<std::int32_t> san;
    std::vector<std::int32_t> dice_roll;
};

struct EntryStateInput {
    std::vector<std::string> emergency_operators;
    std::vector<CharacterBuffInput> char_buffs;
    std::vector<RandomTargetInput> random_targets;
    std::set<std::string> special_enemy_events;
    std::set<std::string> random_spawn_enable_actions;
    std::set<std::string> random_spawn_disable_actions;
    std::optional<std::int32_t> initial_cost;
    struct Box {
        std::string type;
        std::string source_level_id;
        std::string source_field;
        std::string source_alias;
        std::string branch_id;
        std::int32_t row;
        std::int32_t col;
    };
    std::optional<std::vector<Box>> boxes;
    std::set<std::string> replaced_box_types;
};

struct GeneratedEffectInput {
    std::string key;
    std::vector<BlackboardValueInput> blackboard;
    std::optional<std::string> enemy_db_id;
};

struct GeneratedEffectsInput {
    std::vector<GeneratedEffectInput> outer_buffs;
    std::vector<GeneratedEffectInput> runes;
    bool original_entry = false;
};

struct RuneSelectorInput {
    std::vector<std::pair<std::string, std::int32_t>> integer_fields;
    std::vector<std::pair<std::string, std::uint8_t>> byte_fields;
    std::vector<std::pair<std::string, std::optional<std::vector<std::string>>>> filters;
};

struct RuneInput {
    std::string key;
    std::vector<BlackboardValueInput> blackboard;
    std::optional<RuneSelectorInput> selector;
};

struct PackedRuneInput {
    std::optional<std::string> id;
    float points = 0;
    std::optional<std::string> mutex_group_key;
    std::optional<std::string> description;
    std::vector<RuneInput> runes;
};

struct OperationRecordContext {
    std::string account_id;
    std::int64_t start;
    std::string theme;
    bool use_record = false;
};

struct ReplaySessionContext {
    std::string topic_id;
    std::string stage_id;
    std::string journal_json;
    std::optional<std::uint32_t> duel_confirmation_frame;
};

struct TemporaryOperatorInput {
    OperatorInput character;
    std::int32_t player_instance_id;
};

struct LuaParameter {
    using Object = std::map<std::string, LuaParameter>;
    using Array = std::vector<LuaParameter>;
    std::variant<std::monostate, bool, std::int64_t, double, std::string, Object, Array> value;
};

struct LuaTrace {
    std::set<std::string> unit_ids;
    unsigned start = 0, end = 0;
};

struct LuaScriptContext {
    LuaTrace trace;
    LuaParameter params{LuaParameter::Object{}};
    std::string path;
    std::string sha256;
    std::string source;
    std::string experiment_id;
    std::string params_sha256;
    std::uint32_t max_instructions_per_tick = 200000;
};

struct BattleConfiguration {
    std::string topic_id;
    std::string material_version;
    std::string source_manifest_sha256;
    std::string snapshot_sha256;
    std::string source_json;
    std::string config_sha256;
    std::string catalog_sha256;
    std::string stage_id;
    std::string stage_name;
    std::string stage_code;
    std::string level_id;
    std::int32_t difficulty;
    bool normal = false;
    std::int32_t diff_group = 0;
    std::int32_t node_type = 0;
    std::vector<OperatorInput> operators;
    std::int32_t seed;
    std::int32_t hp;
    std::int32_t max_hp;
    std::int32_t shield;
    std::int32_t gold;
    std::int32_t remain_population;
    std::vector<RelicInput> relics;
    std::optional<RelicInput> squad;
    std::vector<GeneratedEffectInput> topic_outer_buffs;
    std::vector<TemporaryOperatorInput> temporary_operators;
    std::vector<std::pair<std::string, float>> enemy_hp_ratios;
    EntryStateInput entry;
    TopicEntryInput topic_entry;
    std::optional<GeneratedEffectsInput> generated_effects;
    std::optional<std::vector<PackedRuneInput>> rune_packages;
    std::optional<OperationRecordContext> operation_record;
    std::optional<ReplaySessionContext> replay;
    unsigned scout_interval = 0;
    std::optional<LuaScriptContext> lua_script;
    std::optional<AxisSessionContext> axis;
};

// 版本身份固定；仅空闲时接受已验证的新增文件，不替换已有内容。
struct PreparedResources {
    std::string material_version;
    std::optional<std::filesystem::path> scene_pairs_output;
    std::string manifest_name;
    std::string manifest_format;
    std::filesystem::path state_root;
    std::filesystem::path resource_root;
    std::string store_id;
    std::string source_manifest_sha256;
    std::string catalog_sha256;
    std::set<std::string> paths;
    std::set<std::string> initial_snapshots;
    std::map<std::string, std::string> file_hashes;
};

enum class SpineSkipMode { None, Mesh, Visual };

inline std::string_view SpineSkipModeName(SpineSkipMode mode) noexcept {
    switch (mode) {
    case SpineSkipMode::Mesh: return "mesh";
    case SpineSkipMode::Visual: return "visual";
    case SpineSkipMode::None:
    default: return "none";
    }
}

struct PlayerOptions {
    bool headless = false;
    bool no_graphics = false;
    bool client_clock = true;
    float speed_scale = 1.0f;
    bool unlock_fps = false;
    bool skip_audio_middleware = false;
    SpineSkipMode spine_skip = SpineSkipMode::None;
    bool fast_gc = false;
    bool manual_tick = false;
    unsigned manual_tick_budget = 64u;
    bool enable_commands = false;
    bool enable_diagnostics = false;
};

std::string RuntimeOptionsJson(const PlayerOptions& options);

// 只读取主线程上的固定输入快照；语义校验和目录解析由宿主配置模块负责。
BattleConfiguration ReadBattleConfiguration(il2cpp::Runtime& runtime,
                                            const std::filesystem::path& path);
std::filesystem::path ConfigurationPathFromCommandLine(const std::filesystem::path& launch_directory);
std::filesystem::path RecordsPathFromCommandLine(const std::filesystem::path& launch_directory);
PlayerOptions PlayerOptionsFromCommandLine();
PreparedResources ReadPreparedResources(il2cpp::Runtime& runtime, const std::filesystem::path& path,
                                       const std::filesystem::path& data_directory, void* log = nullptr);
BattleConfiguration ReadPreparedBattle(il2cpp::Runtime& runtime,
                                      const std::filesystem::path& record,
                                      const PreparedResources& resources);
PreparedResources ExtendPreparedResources(il2cpp::Runtime& runtime,
    const std::filesystem::path& record, const std::filesystem::path& data_directory,
    const PreparedResources& current);
std::string FileSha256(const std::filesystem::path& path);
std::string PeImageSha256(const std::filesystem::path& path);
std::string CachedPeImageSha256(const std::filesystem::path& path);
// 在加载原版程序集之前，核对本接入实际支持的二进制与元数据。
void VerifyRuntimeFiles(const std::filesystem::path& runtime_directory);
std::string TextSha256(std::string_view text);
inline std::string QuoteJson(std::string_view text) {
    constexpr char hex[] = "0123456789abcdef";
    std::string result = "\"";
    for (unsigned char c : text) {
        if (c == '"' || c == '\\') { result += '\\'; result += static_cast<char>(c); }
        else if (c < 0x20) { result += "\\u00"; result += hex[c >> 4]; result += hex[c & 15]; }
        else result += static_cast<char>(c);
    }
    return result + '"';
}
std::filesystem::path PathFromUtf8(std::string_view text);

}  // namespace ark
