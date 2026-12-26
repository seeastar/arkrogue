# ArkRogue 自动解题流程

## 第一步　离线拆解

沿用当前数据目录，先执行 `arkrogue brief <规格> --summary --roster-options --out .local/brief.json`。先读费用行，记下初始费用、自然回费速度、费用上限和部署上限。若缺失，标为未知。地图从上向下画，坐标以左下角为原点，行向上、列向右。列出装置和宝箱的坐标与触发条件、地形、敌人双抗与能力、确定波次和并发峰值。按威胁出现的时间、路线和后果归纳 3 至 5 条核心难点。把随机分支和无法估算的效果单列。

禁止全文读取 `.local/brief.json` 或 `.local/scout.json`。按[简报与战报字段参考](briefing-and-report.md)只取所需字段。只有原表描述和 `blackboard` 仍无法解释隐藏机制时，才到 PRTS 核对单个词条，注明来源和仍未知之处。

## 第二步　针对机制选人

对照[战斗速查](combat-fundamentals.md)和[主题速查](topic-mechanics.md)，用户锁定编队时保持原练度，只比较可调整的技能、模组与站位，指定干员池时只在池内筛选，缺少解法要说明缺口。自主配队时按难点用 `catalog operators --query <机制> --json` 检索（可叠加 `--profession`、`--position` 过滤职业与站位类型），按控制覆盖、技力回转、费用、攻击与间隔初筛前五名，再用 `catalog operator <干员>` 核实特性、天赋、技能持续方式、技力与模组。明确每名干员解决哪个威胁，避免套用固定编队。检查投锋回费期间的阻挡变化、召唤物合体条件等。逐项核对每个候选技能，说明为何优于该干员的其他技能。

1. 效果能否解决对应路线的威胁，敌人是否免疫。
2. 初始技力、消耗、回复方式和持续时间能否赶上首波与下一波。
3. 是否满足反隐、控制、治疗、驱散、增益或阻挡变化等必要条件。
4. 按敌人防御与法抗计算单段伤害，判断破甲、减抗和总伤是否够用。

禁止凭印象先定热门强卡再补理由。写入规格后运行 `validate --json`，必查 `summary.operators[*].module_resolution`、`warnings`（尤其 `cli.module_special_excluded_by_max`）与 `battle_input.operators`；仅实际入场装备可作为结论前提。

## 第三步　验证站位与关键数值

用 `range find <规格> --op <干员:技能> --cover-route <路线号> --avoid-device <装置名>` 找候选，再用 `range check <规格> --op <干员:技能> --row <行> --col <列> --dir <方向>` 核对两种状态。换模组改射程或需单独核对普攻/技能范围时，加 `--module`、`--scope`、`--range-id` 或 `--extra-tiles`。检查 `dynamic_range_warnings`，标出需在运行时用 `api.in_attack_range` 确认的目标。额外伤害和实际索敌另行验证。

用最终规格或简报运行 `calc cost --events`、`calc skill --deploy-at`、`calc dps --window` 和 `calc survival --duration`。算出开局及换人时的费用与部署位、首轮和后续技能与波次的时间差、射程内总伤和击杀时间、齐射承伤和单奶或双奶下可阻挡的秒数。未建模的效果要列出假设和保守估值，缺数据时说明缺口。禁止默认够费、能击杀或能存活，也禁止跳过机制分析和预验直接试跑。

## 第四步　汇报并等待确认

《战前分析与大思路》固定分四段汇报。

1. 关卡难点清单，注明路线与时限。
2. 默认提出 3 条思路，逐路说明各项难点由谁应对、用什么技能及理由。
3. 分别给出各路离线预验结论，给出坐标朝向、费用余量、技能时间差、击杀时间、承伤与治疗余量。
4. 未确认的前提、是否建议空过侦察及理由。

参考[战斗速查](combat-fundamentals.md)中的宏观战术原型。各路至少在战术机制、主杀伤区或防线位置、改变职责的技能或模组搭配、留场保活或撤退轮转上有实质区别。同一方案移动一格或调整 30 帧只算变体。极简单关可说明理由后减至 1～2 路。

默认等待用户确认后才启动 Player、侦察、试跑、搜索、复验或续跑。只有用户在本次指令中明确要求全自动执行时才跳过等待。仅请求离线分析时到此结束。

## 第五步　实测、修正与交付

### 建立任务或继续已有任务

先用 `arkr status --json` 确认数据目录和材料。用 `arkr validate battle.json --json` 核对实际装备、关卡和随机条件。跨种子时先锁定宝箱、特殊敌人和随机出怪槽位，否则种子也可能改变这些条件。更换关卡、练度或藏品应另建任务。

```powershell
arkr new pot6 --spec battle.json --goal zero-loss --allow-temp-loss --allow delay,return_t,silver_delay
arkr brief --task pot6 --summary --roster-options
arkr scout --task pot6
```

仅需通关时用 `--goal win`。零损目标默认同时限制永久和临时损失。允许临时损失仍须通关且未损失永久生命。侦察会开战，只有接敌时间等疑点需要核实才执行。

继续任务时用 `arkr resume pot6`，先看已选基准、重要判断和未决场次。旧资料先用 `arkr import pot6 old-study --plans old-plans --allow delay --preview` 盘点，再去掉 `--preview` 导入。导入保留原件，缺失的基准不能从笔记推定。通信中断或超时先用 `arkr recover pot6` 核对原归档。明确可续跑且仍获准开战后，才用 `arkr recover pot6 --continue`。

### 首次试验和局部变化

用 [Lua 控轴手册](lua-api.md)编写策略。用 `api.can_deploy`、`api.can_skill` 预检，关键前提失效可用 `api.abort` 留下原因。首次给出完整参数，核实后显式选择起点。以下编号仅为示例。

```powershell
arkr try pot6 --script plan.lua --params base.json
arkr select pot6 1.1 --reason "前两波部署稳定，继续调整回场时机"
arkr try pot6 --vary delay=33,35,36
arkr show pot6 2 --event first-loss
arkr show pot6 2.2 --event death --frames 4800..5000
arkr compare pot6 2.1 2.2
```

每轮先读短摘要，只在需要证据时查询。用 `--event exit` 区分扣点、无扣点与未知离场，用 `--event unit --unit char_1045_svash2` 看多次部署和各实例的输出、治疗与采样最低生命比例。查看操作错误用 `--event error`。不要把同帧离场当成确定因果，或把最后一次命中当成完整阵亡原因。配置不符或证据不全不能宣称达标。

### 有限搜索与取舍

```powershell
arkr search pot6 --vary delay=30..40 --seeds 12345,101,202
arkr search pot6 --plan opening.json
```

只在获准范围内调整参数。默认上限为 12 乘以种子数，重复引用原场次不增加独立样本。需要联动的参数用计划文件的 `cases`，允许交叉的独立参数才写入 `vary`。下例是 3 对时机与 4 个延迟共 12 组，要求截至第 4900 帧不损失永久生命，再比较全场阵亡次数。

```json
{
  "schema": "arkrogue-search-v1",
  "seeds": [12345, 101, 202],
  "vary": {"delay": [33, 34, 35, 36]},
  "cases": [
    {"return_t": 136, "silver_delay": 3.8},
    {"return_t": 136, "silver_delay": 4.2},
    {"return_t": 132, "silver_delay": 3.5}
  ],
  "require": [{"metric": "permanent_loss", "through_frame": 4900, "max": 0}],
  "order": [{"metric": "operator_deaths", "direction": "min"}]
}
```

先检查各组种子覆盖、失败和未知样本。阶段达标后另跑全局。若无人达标，核实首次扣点、干员阵亡、费用和技能时机。比较保活与撤退回费再部署，连续几轮没有改善就检查是否需要换战术。不得擅自放宽用户约束。搜索不会替换基准。仅在明确选择、放弃方向、确认机制、突破或交接时写理由，例如 `arkr note pot6 2 --kind rejected --reason "当前站位下三个延迟均无法守住末波，保留原基准"`。

### 复验与交付

仅以配置相符、记录完整且无预期外异常的胜局交付。先按峰值操作数找出需要简化的片段，扩大部署与开技窗口。明确选好最终候选后，单独检查标准渲染，再按交付形式执行适用的微扰复验。

```powershell
arkr verify pot6 --mode script --standard-render
arkr verify pot6 --mode script --jitter-frames 3 --samples 5
arkr verify pot6 --mode replay --jitter-frames 3 --samples 5
arkr export pot6 --out guide
arkr close pot6
```

动态策略每次操作延迟 0 到 3 帧，暂停批次只在入口延迟一次。定帧回放测试前后 3 帧的操作窗口。两种形式都交付时各取 5 个样本，分别说明总尝试、正常胜败局、任务达标、严格零损胜局、操作错误和未完成场次。写清触发信号、容错范围、失败样本与未验证项。任务结束只关闭当前任务的空闲实例。
