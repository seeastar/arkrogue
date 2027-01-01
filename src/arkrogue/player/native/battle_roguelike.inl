// Roguelike table loading, battle entry and theme-specific presentation.
    void PreloadRoguelikeTopicTableIfAvailable(Object* lookup) {
        if (mode_table_loaded || lookup == nullptr) return;
        auto* table = Instance("Torappu", "RoguelikeTopicDB");
        auto* config = Call(table, "GetConfig");
        if (config == nullptr) return;
        auto* asset_path = runtime->GetField<Object*>(config, "assetPath");
        if (asset_path == nullptr) return;
        auto* manager = Instance("Torappu.Resource.AB", "ABResourceManager");
        auto* bundle_map = runtime->GetField<Object*>(manager, "m_assetNameToBundleInfoMap");
        if (bundle_map == nullptr) return;
        Object* bundle_info = nullptr;
        if (!ReadBox<bool>(*runtime, Call(bundle_map, "TryGetValue", {asset_path, &bundle_info})) ||
            bundle_info == nullptr) {
            return;
        }
        auto* bundle_name = runtime->GetField<Object*>(bundle_info, "name");
        if (bundle_name == nullptr) return;
        if (!ReadBox<bool>(*runtime, Call(lookup, "ContainsKey", {PersistentBundleKey(bundle_name)}))) {
            return;
        }
        const auto previous_step = step;
        step = "preload_roguelike_topic_table";
        if (!ReadBox<bool>(*runtime, Static(Type("Torappu.DB", "DBLoader"), "LoadTable", {table}))) {
            throw std::runtime_error("Original RoguelikeTopicDB load failed");
        }
        mode_table_loaded = true;
        step = previous_step;
    }

    void AddRelic(Object* list, Object* detail, const RelicInput& input, bool squad) {
        auto* item = New(Type("Torappu.UI.RoguelikeTopic", "RoguelikeTopicItemModel"), false);
        if (!ReadBox<bool>(*runtime, Token(nullptr, native::MethodId::GetRoguelikeItem, {String(configuration.topic_id), String(input.id), runtime->Unbox(item)})) ||
            runtime->GetField<std::int32_t>(item, "type") != (squad ? 12 : 9)) {
            throw std::runtime_error("Original roguelike item type mismatch: " + input.id);
        }
        auto* definitions = runtime->GetField<Object*>(detail, "relics");
        auto* definition = Keep(Call(definitions, "get_Item", {String(input.id)}));
        if (definition == nullptr) {
            throw std::runtime_error("Original relic definition is unavailable: " + input.id);
        }
        auto* buff = New(Type("Torappu.Battle", "BattleRoguelikeRelicBuff"), false);
        SetReference(buff, "relicData", definition);
        runtime->SetField(buff, "layer", input.layer);
        Call(list, "Add", {runtime->Unbox(buff)});
    }

    Object* RoguelikeTopicDetail() {
        auto* table = Keep(Static(Type("Torappu", "RoguelikeTopicDB"), "get_data"));
        auto* details = runtime->GetField<Object*>(table, "details");
        return Keep(Call(details, "get_Item", {String(configuration.topic_id)}));
    }

    void PopulateRelics(Object* input) {
        if (configuration.relics.empty() && !configuration.squad) return;
        auto* detail = RoguelikeTopicDetail();
        auto* list = runtime->GetField<Object*>(input, "relicBuffs");
        for (const auto& relic : configuration.relics) AddRelic(list, detail, relic, false);
        if (configuration.squad) AddRelic(list, detail, *configuration.squad, true);
    }

    void PopulateExtraBuffs(Object* input) {
        if (configuration.topic_entry.extra_buffs.empty()) return;
        auto* definitions = runtime->GetField<Object*>(RoguelikeTopicDetail(), "relics");
        auto* list = runtime->GetField<Object*>(input, "extraBuffs");
        for (const auto& extra : configuration.topic_entry.extra_buffs) {
            auto* definition = Keep(Call(definitions, "get_Item", {String(extra.id)}));
            if (!definition) throw std::runtime_error("Missing original extra buff: " + extra.id);
            auto* buff = New(Type("Torappu", "RoguelikeTopicExtraBuffData"), false);
            SetText(buff, "id", extra.id);
            SetReference(buff, "buffs", runtime->GetField<Object*>(definition, "buffs"));
            runtime->SetField(buff, "layer", extra.layer);
            Call(list, "Add", {buff});
        }
    }

    void PopulateOuterBuffs(Object* input, const std::vector<GeneratedEffectInput>& effects,
                            bool resolve_named_direction) {
        auto* list = runtime->GetField<Object*>(input, "outerBuffs");
        for (const auto& effect : effects) {
            auto* buff = New(Type("Torappu", "RoguelikeBuff"));
            SetText(buff, "key", effect.key);
            SetReference(buff, "blackboard", CreateBlackboard(effect.blackboard, resolve_named_direction));
            Call(list, "Add", {buff});
        }
    }

    void PopulateEntryState(Object* meta, Object* player) {
        if (const auto& inventory = configuration.topic_entry.scrap_inventory) {
            runtime->SetField(meta, "scrapInventoryCount", inventory->count);
            runtime->SetField(meta, "scrapInventoryLimit", inventory->limit);
            if (inventory->value) {
                runtime->SetField(meta, "scrapInventoryValue", *inventory->value);
            }
        }
        const auto& topic = configuration.topic_entry;
        if (!topic.zone_type.empty()) {
            runtime->SetField(meta, "zoneType", Enum("Torappu", "PlayerRoguelikeZoneType", topic.zone_type));
        }
        if (!topic.sp_zone_node_type.empty()) {
            runtime->SetField(meta, "spZoneNodeType", Enum("Torappu", "RoguelikeSpZoneNodeType", topic.sp_zone_node_type));
        }
        if (!topic.battle_fail_display.empty()) {
            runtime->SetField(meta, "battleFailDisplay", Enum("Torappu", "RoguelikeBattleFailDisplay", topic.battle_fail_display));
        }
        if (topic.fail_protect) runtime->SetField(meta, "isFailProtect", *topic.fail_protect);
        if (topic.is_fragment_weight_limit) {
            runtime->SetField(meta, "isFragmentWeightLimit", *topic.is_fragment_weight_limit);
        }
        if (topic.fragment_count) {
            runtime->SetField(meta, "fragmentCount", *topic.fragment_count);
        }
        if (topic.has_inspiration) {
            runtime->SetField(meta, "hasInspiration", *topic.has_inspiration);
        }
        if (topic.san) {
            runtime->SetField(meta, "san", *topic.san);
        }
        if (!topic.dice_roll.empty()) {
            auto* rolls = runtime->GetField<Object*>(meta, "diceRoll");
            for (const auto value : topic.dice_roll) {
                std::int32_t roll = value;
                Call(rolls, "Add", {&roll});
            }
        }
        if (!topic.fragment_carry_operator_indices.empty()) {
            auto* carried = runtime->GetField<Object*>(meta, "fragmentCarryCharUniqueList");
            for (const auto operator_index : topic.fragment_carry_operator_indices) {
                auto uid = OperatorUniqueId(operator_index, player);
                Call(carried, "Add", {&uid});
            }
        }
        if (!topic.candle_holders.empty()) {
            auto* holders = runtime->GetField<Object*>(meta, "hasCandleHolderBuffCharDict");
            std::map<std::string, std::int32_t> counts;
            for (const auto& id : topic.candle_holders) ++counts[id];
            for (auto& [id, count] : counts) Call(holders, "Add", {String(id), &count});
        }
        auto* emergency = runtime->GetField<Object*>(meta, "employCharDict");
        std::map<std::string, std::int32_t> emergency_counts;
        for (const auto& id : configuration.entry.emergency_operators) {
            ++emergency_counts[id];
        }
        for (const auto& [id, count] : emergency_counts) {
            std::int32_t value = count;
            Call(emergency, "Add", {String(id), &value});
        }
        if (configuration.entry.char_buffs.empty()) return;
        auto* detail = RoguelikeTopicDetail();
        auto* definitions = runtime->GetField<Object*>(detail, "charBuffData");
        auto* buffs = runtime->GetField<Object*>(meta, "charBuffs");
        for (const auto& input : configuration.entry.char_buffs) {
            auto* definition = Keep(Call(definitions, "get_Item", {String(input.id)}));
            if (definition == nullptr) throw std::runtime_error("Original character buff definition is unavailable: " + input.id);
            auto* buff = New(Type("Torappu", "RoguelikeGameCharBuffBattleData"), false);
            SetText(buff, "charBuffId", input.id);
            SetReference(buff, "buffs", runtime->GetField<Object*>(definition, "buffs"));
            auto* targets = NewField(buff, "charUniqueIds");
            SetReference(buff, "charUniqueIds", targets);
            for (const auto operator_index : input.operator_indices) {
                auto uid = OperatorUniqueId(operator_index, player);
                Call(targets, "Add", {&uid});
            }
            Call(buffs, "Add", {buff});
        }
    }

    void ConfigureRandomTargets(Object* player) {
        if (!configuration.entry.random_targets.empty() && !random_target_hook_installed) {
            auto* manager = Type("Torappu.Battle.Roguelike", "RoguelikeBattleManager");
            if (runtime->GetStaticField<Object*>(manager, "__Hotfix0_Init") != nullptr) {
                throw std::runtime_error("Original roguelike manager Init hook already has an owner");
            }
            random_target_hook_installed = true;
            // 原版 Init 完整执行后才替换缓存，保留随机流推进与其他初始化行为。
            ExecuteLua(R"lua(
local manager = CS.Torappu.Battle.Roguelike.RoguelikeBattleManager
xlua.private_accessible(manager)
xlua.private_accessible(CS.Torappu.Battle.Roguelike.Internal.CRandomTargetAttribute)
xlua.private_accessible(CS.Torappu.Battle.Roguelike.Internal.CRandomTargetAttributeRandomMulti)
require('xlua.util').hotfix_ex(manager, 'Init', function(self, ...)
  self:Init(...)
  local state = __ark_player_battle_lifecycle
  for _, choice in ipairs(state.randomTargets) do
    local input = self.m_input.relicBuffs[choice.relicIndex]
    local data = input.relicData.buffs[choice.featureIndex]
    assert(data.key == choice.key, 'Random target effect identity differs')
    local ordinal, expected = 0, 0
    for i = 0, self.m_input.relicBuffs.Count - 1 do
      local entry = self.m_input.relicBuffs[i]
      if entry.relicData == input.relicData and entry.layer == input.layer then
        expected = expected + 1
        if i <= choice.relicIndex then ordinal = ordinal + 1 end
      end
    end
    local matches = {}
    for i = 0, self.relics.Count - 1 do
      local relic = self.relics[i]
      if relic.data == data and relic.stackLayer == input.layer then
        matches[#matches + 1] = relic
      end
    end
    assert(#matches == expected and ordinal > 0, 'Random target relic instances differ')
    local cache = matches[ordinal].m_cachedCharacters
    local ids = choice.ids
    assert(cache ~= nil and cache.Count == #ids, 'Original random target count differs')
    local selected = {}
    for _, uid in ipairs(ids) do
      for j = 0, self.m_playerData.characters.Length - 1 do
        local character = self.m_playerData.characters[j]
        if character.uniqueId == uid then selected[#selected + 1] = character end
      end
    end
    assert(#selected == #ids, 'Configured target is not an original battle character')
    cache:Clear()
    for _, character in ipairs(selected) do cache:Add(character) end
    state.randomApplied = state.randomApplied + 1
  end
end)
)lua");
            if (runtime->GetStaticField<Object*>(manager, "__Hotfix0_Init") == nullptr) {
                throw std::runtime_error("Original random target initialization adapter was not installed");
            }
        }
        if (!random_target_hook_installed) return;
        std::string targets = "__ark_player_battle_lifecycle.randomTargets = {";
        for (const auto& choice : configuration.entry.random_targets) {
            targets += "{relicIndex=" + std::to_string(choice.relic_index) + ",featureIndex=" +
                std::to_string(choice.feature_index) + ",key=" + QuoteJson(choice.feature_key) + ",ids={";
            for (const auto operator_index : choice.operator_indices) {
                targets += std::to_string(OperatorUniqueId(operator_index, player)) + ",";
            }
            targets += "}},";
        }
        ExecuteLua(targets + "}; __ark_player_battle_lifecycle.randomApplied = 0");
    }

    void ConfirmRandomTargets() {
        if (random_targets_confirmed || configuration.entry.random_targets.empty()) return;
        auto* values = Keep(ExecuteLua("return __ark_player_battle_lifecycle.randomApplied == " +
            std::to_string(configuration.entry.random_targets.size())));
        if (values == nullptr || !ReadBox<bool>(*runtime, Keep(runtime->ArrayGetValue(values, 0)))) {
            throw std::runtime_error("Original random target cache adapter did not complete before battle readiness");
        }
        random_targets_confirmed = true;
    }

    Object* CreateRoguelikeInput(Object* in_params, Object* player) {
        auto* result = New(Type("Torappu.Battle.Roguelike", "RoguelikeInput"));
        EmptyCollection(result, "outerBuffs");
        EmptyCollection(result, "relicBuffs");
        EmptyCollection(result, "extraBuffs");
        PopulateRelics(result);
        PopulateExtraBuffs(result);
        if (configuration.generated_effects) {
            PopulateOuterBuffs(result, configuration.generated_effects->outer_buffs,
                               !configuration.generated_effects->original_entry);
        }
        PopulateOuterBuffs(result, configuration.topic_outer_buffs, false);
        runtime->SetField(result, "hp", configuration.hp);
        runtime->SetField(result, "maxHp", configuration.max_hp);
        runtime->SetField(result, "shield", configuration.shield);
        auto* meta = NewField(in_params, "roguelikeMeta", false);
        SetText(meta, "topicId", configuration.topic_id);
        runtime->SetField(meta, "mode", Enum("Torappu", "RoguelikeTopicMode", "NORMAL"));
        auto node_type = configuration.node_type;
        runtime->SetField(meta, "nodeType", node_type);
        auto* node = New(Type("Torappu", "RoguelikeDungeonNode"));
        Call(node, "set_originNodeType", {&node_type});
        auto* node_type_string = Keep(Call(node, "GetNodeTypeString"));
        if (node_type_string == nullptr) {
            throw std::runtime_error("Original roguelike node type string is unavailable");
        }
        SetReference(meta, "nodeTypeString", node_type_string);
        runtime->SetField(meta, "gold", configuration.gold);
        runtime->SetField(meta, "remainPopulation", configuration.remain_population);
        runtime->SetField(meta, "seed", configuration.seed);
        // 未配置的其他主题模块保留空集合；不从当前持有物品重建历史状态。
        for (const auto* field : {"tmpCharList", "charBuffs", "diceRoll", "boxInfo",
                                  "fragmentCarryCharUniqueList", "enemyHpInfo",
                                  "hasCandleHolderBuffCharDict", "employCharDict"}) {
            EmptyCollection(meta, field);
        }
        auto* enemy_hp = runtime->GetField<Object*>(meta, "enemyHpInfo");
        for (const auto& [id, ratio] : configuration.enemy_hp_ratios) {
            auto value = ratio;
            Call(enemy_hp, "Add", {String(id), &value});
        }
        auto* temporary_operators = runtime->GetField<Object*>(meta, "tmpCharList");
        for (const auto& op : configuration.temporary_operators) {
            Call(temporary_operators, "Add", {CreateOperator(op.character, op.player_instance_id, true)});
        }
        PopulateEntryState(meta, player);
        SetValue(result, "meta", meta);
        SetValue(in_params, "roguelikeMeta", meta);
        return result;
    }

    void EnsureRoguelikeTable() {
        if (!mode_table_loaded) {
            auto* table = Instance("Torappu", "RoguelikeTopicDB");
            if (!ReadBox<bool>(*runtime, Static(Type("Torappu.DB", "DBLoader"), "LoadTable", {table}))) {
                throw std::runtime_error("Original RoguelikeTopicDB load failed");
            }
            mode_table_loaded = true;
        }
    }

    Object* RoguelikeFailureMask(Object* plugin, native::MethodId& click) const {
        if (!IsAlive(plugin)) return nullptr;
        constexpr auto ui_namespace = "Torappu.Battle.UI";
        if (runtime->IsInstance(plugin, Type(ui_namespace, "UIRoguelikePlugin"))) {
            click = native::MethodId::ConfirmLegacyRoguelikeFailure;
            return plugin;
        }
        for (const auto* name : {"UIRoguelikePluginRL3", "UIRoguelikePluginRL04",
                                 "UIRoguelikePluginRL05", "UIRoguelikePluginRL06"}) {
            if (runtime->IsInstance(plugin, Type(ui_namespace, name))) {
                click = native::MethodId::ConfirmRoguelikeFailure;
                return runtime->GetField<Object*>(plugin, "m_failedPanel");
            }
        }
        return nullptr;
    }
