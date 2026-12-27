# 运行优化配置（`arkrogue-runtime-config-v1`）

ArkRogue 将 Player 的**时钟模式**与**运行加速优化项**与单场战斗规格（`arkrogue-spec-v1` / `arkrogue-battle-input-v1`）彻底解耦，避免切换性能参数污染单场规格的内容哈希。

所有优化项均支持配置化管理，并在每场归档 JSON、Lua 战报（`.lua.json`）以及常驻会话状态中显式记录实际生效的 `runtime_options`。

## 加载顺序与优先级

从低到高按以下三层合并（高优先级覆盖低优先级）：

1. **内置安全默认值**：默认使用 `clock_mode: "client"`（最贴近正式客户端），仅开启经实机验证 **L0 严格无损** 的呈现与帧率优化。
2. **配置文件**：
   - 自动发现：若 `<state>/runtime-config.json` 存在，自动加载并按 [runtime-config.schema.json](../../schemas/cli/runtime-config.schema.json) 校验；
   - 显式指定：通过 `--runtime-config <path.json>` 指定配置文件（替代 `<state>/runtime-config.json`）。
3. **命令行快捷参数**：`--client-clock`、`--deterministic`、`--speed-scale`、`--headless`、`--enable-diagnostics` 等显式 CLI 参数具有最高优先级；出现冲突（例如 `client` 模式下指定 `--speed-scale > 1` 或 `manual_tick: true`）时会立即拒绝并给出清晰报错。

> 常驻 Player 池（`serve` / `lua sweep --use-residents` / `arkr` 任务池）按完整的 `runtime_options` 指纹隔离，不会把不同时钟或不同优化配置的实例静默混用。

## 配置项清单与对原游戏影响说明

Schema 位置：[schemas/cli/runtime-config.schema.json](../../schemas/cli/runtime-config.schema.json)。除 `"schema": "arkrogue-runtime-config-v1"` 必填外，其余字段均可选，缺省时沿用当前启动模式的安全默认值。

| 配置项 | 类型 / 可选值 | 默认值（按模式） | 是否影响原游戏逻辑（实测依据） | 实测速度影响 |
| --- | --- | --- | --- | --- |
| `clock_mode` | `"client"` \| `"deterministic"` | **`"client"`** | **`"client"`**：不开启确定性捷径分支（`isDeterministic=false`），锁定 60Hz `Time.captureDeltaTime = 16667 / 1000000.0f`，完整运行 Unity 原生物理、动画烘焙、协程与 DOTween，最贴近正式客户端。<br/>**`"deterministic"`**：**影响原游戏（L2，S1–S8 实测 8/8 关分叉）**，开启游戏内置确定性分支，会改变物理同步、协程节奏、随机流与部分冷却/缓动，在极端高压关可能导致确定性获胜但客户端战败。仅建议用于高速粗筛。 | `"client"` 无头默认单实例 `4×–17×`；`"deterministic"` 可达 `9×–57×` |
| `unlock_fps` | `boolean` | `client` 无头 **`true`**；有头 **`false`** | **不影响原游戏逻辑（L0，8/8 全等）**。仅解除 `Application.targetFrameRate` 与 vSync 休眠限帧，不改变固定渲染步长 `16667 μs` 与每逻辑帧 2 次渲染帧比例（`ticks_per_render=0.50`）。`client` 有头关闭时自动把目标帧率维持在 60 FPS，避免原版 30 FPS 搭配 60Hz 固定步长造成 `0.5×` 慢放。 | **+415% ~ +2240%**（核心提速项） |
| `skip_audio_middleware` | `boolean` | 无头非诊断 **`true`**；有头或 `--enable-diagnostics` 强制 `false` | **不影响原游戏逻辑（L0，8/8 全等）**。仅在无头静音运行且未开启诊断时跳过 `TorappuAudioMiddleware.Update`。 | **+9% ~ +23%** |
| `spine_skip` | `"none"` \| `"mesh"` \| `"visual"` | 无头 **`"visual"`**；有头强制 `"none"` | **全部可选档位均不影响原游戏逻辑（L0，8/8 全等）**：<br/>• `"none"`：零跳过；<br/>• `"mesh"`：仅跳过 Spine 网格重建与上传；<br/>• `"visual"`：在 `"mesh"` 基础上额外跳过纯外观时间轴（`Color`、`TwoColor`、`Deform`、`DrawOrder`、`Attachment`），永久保留全部骨骼几何变换与事件触发。 | `"mesh"` **+21% ~ +53%**；<br/>`"visual"` 累计 **+42% ~ +63%** |
| `fast_gc` | `boolean` | `client` **`false`**；`deterministic` 无头倍速 `>1` 为 `true` | **不影响原游戏逻辑（L0，8/8 全等）**。战斗期间抑制托管堆自动 GC（增量超 512 MiB 水位线或战后立即回收）。 | `deterministic` 下有益；**`client` 模式下实测为 -3% ~ -15% 负优化**，故默认关闭 |
| `manual_tick` | `boolean` | `client` 强制 **`false`**；`deterministic` 无头倍速 `>1` 为 `true` | **仅限 `deterministic`**：在单次 Unity `Update` 内分片连续推进多帧 `BattleController.ManualFrameTick`（相对确定性 `1×` 保持 L0；不可与 `client` 模式联用）。 | `deterministic` 模式极限提速核心 |
| `manual_tick_budget` | 整数（`1..256`） | `64` | **不影响确定性结果（L0）**。单次分片最多推进的逻辑帧数上限，仅影响单帧控制响应粒度。 | 仅影响单帧延迟 |

> 说明：曾引发召唤物技能帧偏移（L2 分叉）的 Spine 骨骼几何跳过（`Rotate`/`Scale`/`Translate`/`Shear`/`UpdateWorldTransform`/`BoneFollower`）已从原生 Player 中彻底移除，不再提供对应选项。

## 与 `--speed-scale` 的配合规则

- **`clock_mode: "client"`（默认）**：
  - 省略 `--speed-scale` 时自动解析为 `1.0`（无头模式依靠 `unlock_fps: true` 自动全速推进，无需也不支持 `--speed-scale > 1`）；
  - 若显式传入 `--speed-scale > 1` 会立即报错提示改用 `--deterministic`。
- **`clock_mode: "deterministic"`（显式启用）**：
  - `run` / `serve` 省略 `--speed-scale` 时默认 `1.0`；
  - `scout` / `lua run` / `lua sweep` / `lua verify` / `arkr` 任务命令省略 `--speed-scale` 时默认 `16.0`。

## 常用配置模板

### 1. 默认高保真高速模式（推荐，无需额外配置文件）

无头运行下默认即生效，单实例 `4×–17×`（多实例并发可达 `30×–140×`），同时保持与正式客户端循环的 L0 严格一致：

```json
{
  "schema": "arkrogue-runtime-config-v1",
  "clock_mode": "client",
  "unlock_fps": true,
  "skip_audio_middleware": true,
  "spine_skip": "visual",
  "fast_gc": false,
  "manual_tick": false,
  "manual_tick_budget": 64
}
```

### 2. 零跳过黄金对照配置（用于极限排查呈现裁剪差异）

关闭所有音频与 Spine 跳过，仅保留 `unlock_fps: true` 加速完整 Unity 循环（若需完全还原实时时钟还可将 `unlock_fps` 设为 `false`）：

```json
{
  "schema": "arkrogue-runtime-config-v1",
  "clock_mode": "client",
  "unlock_fps": true,
  "skip_audio_middleware": false,
  "spine_skip": "none",
  "fast_gc": false
}
```

使用方式：

```powershell
arkrogue lua run strategy.lua --spec battle.json --headless --runtime-config golden-client.json
```

### 3. 确定性高速粗筛配置（大网格扫参，须另用默认 `client` 复验）

```json
{
  "schema": "arkrogue-runtime-config-v1",
  "clock_mode": "deterministic",
  "skip_audio_middleware": true,
  "spine_skip": "visual",
  "fast_gc": true,
  "manual_tick": true,
  "manual_tick_budget": 64
}
```

也可直接通过命令行切换而无需配置文件：

```powershell
arkrogue lua sweep strategy.lua --spec battle.json --grid grid.json --deterministic --speed-scale 16 --workers 4
```
