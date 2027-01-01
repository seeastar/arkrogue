# 单场规格参数（`arkrogue-spec-v1`）

`arkrogue-spec-v1` 是 ArkRogue 的自包含单场集成战略配置 JSON 格式。机器校验定义见 [battle-spec.schema.json](../../schemas/cli/battle-spec.schema.json)，完整可运行示例见 [examples/](../../examples)。

## 主题规则与示例

六个主题共用编队、藏品和入场字段。将主题编号填入 `topic_id`，把该主题的专属配置放在 `topic` 下。主题 1 至 5 为实验性支持，具体生效条件和验证范围见各主题规则。

| 主题编号 | 单场规则 | 配置示例 |
| --- | --- | --- |
| `rogue_1` | [傀影与猩红孤钻](../development/topics/rogue-1.md) | [普通关](../../examples/rogue1-normal.json)、[难度 15](../../examples/rogue1-n15.json) |
| `rogue_2` | [水月与深蓝之树](../development/topics/rogue-2.md) | [普通关](../../examples/rogue2-normal.json)、[难度 18](../../examples/rogue2-n18.json) |
| `rogue_3` | [探索者的银凇止境](../development/topics/rogue-3.md) | [普通关](../../examples/rogue3-normal.json)、[难度 15](../../examples/rogue3-n15-chaos.json) |
| `rogue_4` | [萨卡兹的无终奇语](../development/topics/rogue-4.md) | [普通关](../../examples/rogue4-normal.json) |
| `rogue_5` | [岁的界园志异](../development/topics/rogue-5.md) | [难度 9](../../examples/rogue5-normal.json) |
| `rogue_6` | [沉沦者的黑流树海](../development/topics/rogue-6.md) | [普通关](../../examples/rogue6-normal.json)、[藏品与天气](../../examples/rogue6-relics-weather.json) |

---

## 一、最小可运行示例

```json
{
  "schema": "arkrogue-spec-v1",
  "topic_id": "rogue_6",
  "stage": "ro6_n_1_2",
  "operators": [
    { "id": "维什戴尔", "skill": 3 },
    "char_124_kroos"
  ],
  "seed": 12345
}
```

使用 `arkrogue validate <spec.json>` 查看阻断错误、生效警告、联动提示和生效清单。脚本可加 `--json` 读取结构化报告和冻结后的 `battle_input`。

---

## 二、顶层字段总表

| 字段 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `schema` | 是 | 常量字符串 | — | 必须为 `"arkrogue-spec-v1"` |
| `topic_id` | 是 | 非空字符串 | — | 主题编号，可通过 `arkrogue catalog topics` 查询。本文示例使用 `"rogue_6"`（沉沦者的黑流树海） |
| `stage` | 是 | 字符串或对象 | — | 关卡选择（见第三节） |
| `operators` | 是 | 非空数组 | — | 参战干员列表，至少 1 名（见第四节） |
| `defaults` | 否 | 对象 | 见第四节 | 整队默认练度配置，单个干员字段可覆盖 |
| `squad` | 否 | 字符串 / 对象 / `null` | `null` | 所选分队，支持原版编号或唯一中文名（见第五节） |
| `relics` | 否 | 数组 | `[]` | 携带藏品列表，每项支持编号、中文名或带层数对象（见第五节） |
| `topic` | 否 | 对象 | 主题默认值 | 主题扩展，由对应主题的 Schema 校验（见第六节） |
| `entry` | 否 | 对象 | 见第七节 | 入场资源、基础部署费用、既有干员增益和藏品随机效果目标 |
| `emergency_operators` | 否 | 字符串数组 | `[]` | 本场临时或紧急招募的参战干员，多名同编号干员按实际出战次数填写 |
| `seed` | 否 | 整数 | `1` | 本场随机种子，范围 `0`–`2147483646` |
| `box_layout` | 否 | 对象 | 无宝箱 | 地图宝箱摆放配置（见第八节） |
| `special_enemies` | 否 | 对象 | 无特殊事件 | 随机特殊敌人出场事件配置（见第八节） |
| `random_spawns` | 否 | 对象 | 按种子随机 | 通用随机出怪/装置槽位手动选择配置（见第八节） |

---

## 三、`stage` 关卡选择

可以填写关卡字符串，或填写包含 `id` 的对象。主题 6 的追猎选择用 `topic.is_hunting` 配置。

| 字段 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | 是 | 非空字符串 | — | 原版关卡编号（如 `"ro6_n_1_2"`）或唯一普通难度原版中文名；可用 `arkrogue catalog stages --topic <主题编号>` 查询 |

> 按中文名解析时只匹配 `difficulty == "normal"` 且 `variant == "original"` 的条目。如需紧急作战或特殊变种，请直接填写对应的原版关卡编号。

---

## 四、`defaults` 与 `operators[]` 干员与练度

只选干员时可以直接填写编号或中文名，例如 `"char_124_kroos"`。需要设置技能、模组或个别练度时使用对象。

### 字段表

| 字段 | 所属位置 | 必填 | 类型 / 允许值 | 缺省行为 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `id` | `operators[]` | 是 | 非空字符串 | — | 干员原版编号（如 `"char_1035_wisdel"`）或唯一中文名（如 `"维什戴尔"`）；可用 `arkrogue catalog operators` 查询 |
| `template` | `operators[]` | 否 | 非空字符串 | 默认形态 | 升变或职业模板编号 |
| `skill` | `operators[]` | 否 | 整数 `1`–`3` | `1`（若该干员有战斗技能） | 出战技能序号（从 1 开始）；无战斗技能的干员不可指定 |
| `elite` | `defaults` / `operators[]` | 否 | 整数 `0`–`2` 或 `"max"` | `"max"`（最高精英化阶段） | 精英化阶段；所选阶段必须为该干员支持 |
| `level` | `defaults` / `operators[]` | 否 | 整数 `1`–`100` 或 `"max"` | `"max"`（当前精英化阶段满级） | 干员等级；不得超过所选精英化阶段上限 |
| `skill_level` | `defaults` / `operators[]` | 否 | 整数 `1`–`7` | `7`（自动夹紧到上限） | 通用技能等级 |
| `mastery` | `defaults` / `operators[]` | 否 | 整数 `0`–`3` | `0`（自动夹紧到上限） | 技能专精等级 |
| `battle_masters` | `operators[]` | 否 | `"max"`、`null` 或对象数组 | 黑流树海（`rogue_6`）的机械师和界园（`rogue_5`）的电弧默认启用全部最高等级战斗精通 | `"max"` 启用全部最高等级，`[]` 或 `null` 关闭。非空数组只启用列出的精通，如 `[{"id":"master_radian_6","level":2}]`。等级为 1–3，编号不能重复。其他干员或主题组合不能启用 |
| `module` | `defaults` / `operators[]` | 否 | `0`、`null`、`"max"` 或 `{"id": "<模组ID>", "level": 1..3}` | `null`（不装备模组） | 模组配置（见下方规则） |
| `trust` | `defaults` / `operators[]` | 否 | 整数 `0`–`200` | `200` | 信赖百分比 |
| `potential` | `defaults` / `operators[]` | 否 | 整数 `1`–`6` | `1` | 潜能等级 |

界面新建编队或切换主题时，默认使用最高精英阶段、满级、技能 7 级、专精 3、信赖 200、潜能 6 和自动最高常规模组。导入规格时，省略的字段沿用上表默认值。特限模组需要手动指定。

### 覆盖与上限规则

1. **优先级**：`arkrogue run` 命令行覆盖参数（`--level` / `--mastery` / `--module` / `--trust`）> `operators[]` 单干员字段 > `defaults` 全局默认 > 干员默认练度。
2. 从 `defaults` 继承的 `skill_level`、`mastery` 和 `potential` 超过干员可用上限时，会降至实际可用值并发出警告。单干员显式填写的数值超限时会阻断开战。
3. **`module` 三种写法**：
   - `0` 或 `null`：关闭模组；
   - `"max"`：自动选取目录中第一个满足当前精英化与等级解锁条件的常规模组，并设为最高等级（无符合条件模组时退回无模组）；
   - `{"id": "<模组编号>", "level": 1..3}`：精确指定模组及等级。

---

## 五、`squad` 与 `relics[]` 分队与藏品

`squad` 和 `relics[]` 中的每一项支持两种写法：

- **简写字符串**：`"rogue_6_band_1"` 或中文名（自动按 `layer: 1` 解析）；
- **带层数对象**：`{"id": "<编号或中文名>", "layer": <非负整数>}`（`layer` 范围 `0`–`2147483647`）。

`squad` 可省略或设为 `null` 表示不带分队。用 `arkrogue catalog squads --topic <主题编号> --json` 查分队说明，用 `arkrogue catalog relics --topic <主题编号> --json` 查藏品的 `inputs`。其中 `binding` 是既有增益编号，`binding_source` 说明来源的招募或选择约束，`random_target` 表示是否可指定藏品随机效果目标。

---

## 六、`topic` 主题扩展

用 `arkrogue catalog topic <主题编号> --json` 读取主题的 `topic_schema`、字段标签、分组和目录数据来源。主题扩展的诊断路径从 `/topic` 开始。

### 战术道具

水月、银凇、萨卡兹、界园和黑流树海可在战前选择一件战术道具，省略 `topic.active_tool` 表示不携带。通过 `arkrogue catalog exploration --topic rogue_5 --json` 查看界园的 `active_tools` 列表。若旧目录缺少此列表，运行 `arkrogue setup` 从已固定材料重新生成目录。

例如在界园的 `topic` 中填写 `"active_tool": "rogue_5_active_tool_2"`，战斗开始时获得三枚地雷。更换道具时替换编号。只能填写当前主题的一个编号，不能指定层数或张数。旧规格不填写该字段时保持原有行为。

战前确认区和 `validate` 会列出手选道具、藏品与通宝提供的装置、关卡手牌和地图预置装置。`brief --json` 的 `device_sources` 提供相同明细。自动获得的装置不占手选槽位，随机赠送只列候选。部署减费单独显示。

### 主题 6 的其他字段

| 字段 | 类型 | 缺省行为 |
| --- | --- | --- |
| `is_hunting` | 布尔 | 沿用关卡条目的追猎属性。显式切换时，该关卡须有对应变种 |
| `exploration` | 对象 | 沿用主题默认探索状态 |
| `scraps` | 对象 | 空库存，见第八节 |
| `wind_direction` | `UP`、`RIGHT`、`DOWN` 或 `LEFT` | 沿用原版方向。仅沙尘生效时可指定 |
| `blackflow_group` | 非空字符串 | 不额外开启猎犬隐藏组。仅黑流地脉生效时可指定（早/中期选最少数量组，晚期选最多数量组），候选组可用 `arkrogue catalog stage <id>` 查询 |

### `topic.exploration` 探索上下文与天气

| 字段 | 必填 | 类型 / 允许值 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `grade` | 否 | 整数 `0`–`18` | 不启用 | 难度/保密等级（映射至当前目录对应的 `difficulty_id`） |
| `floor` | 否 | 整数 `>= 1` | `null` | 当前楼层编号 |
| `zone_index` | 否 | 整数 `>= 0` | `null` | 区域索引 |
| `region_kind` | 否 | `"normal"` 或 `"portal"` | 不指定 | 所在区域类型：普通区域或特殊/传送区域 |
| `zone_id` | 否 | 非空字符串 | `null` | 原版区域编号；与 `region_kind` 同时填写时须一致 |
| `normal_zone_visits` | 否 | 整数 `>= 0` | `null` | 整体累计进入普通区域次数（含首次进入，用于区域强化） |
| `zone_into_visits` | 否 | 整数 `>= 0` | 不指定 | 取得入区触发类藏品后累计进入适用区域的次数（楼层不能自动推导该值） |
| `main_weather_id` | 否 | 非空字符串 | `null` | 主天气编号（如 `"rogue_6_weather_2_c"`） |
| `sub_weather_id` | 否 | 非空字符串 | `null` | 副天气编号 |
| `in_weather` | 否 | 布尔 | `false` | 当前节点是否处于天气覆盖区域内 |
| `is_weather_source` | 否 | 布尔 | `false` | 当前节点是否为天气源点 |
| `variations` | 否 | 字符串数组 | `[]` | 生效的区域异变编号列表（需在 `region_kind` 为 `"portal"` 时使用） |
| `developments` | 否 | 字符串数组 | `[]` | 生效的发展/节点修饰编号列表 |

主题 6 的区域累计、藏品与零件入场效果见[黑流树海规则](../development/topics/rogue-6.md)。

### 主题 4（萨卡兹的无终奇语）

`rogue_4` 支持常规行动难度 0 至 18。省略 `topic.variant` 时默认使用最新替换图，填 `0` 可指定原图。宝箱位置、天灾年代的额外年代之刺和构想召唤取决于所选地图。

携带诡谲断章专属藏品时须填写 `topic.exploration.zone_id`。普通区域只计入「论断」层数，断章区域还会启用专属效果。切换区域时保留规格中的完整藏品列表。

`topic.fragment.carry_operators` 最多指定 3 名参战干员。普通规格与冻结输入超限都会被拒绝。导入旧规格后可自行取消多选的干员，再生成战斗输入。历史重构「土石遗骨」仅影响探索，勾选后不会改变 `topic.fragment.count`。详见[萨卡兹单场规则](../development/topics/rogue-4.md)和[规格示例](../../examples/rogue4-normal.json)。

### 主题 2（水月与深蓝之树）

支持波涛迭起 0 至 18（`mode: "normal"`）和浪静风平（`mode: "casual"`，自动应用静音小队）。波涛迭起难度 1 起填写 `topic.exploration.normal_zone_visits`。可用 `topic.san`、`topic.battle_dice`、`topic.dice_roll`、`topic.squad_buffs`、`topic.variations` 和公共 `entry.char_buffs`（排异反应/进化）指定本场状态。见[水月单场规则](../development/topics/rogue-2.md)和[普通关示例](../../examples/rogue2-normal.json)。

### 主题 3（探索者的银凇止境）

普通模式支持挑战自然 0 至 15。难度 5 起填写 `topic.exploration.normal_zone_visits`。可用 `topic.chaos`、`topic.variations`、`topic.totem_effects` 和 `topic.temporary_operators` 指定本场状态。见[银凇单场规则](../development/topics/rogue-3.md)和[普通关示例](../../examples/rogue3-normal.json)。

### 主题 1（傀影与猩红孤钻）

`rogue_1` 支持正式调查 0 至 15（`mode: "normal"`）和古堡观光（`mode: "casual"`，自动应用静音小队），无跨层区域叠乘强化。可用 `topic.exploration.developments`（兼容旧顶层 `topic.developments`）、`topic.development_override`、`topic.variations`（幻觉）、`topic.fusions`（幻觉融合）、`topic.capsules`（猩红剧目）和 `topic.active_tool` 指定本场状态，并支持 `box_layout`（无主的财富 `trap_051_vultres`）、`special_enemies` 与 `random_spawns`。见[傀影单场规则](../development/topics/rogue-1.md)、[普通关示例](../../examples/rogue1-normal.json)和[高难示例](../../examples/rogue1-n15.json)。

---

## 七、`entry` 入场状态

| 字段 | 必填 | 类型 / 范围 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `hp` | 否 | 整数 `>= 1` | `8` | 入场当前目标生命值 |
| `max_hp` | 否 | 整数 `>= 1` | `8` | 入场最大目标生命上限 |
| `shield` | 否 | 整数 `>= 0` | `0` | 入场临时生命（护盾） |
| `gold` | 否 | 整数 `>= 0` | `8` | 入场持有源石锭 |
| `remain_population` | 否 | 整数 `>= 0` | `6` | 入场剩余希望/人口 |
| `initial_cost` | 否 | 整数 `>= 0` | 不覆盖 | 覆写原版关卡选项中的基础部署费用（随后由原版继续叠加关卡和藏品效果；不得超过原版关卡 `maxCost`） |
| `char_buffs` | 否 | 对象数组 | `[]` | 按 `{"id": "<既有增益编号或唯一中文名>", "operators": ["<干员编号或唯一中文名>"]}` 指定已形成的入场增益。同一增益的受益者合写为一项 |
| `random_targets` | 否 | 对象数组 | `[]` | 按 `{"relic_id": "<已持有藏品编号或唯一中文名>", "operators": ["<干员编号或唯一中文名>"]}` 明确指定藏品随机效果的本场目标。藏品及效果须能唯一对应，人数按原版效果要求校验 |

以下为片段。目标干员须已列在 `operators` 中，随机效果藏品须已列在 `relics` 中。名称有歧义时使用目录编号。同编号有多个参战实例时，既有增益和随机目标需用冻结输入的槽位索引表达。`emergency_operators` 可以重复列同编号，次数不得超过实际参战人数。

```json
{
  "relics": ["rogue_6_relic_legacy_52"],
  "entry": {
    "char_buffs": [{"id": "rogue_6_from_relic_1", "operators": ["芬"]}],
    "random_targets": [{"relic_id": "rogue_6_relic_legacy_52", "operators": ["芬"]}]
  },
  "emergency_operators": ["芬"]
}
```

---

## 八、`box_layout`、`special_enemies` 与 `topic.scraps`

### `box_layout`（地图宝箱）

```json
"box_layout": {
  "stage_id": "ro6_n_1_3",
  "boxes": [
    { "type": "trap_323_shsbox", "row": 1, "col": 4 }
  ]
}
```

| 字段 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| `stage_id` | 是 | 非空字符串 | 绑定的原版关卡编号，必须与本场解析出的关卡一致 |
| `boxes` | 是 | 数组 | 宝箱列表，每项含 `type`（宝箱装置 ID）、`row`（整数 `>= 0`）、`col`（整数 `>= 0`）；可用格由 `arkrogue catalog stage <id>` 查询 |

### `special_enemies`（随机特殊敌人）

```json
"special_enemies": {
  "stage_id": "ro6_n_1_3",
  "events": ["1:0:0"]
}
```

| 字段 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| `stage_id` | 是 | 非空字符串 | 绑定的原版关卡编号，必须与本场解析出的关卡一致 |
| `events` | 是 | 去重字符串数组 | 特殊敌人出场事件键列表，可由 `arkrogue catalog stage <id>` 查询 |

### `random_spawns`（随机出怪选择）

```json
"random_spawns": {
  "stage_id": "ro6_n_5_8",
  "selections": {
    "0:1:r1": "pack:a",
    "0:1:r2": "pack:f"
  }
}
```

| 字段 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| `stage_id` | 是 | 非空字符串 | 绑定的原版关卡编号，必须与本场解析出的关卡一致 |
| `selections` | 是 | 对象（`槽位ID -> 分支ID`） | 可只填写需要锁定的槽位，未填写的槽位仍由原版按种子随机抽取；可用槽位与各分支敌人摘要通过 `arkrogue catalog stage <id>` 查询 |

### `topic.scraps`（零件库存）

| 字段 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `items` | 是 | 对象（`零件ID -> 数量`） | — | 各零件持有数量，每个值须为 `1`–`99` 的整数；库存总数按值之和自动汇总 |
| `limit` | 是 | 整数 `>= 0` | — | 当前零件容量上限 |
| `value` | 是 | 整数 `>= 0` | — | 已结算的零件总估值 |
| `used_move_scrap` | 否 | 布尔 | `false` | 本场是否使用加工品/移动零件进入 |

---

## 九、常见勾稽关系

| 级别 | 检查内容 | 处理方式 |
| --- | --- | --- |
| 警告 | 已选实托邦理念，但 `in_weather` 为 `false` | 本场跳过该理念的战斗效果。若本场实际位于天气覆盖内，设置 `in_weather: true` |
| 警告 | `is_weather_source: true`，但 `in_weather` 为 `false` | 天气源标记未计入。按节点实际覆盖和天气源状态填写 |
| 警告 | 计数藏品用字符串简写 | 沿用 `layer: 1`。已知累计次数或层数时用对象填写，零次用 `layer: 0` |
| 警告 | 入区藏品缺少 `topic.exploration.zone_into_visits` | 本场跳过该入区增益。填入获得后实际累计的适用区域次数 |
| 警告 | 使用库存估值的藏品缺少 `topic.scraps` | 沿用估值 `0`。填写移动前库存与已经结算的 `value` |
| 警告 | 绑定类藏品未配置 `entry.char_buffs` | 未计入对应既有增益。填写已经确认的来源和本场受益者 |
| 警告 | 有随机目标藏品，未配置 `entry.random_targets` | 由原版随机选择。要复现已知目标时，明确填写藏品和本场干员 |
| 警告 | 持有白模鸟、涂装黎博利或白模鱼，未用加工品进入或当前为追猎 | 本场不触发这项移动效果。按真实移动方式和地图状态填写 |
| 警告 | 队伍默认技能等级或专精超过干员上限 | 生效清单显示调整后的数值，可按干员分别填写 |
| 提示 | 有宝箱候选格但省略 `box_layout` | 用 `catalog stage <id>` 查询可选格和装置类型，可显式留空 |
| 提示 | 有随机特殊敌人事件但省略 `special_enemies` | 从关卡详情选择事件，也可以明确填空列表 |
| 提示 | 有通用随机出怪槽位但省略 `random_spawns` | 用 `catalog stage <id>` 查询各槽位与分支摘要并按需锁定，省略时按种子随机 |
| 提示 | 有可切换的追猎变种 | 用 `topic.is_hunting` 明确选择 |
| 提示 | 沙尘生效但省略 `topic.wind_direction` | 可指定风向，省略时沿用原版选择 |
| 提示 | 黑流地脉生效、有候选猎犬组但省略 `topic.blackflow_group` | 可用 `catalog stage <id>` 查询候选组并指定出怪组，省略时不开启额外隐藏组 |
| 提示 | 当前为黑潭但省略 `variations` | 可查询并选择一项乌托邦，或明确填写空列表 |

默认仅阻断错误拒绝通过。需要警告也阻止通过时，使用 `validate`、`run` 或 `start` 的 `--strict`。联动提示说明可选配置。

## 十、与冻结输入（`arkrogue-battle-input-v1`）的关系

公共入场配置编译到 `roguelike.entry`。主题 6 的零件库存和风向写到可选的 `roguelike.topic_entry`。冻结输入绑定生成时的材料与目录身份。若切换材料或旧目录完成升级后，当前身份与冻结输入不再匹配，请用原规格重新校验并导出冻结输入。仅重跑 `setup` 不意味着需要重建同一份材料；参见[客户端兼容与材料复用](client-compatibility.md)。

- **入口 1（规格文件）**：面向日常配置与人工编写，由 `arkrogue validate` / `run` / `start` 自动投影并编译为冻结输入。
- **入口 2（`--frozen <battle-input.json>`）**：面向外部工具直接提交绑定了 `material_version`、`catalog_sha256`、`source_manifest_sha256` 的冻结输入（`arkrogue-battle-input-v1`）。
- 如需获取某一规格对应的标准冻结输入，可直接运行 `arkrogue validate <spec.json> --json` 并提取其中的 `battle_input` 字段；详细契约见 [Player v1 契约](../integration/protocol-v1.md)。
