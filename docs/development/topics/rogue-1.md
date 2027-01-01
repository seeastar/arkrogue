# 傀影与猩红孤钻单场规则

傀影（`rogue_1`）是内置主题，目前为实验性支持。已有安装缺少傀影目录或仍保留旧版过渡目录时，在原数据目录运行 `arkrogue setup`。单场配置描述进入战斗时的状态，不模拟此前的探索路线、奖励结算或招募过程。

- [普通关示例](../../../examples/rogue1-normal.json)使用正式调查难度 0 和两个成长节点。
- [高难示例](../../../examples/rogue1-n15.json)使用正式调查难度 15、紧急作战「与虫为伴」、慎想症、霜牡与雪牝与支援补给站。

```powershell
arkrogue catalog exploration --topic rogue_1 --json
arkrogue validate examples/rogue1-n15.json
```

## 配置选项

以下字段都放在 `topic` 下。关卡、分队、藏品和常规编队沿用[公共配置](../../guide/battle-spec.md)。

| 字段 | 填写方式 |
| --- | --- |
| `mode` | `normal`（默认，正式调查 0–15）或 `casual`（古堡观光，对应 `modeDifficulty=1`，自动应用「“静音小队”」`rogue_1_relic_a01` 攻击/防御 +35%、生命 +45%）。 |
| `exploration.grade` | 正式调查难度 0 至 15，默认 0。傀影无跨层百分比区域叠乘强化。 |
| `exploration.zone_id` | 可选区域编号（`zone_1`–`zone_6` 为普通区域，`portal_zone_1`–`4` 为特殊区域）。 |
| `exploration.developments` | 已解锁剧场成长节点编号列表（45 项）。按原表 `needAllFrontNode=true` 校验全部前置并合计战斗属性和部署上限。兼容旧顶层字段 `developments`，两处不能同时填写。 |
| `development_override` | 可按字段覆盖成长合计（`attack_percent`、`defense_percent`、`hp_percent`、`deployment_slots`）。 |
| `variations` | 本层幻觉编号列表（13 项 `variation_1`–`13`）。已重建 6 项战斗相关幻觉：`variation_6`（敏感：目标生命损失 ×2）、`variation_7`（臆想：敌方攻防血 +10%）、`variation_8`（生存：我方与非领袖敌方攻 +50%/攻速 +50，我方每秒真伤 50、敌方每秒真伤 100）、`variation_9`（谨慎：同时部署人数 −1）、`variation_10`（焦虑：敌方移速 ×2、目标生命 +5）、`variation_12`（颓废：八职业初始技力 +15、回技 −80%、技力消耗 ×0.3）；其余探索项标为不适用。 |
| `fusions` | 正式调查 11 级起的幻觉融合编号列表（7 项 `variation_14`–`20`）。已重建全部 4 项战斗融合：`variation_14`（慎敏症：敌方出场后每秒攻 +1%，上限 50 层）、`variation_16`（慎想症：八职业再部署 +100%、生命 +100%、防御 +100%）、`variation_17`（怒想症：紧急作战启用隐藏组 `extra`）、`variation_20`（慎存症：我方部署与敌方出场冰冻 10 秒）；探索融合标为不适用。非紧急关勾选怒想症会发出告警且不生效。 |
| `capsules` | 正式调查 6 级起的猩红剧目编号列表（26 项 `rogue_1_capsule_1`–`26`），按原表 `maskType` 区分适用节点。已重建 `capsule_1`（目标生命 +5）、`capsule_6`（我方攻血 +15%）、`capsule_7`（《赫里亚之辉》：紧急作战临时支援干员，需配合 `temporary_operators`）、`capsule_8`（紧急非领袖移速 −50%）、`capsule_15`（宝箱被触碰目标生命 −1，`rogue_1_encore_vultres_kill`）、`capsule_19`（我方攻 +30% / 血 −30%）、`capsule_20`（猩红《赫里亚之辉》：紧急作战启用隐藏组 `extra`）、`capsule_21`（紧急非领袖血 +100% / 移速 −75%）。非紧急关选择仅紧急剧目会发出告警且不生效。 |
| `temporary_operators` | 与剧目 `rogue_1_capsule_7`（《赫里亚之辉》）联动：紧急作战勾选该剧目时须指定 1 名临时支援干员（名称、编号或完整练度对象），写入 `topic_entry.temporary_operators`。 |
| `active_tool` | 任选一种战术道具（`rogue_1_active_tool_1`–`6`），按原表提供装置卡。 |

## 地图宝箱与结局藏品联动

傀影地图中的隐藏宝箱「无主的财富」（`trap_051_vultres`，覆盖 62 关共 154 个候选格）已接入公共 `box_layout` 体系，可在 Web UI 小地图点击选位摆放或通过 `box_layout` 字段指定。

原表正向结局切换与结局关提示涵盖：

- `ro1_b_6`（覆水难收）持有 `rogue_1_relic_m16`（「残破的玩偶」）时自动切换至 `ro1_b_7`（别无所求）；`ro1_b_7` 同时提示可选藏品 `rogue_1_relic_m18`（「空白遗书」，使【伤心的大锁】自愈能力失效）。
- `ro1_b_8`（诸事不顺）提示可选藏品 `rogue_1_relic_m21`（「恍悟」）；持有 `rogue_1_relic_n02`（「初幕」）时自动切换至 `ro1_b_9`（再启新篇），`ro1_b_9` 提示「初幕」与「恍悟」。

## 难度与原表差异说明

按原版 `roguelike_topic_table` 与 `gamedata/battle/buff_template_data` 重建：

- **N5**：所有精英和领袖敌人的生命值 +20%。
- **N10（原表差异说明）**：`difficulties[10].ruleDesc` 文本描述为「紧急作战和险路恶敌中，敌人的攻击力和生命+15%」，但原表机制物品 `rogue_1_lv10_f` 的 `buffs` 实际定义为 `atk=1.2`、`max_hp=1.2`（+20%）。单场按原表机制物品 `rogue_1_lv10_f`（+20%）重建，并在 `provenance` 中显式记录该差异；仅在紧急作战与首领关生效。
- **N12**：结局战斗的难度提升，首领节点（`node_type == 4`）注入 `level_hidden_group_enable`（`key="reforge"`）；非首领节点不触发。
- **N14**：所有精英和领袖单位登场后 20 秒内受到物理和法术伤害 −50%、攻击力 +30%（复用 `rogue_2_enroll_3_difficulty_18` 模板）。
- **其余档位（N1–N4、N6–N9、N11、N13、N15）**：属探索流程（幻觉/融合/剧目解锁、手稿与初始藏品、招募希望等），在 `provenance` 中标记为不适用。

## 独立 Player 验证

材料版本 `26-12-23-16-38-06-15908684` 下，同一常驻无头进程依次切换 9 场 `rogue_1` 战斗（完成后优雅退出）：

- **与虫为伴（`ro1_n_1_1`）第 300 帧**：
  - 正式调查 N0 基准：部署上限 `6`，芬（格 `(3,4)`）生命 `1325`；`enemy_1101_plkght` 生命 `2800` / 移速 `0.45`，`enemy_1007_slime` 生命 `550` / 移速 `0.5`。
  - 古堡观光（静音小队）：芬生命增至 `1921`（+45%），敌人面板保持不变。
  - 宝箱布局（`trap_051_vultres` 置于 `(3,5)`，第 120 帧）：场内读到 `trap_051_vultres`（生命 `100`）。
- **与虫为伴紧急（`ro1_e_1_1`）第 300 帧**：
  - 正式调查 N0 基准：芬生命 `1325`，`enemy_1101_plkght` 生命 `5320` / 移速 `0.45`，`enemy_1007_slime` 生命 `1045` / 移速 `0.5`。
  - 正式调查 N15 + 慎想症（`variation_16`）+《霜牡与雪牝》（`rogue_1_capsule_6`）+《七丘的狼母》（`rogue_1_capsule_8`）+ 支援补给站（`rogue_1_active_tool_1`）：芬生命增至 `2849`（×2.15）；`enemy_1101_plkght` 生命增至 `6384`（×1.20）、移速降至 `0.225`（×0.50）；`enemy_1007_slime` 生命增至 `1254`（×1.20）、移速降至 `0.25`（×0.50）；手牌出现 `trap_009_battery`（费用 `10`）。
  - 正式调查 N15 + 猩红《霜牡与雪牝》（`rogue_1_capsule_19`）+ 猩红《七丘的狼母》（`rogue_1_capsule_21`）：芬生命降至 `928`（×0.70）；`enemy_1101_plkght` 生命增至 `12768`（×1.20×2.00）、移速降至 `0.1125`（×0.25）；`enemy_1007_slime` 生命增至 `2508`（×1.20×2.00）、移速降至 `0.125`（×0.25）。
- **开门请当心（`ro1_b_1`）第 240 帧**：
  - 正式调查 N0 → N15：领袖 `enemy_2003_rockman` 生命从 `80000` 增至 `115200`（×1.20 N5 × 1.20 N10）；普通敌人 `enemy_1015_litamr` 生命从 `3400` 增至 `4080`（仅 ×1.20 N10）。
- **结局关联动（`ro1_b_6` + `rogue_1_relic_m16`「残破的玩偶」，第 120 帧）**：自动切换并加载 `ro1_b_7`（别无所求），在场读到领袖 `enemy_2018_csdoll`（生命 `300000`）。
