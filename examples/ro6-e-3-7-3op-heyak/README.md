# `ro6_e_3_7`（难 16 紧急「圆石技艺」）三人特解轴示例

本目录收录了一条由 AI 攻略工作流搜索并固化的 53 步固定帧 Lua 战术轴，用于演示 ArkRogue 的 CLI 攻略复现与验证流程。

> [!NOTE]
> **仅作 AI 工作流效果测试演示**：本示例在 [spec.json](spec.json) 中手动调整了双刺箱（双珍稀恶笼草 `(4,7)` / `(3,6)`）及随机出怪设置，在原版游戏相同随机数下可能无法复刻实现。

## 关卡与编队条件

- **主题与关卡**：主题 6「沉沦者的黑流树海」`ro6_e_3_7`（难 16、`zone_3`、`floor=3`、`normal_zone_visits=3`，无分队、无藏品）
- **固定随机变量**：双刺箱 `trap_322_shrbox` 位于 `(4,7)`、`(3,6)`；随机出怪 `up / up / up / t2`；随机种子 `34567`
- **三人编队**（满潜精二满级专三）：
  - **霍尔海雅**（`char_4027_heyak`，三技能，模组 `uniequip_004_heyak` Lv3）：利用大披风（0 扣点）进门触发模组回技力与浮空控场
  - **望**（`char_2027_wang`，二技能，模组 `uniequip_002_wang` Lv3）：高台零反伤位持续铺子控线与主输出
  - **凯尔希·思衡托**（`char_1052_kalts2`，三技能「破梏重生」）：治疗保线并通过战术锚点触发霍尔海雅与望的二次部署
- **参考结果**：通关（`win`），`0` 永久损失、`1` 临时/护盾损失、`0` 干员阵亡（共 53 步操作）

## 复现命令

```powershell
# 1. 严格校验单场规格
./arkrogue.cmd validate examples/ro6-e-3-7-3op-heyak/spec.json --strict

# 2. 无头确定性高速复现，同时导出战报与可读作业步骤
./arkrogue.cmd lua run examples/ro6-e-3-7-3op-heyak/strategy.lua --spec examples/ro6-e-3-7-3op-heyak/spec.json --headless --deterministic --speed-scale 100 --out .local/ro6-3op-report.json --guide-out .local/ro6-3op-guide.md

# 3. 有头 1× 标准渲染观战复现
./arkrogue.cmd lua run examples/ro6-e-3-7-3op-heyak/strategy.lua --spec examples/ro6-e-3-7-3op-heyak/spec.json --speed-scale 1
```

更多攻略任务、离线简报、站位查询与复验命令见 [命令手册](../../docs/guide/cli.md)。
