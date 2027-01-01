# 岁的界园志异单场规则

主题编号为 `rogue_5`。常规行动的单场战斗配置目前为实验性支持。战斗窗口只绑定一个主题，换主题前需要退出当前常驻会话。已有数据目录如果只含主题 6，重新执行一次 `setup` 补建主题目录。

## 运行示例

在仓库根目录使用已配置的 Python 环境，或将命令前缀替换为便携包中的 `./arkrogue.cmd`。

~~~powershell
python -m arkrogue catalog stages --topic rogue_5
python -m arkrogue catalog exploration --topic rogue_5 --json
python -m arkrogue validate examples/rogue5-normal.json
python -m arkrogue serve --topic rogue_5 --detach
python -m arkrogue start examples/rogue5-normal.json
~~~

等窗口回到 `EnvironmentReady` 再提交下一场。退出时执行 `python -m arkrogue session quit`。带有实验性提示的配置可试跑，`--strict` 会拒绝带警告的输入。

## 配置

以[常规行动难度 9 示例](../../../examples/rogue5-normal.json)为起点。公共字段见[单场规格](../../guide/battle-spec.md)。下表的字段都写在 `topic` 内。

| 字段 | 说明 |
| --- | --- |
| `exploration.grade` | 请君入园难度 0 至 18。省略时按 0 处理。普通和紧急由关卡编号区分，常规行动的模式值为 2。 |
| `exploration.zone_id` | 原表区域编号。选择 `zone_sky_1`、`zone_sky_2` 或 `zone_sky_3` 会启用特殊区域与残识节点。 |
| `exploration.normal_zone_visits` | 含首次进入的普通区域累计次数，难度 4 起必填。特殊区域不增加次数。 |
| `exploration.developments` | 已解锁古今学识编号列表。校验前置，合并攻击、防御、生命和部署上限；支持《晓符篇》对便符的每秒生命流失，以及难度节点在 3、6、9 级对对应分队的升级。 |
| `variant` | 原表基础地图为 0，替换地图从 1 开始。未填写时按难度自动选择已知高难度替换图（难度 16 起 `ro5_b_7`、难度 18 对应 38 个高难度关卡选用 DLC2 地图）；显式填写时作为手动覆盖。预览第一张替换图可用 `catalog stage ro5_n_1_1@1 --topic rogue_5`。规格仍使用基础关卡编号。 |
| `copper.active_effects` | 已生效的通宝数组。每项填写 `id` 和实际 `layer`。通宝的品相随原表引用展开，允许不同通宝实例携带相同的品相子效果并各自保留层数。只需要一个子效果时可直接填效果编号。 |
| `extra_buffs` | 直接指定原表附加效果编号和层数。手工填写重复或与通宝展开结果重复时拒绝编译。只接受当前目录可解析的条目。 |
| `wrath` | 已确定的岁时编号列表（支持全部 56 个具体岁时状态）。实际等级、平息状态和已确定的职业组合以编号为准。同组只能选一项。 |
| `candle.holders` | 伺烛客干员编号或姓名。数量受出战编队限制。 |
| `sky` | 可指定 `zone_type`、`sp_zone_node_type`、`fail_protect` 与 `battle_fail_display`。未指定时保留原版默认值或采用所选区域的映射。 |
| `enemy_hp_ratios` | 已知原版敌人实例编号时可填 `id` 和 0 至 1 之间的 `ratio`。完整的历史战斗快照仍无法恢复。 |

公共的 `squad`、`relics` 使用原版引用。同名分队请用编号。难度藏品按原版等效等级选择版本。招募、投钱、商店、探索收益和初始资源变化只接收已经结算的结果。未填写的生命、生命上限、临时生命、源石锭和剩余希望取该难度的原表初始值。月度小队及深入探索没有独立的模式模拟。

例如在示例的 `topic` 中替换以下三个字段，可以同时试验一项通宝和已平息的伺烛客增益。

~~~json
{
  "copper": {"active_effects": [{"id": "rogue_5_copper_F_18_a", "layer": 1}]},
  "wrath": ["rogue_5_wrath_6_d"],
  "candle": {"holders": ["维什戴尔"]}
}
~~~

## 效果与证据

根据原版主题表与[请君入园难度资料固定修订](https://prts.wiki/index.php?title=岁的界园志异&oldid=458419)重建 0 至 18 档常规行动难度规则、区域强化、残识节点、古今学识与全部 56 个具体岁时状态，生成原版 `outerBuffs` 输入：

- 区域强化按累计进入普通区域的次数逐次施加，排除名单与装置名单与原版目标筛选保持一致。
- 难度 5 起使用 `enemy_damage_resistance[inf]`（普通、精英与指定装置为 10%，领袖自难度 14 起为 20%）。
- 难度 7 以下的残识节点使用 `rogue_5_enemy_sp_zone_attri_up` 并在残识节点对指定装置施加生命 ×0.5、攻击 ×0.75。
- 难度 10 至 18 覆盖受符攻击下降与高难范围元素损伤、雕伥生命与易屏障、岁攻击与拍击再部署时间、瑕强化、敌人与装置攻速、后兽生命与困难召唤分支切换、飞兽与岁兽剑火攻击、岁时联动牌数、难度 18 的 `extra_enemy` 隐藏波次以及朔壳闪避。
- 岁时覆盖全部 12 组 56 个具体状态（含第一组各职业组合及平息周期伤害、第二组费用增加与平息卡牌减费、第四组平息临时生命、第七组非秉烛额外承伤、第八组化物攻血和平息、第九组眩晕、第十组沉睡及平息额外承伤、第十一组隐藏干员形象与初始费用、第十二组技力回复及平息排除自身）。

冻结输入在 `roguelike.generated_effects.provenance` 中记录来源、材料版本和验证状态。所有由本主题编译器生成的结果均保持 `reconstructed` 身份。会话记录保留 `outcome` 和完整的 `input`，胜负独立于效果可信度。

## 尚未覆盖与待确认边界

- 重复干员的伺烛客实例对应关系、官方随机岁时的上游职业抽取/升级/平息过程，以及探索中通宝的组合、获得与变化过程仍需调用方提供已结算状态。
- 残识历史战斗快照（`battleSnapshot`）、特殊节点失败保护与结算返回流程，以及藏品或历史事件引起的其他地图替换尚未完整覆盖。
- 需要这些探索期或服务端状态时，单次胜负不能证明原版同条件可复现。
