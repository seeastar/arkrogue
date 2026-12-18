# 战斗数值与机制速查

先从 `brief --summary` 找出会突破防线的敌人、出现位置和时间。再用 `catalog operator` 查看候选干员的技能、天赋与模组，按实际练度估算。下面的简式只适合筛选方案。关卡符文、伤害下限、减伤、闪避和技能特殊结算都可能影响结果。

## 先算一击，再算整轮

- 物理伤害通常按单次攻击数值减有效防御。攻击 900 对防御 800，单段基础伤害约 100。三段各算一次防御。高甲优先比较高倍率单击、削防、绕过防御的伤害。若靠削防，核对减益能否先于输出生效。
- 法术伤害通常按单次攻击数值乘以 `(100 - 有效法抗) / 100`。法抗 75 时，基础法伤只剩四分之一。比较减法抗、穿透与物理输出，留意敌人附近提供法抗的光环。
- 真实伤害跳过防御和法抗，仍要核对关卡对真实伤害的修正、无敌与阶段切换。元素损伤先消耗元素值，耗尽才触发爆发。爆发冷却期间通常无法继续积累。元素伤害有独立抗性，按攻击实际伤害折算的损伤还会间接受双抗影响。
- 先区分固定属性、百分比加成和独立倍率。同类可相加的两个攻击加成各 20% 时合计 40%，再乘独立的 150% 技能倍率，得到基础值的 210%。固定值加入哪一步取决于效果类别。对照技能描述和 `blackboard`，不要把所有百分比连乘。
- 用敌人在射程内的停留时间估计可攻击次数。计入首次攻击延迟、技力回复类型、弹药、技能持续时间与转火。治疗量充足也要核对单次承伤是否超过当前生命。

## 索敌与应对

同等条件下，敌方远程单位通常优先攻击后部署的目标。先下输出再下承伤位，核对嘲讽、隐匿、迷彩及特殊索敌。干员通常先攻击自身阻挡的目标，再按剩余路径等规则选敌。优先对空、重量或职业限制可能改变顺序。

| 观察到的机制 | 要验证的动作 |
| --- | --- |
| 反伤装置或敌人 | 用 `range find` 排除直接覆盖，再查溅射、弹射、全图攻击与召唤物。必须击破时先估算承伤和治疗窗口。 |
| 隐匿、迷彩 | 分开核实可选中和可受伤条件。安排反隐或合法阻挡，注意不可阻挡单位。 |
| 飞行单位 | 查普攻与技能是否能对空，确认航线经过有效射程。 |
| 高威胁远程或控制 | 分散站位，以承伤位吸引火力，预留解控、替换或提前击杀的时间。 |
| 阻挡数变化 | 对照开技能、眩晕和撤退后的剩余阻挡数，给漏过的敌人留第二个阻挡位。 |
| 多阶段首领 | 找出转阶段触发点、无敌结束与新路线，错开爆发。阶段数本身不能确定无敌时长。 |

机制参考见 PRTS 的[伤害分类](https://prts.wiki/w/伤害分类)、[元素](https://prts.wiki/w/元素)与[索敌](https://prts.wiki/w/索敌)。

## 按机制和数值初筛

以下 PowerShell 7 示例在源码根目录运行，先设置 `$env:PYTHONUTF8='1'`、`$env:PYTHONPATH='src'`，并用 `./arkrogue.cmd brief examples/rogue6-normal.json --summary --out .local/brief.json` 生成示例简报。实际使用时换成本场规格，所有命令沿用同一数据目录。

~~~powershell
./arkrogue.cmd catalog operators --query 晕眩 --json | python -c "import json,sys
rows=[]
for r in json.load(sys.stdin):
    a=r['attributes']
    if not a or not a['attack_interval'] or not a['atk']: continue
    for s in r['skills']:
        if '晕眩' not in (s['description'] or '') or s['sp_type_name']!='time' or s['duration_mode']!='timed' or not s['sp_cost']: continue
        d=s['duration']
        rows.append((round(d/(d+s['sp_cost']),3),round(a['atk']/a['attack_interval']),r['name'],s['name'],a['cost'],s['sp_cost']))
print(sorted(rows,reverse=True)[:5])"
~~~

前两列是技能持续占比与无防御目标的基础每秒攻击量。先按费用、初动与回转排除赶不上战斗的候选，再用 `catalog operator <干员>` 精读。仅在全程持续控制时才可把持续占比当作控制覆盖率。单次眩晕用实际控制秒数除以周期，连续触发须合并重叠时段，排除自身眩晕、概率和免疫影响。比较破甲时将实际攻击、间隔和目标防御代入下方伤害示例。

## 部署费用与回费衔接速查

~~~powershell
python -c "import json
from arkrogue.spec.calc import simulate_cost_timeline
b=json.load(open('.local/brief.json',encoding='utf8'))
e=b['economy']['effective']
a,c=b['panels']['operators'][:2]
events=[dict(type='deploy',id=a['id'],cost=a['cost']),dict(type='deploy',id=c['id'],cost=c['cost'],at=6),dict(type='gain',amount=6,at=19),dict(type='retreat',id=a['id'],at=20)]
print(simulate_cost_timeline(e['initial_cost'],e['cost_increase_time'],events,max_cost=e['max_cost'],character_limit=e['character_limit']))"
~~~

事件按输入顺序执行。自然回费从零秒起按整费累积，省略部署时间时等待到费用足够。指定时间失败时看缺口和等待帧，失败动作不改变编队。示例假定芬在第 0 秒部署，第 19 秒回 6 费。示例规格中第 6 秒下克洛丝还差 3 费，去掉 `at=6` 可计算最早部署时间。撤退默认返还实付费用的一半向下取整，同一实例再次部署仍传首部署费用，另查再部署冷却。多名同编号干员要用不同实例标识。停止回费时段另算。

## 技能选型与冷却轴对齐速查

~~~powershell
python -c "import json
from arkrogue.spec.calc import skill_windows
op=json.load(open('.local/brief.json',encoding='utf8'))['panels']['operators'][0]
s=op['skill']
plan=skill_windows(0,s['initial_sp'],s['sp_cost'],0,sp_type=s['sp_type_name'],attack_interval_sec=op['attack_interval'],wave_windows=[(18,21),(35,40)])
print(plan['windows'][:2],plan['waves'])"
~~~

示例按芬瞬发回费计算，假设就绪即用，示例波次须换成实际接敌时间。持续技能填实际秒数，期间暂停回复。无限持续技能传负值（如 `-1`）时只生成单次就绪后的永续窗口；弹药技能需另建假设。攻击回复假定每击回复一点且不断攻击，只给最短时间。受击回复不生成固定周期。`active_at_start` 表示波次开始时技能生效，`overlaps` 表示有交集，`wait_seconds` 是尚需等待的秒数。时间按每秒 30 帧向上取整。

## 承伤、治疗保人与阻挡时长速查

~~~powershell
python -c "import json
from arkrogue.spec.calc import hit_damage,dps_summary,survival_check
p=json.load(open('.local/brief.json',encoding='utf8'))['panels']
a=p['operators'][0]
e=next(x for x in p['enemies'] if x['name']=='提亚卡乌战士')
print(dps_summary(a['atk'],a['attack_interval'],target_def=e['def'],target_hp=e['hp'],window=20))
hit=dict(damage_per_hit=hit_damage(e['atk'],target_def=a['def']),interval=e['attack_interval'])
heal=dict(heal_per_hit=300,interval=2.85)
for n in (0,1,2): print(n,survival_check(a['hp'],[hit],heals=[heal]*n,duration=20))"
~~~

示例假定双方只用物理普攻，首次命中在一个完整间隔后，多段攻击用 `hits`，法术用 `damage_type='arts'` 与 `target_res`，真实伤害用 `'true'`。穿透先扣固定值再按比例折算。将芬换成本场重装，将假设的单次 300 治疗和间隔换成实际面板，多怪同时攻击时传入多个伤害源。先检查单击和齐射，再看平均净掉血速度与预计存活秒数。`stable` 为真时存活时间为 `None`，只说明平均治疗足够且能承受一次齐射。治疗延迟、溢出、转火和后续连续爆发仍需核对。
