# ArkRogue 开发与协作规范

本文件定义仓库级开发规范、硬性红线与验证要求。项目介绍与模块设计不在此重复，修改前先按路由核对对应文档。

## 任务路由

| 改动或任务范围 | 先核对文档 / 定义 |
| --- | --- |
| 产品范围与对外入口 | [README](README.md) · [路线](ROADMAP.md) |
| 模块边界、数据流与目录布局 | [架构](ARCHITECTURE.md) |
| CLI 与单场规格配置 | [配置格式](docs/guide/battle-spec.md) · [命令行参考](docs/guide/cli.md) · [规格 Schema](schemas/cli/battle-spec.schema.json) |
| Player 协议、状态机与命名管道 | [Player v1 契约](docs/integration/protocol-v1.md) · [协议定义](schemas/player/protocol.json) |
| 集成战略主题规则（首版主题 6） | [黑流树海规则](docs/development/topics/rogue-6.md) |
| 本地构建、依赖锁定与便携包发布 | [构建与发布](docs/development/build-and-release.md) · [第三方组件声明](THIRD_PARTY.md) |

## 架构与原版行为红线

- **保持模块边界**：维持跨模块单向依赖，不绕过主题注册表与 `ResourceBridge` 跨层耦合。
- **禁止臆测协议与原版行为**：修改字段、枚举、状态机或原版适配逻辑前，必须先核对 `schemas/`、`schemas/player/protocol.json`、生成绑定或原版入口证据（输入、资源、初始化状态与匹配的热更新身份）。
- **状态与重建显式表达**：输入未知、资源缺失、接入未完成与原版行为分别表达；独立重建必须记录来源与假设。
- **官方客户端隔离**：官方客户端安装目录严格只读，不触碰运行中的官方客户端进程与内存；固定材料、缓存、实验产物和逆向资料一律放在 `.local/` 或显式 `--state` 目录。
- **窗口验证边界**：执行真实界面验证时，只操作本项目独立启动的窗口，不干扰其他无关窗口。

## 文件格式、行尾与编码

- **统一编码**：所有源码、配置、脚本和文档保存为 **UTF-8（无 BOM）**（仅上游原文 [minhook.txt](src/arkrogue/player/native/licenses/minhook.txt) 因 SHA-256 校验保留原样）；执行 Python 命令和脚本时保持 `PYTHONUTF8=1`。
- **行尾约定**：遵循 [.gitattributes](.gitattributes) 与 [.editorconfig](.editorconfig)——文本、源码、Markdown、JSON、`.ps1`/`.sh` 统一 **LF**；仅 `*.cmd`、`*.bat` 使用 **CRLF**。
- **Windows 写入防坑**：禁止使用会默认写入 UTF-8 BOM、UTF-16 或混杂行尾的 PowerShell 重定向/写入方式；编辑已有文件时保持行尾一致，不因整文件行尾改写制造无关 diff。

## 多语言工具链与工程约定

- **Python（3.12）**：代码检查与格式化固定使用 `ruff==0.15.7`，测试使用标准库 `unittest`；运行依赖严格锁定在 [requirements.lock](src/arkrogue/release/requirements.lock)，未经讨论不新增第三方依赖。
- **契约与生成绑定**：JSON Schema 遵循 Draft 2020-12。修改 `schemas/player/protocol.json` 或 Player Schema 后，**禁止手改生成文件**，必须运行 `python tools/check_player_contract.py --write` 刷新 Python / C++ 绑定，并同步生产方、调用方、示例与检查；不兼容变化必须升级协议版本。
- **原生 C++（ArkRoguePlayer）**：通过 `build.ps1` 构建并执行 C++ 契约检查，不依赖外部 shell 中的 `CL` / `LINK` 环境变量。
- **原生 Rust（LZ4AK）**：通过 `build_lz4ak.ps1` 构建，保持可复现构建与路径重映射选项。
- **PowerShell 脚本**：统一以 `powershell.exe -NoProfile -File <脚本>` 运行，保持严格错误处理（`$ErrorActionPreference = 'Stop'`）；脚本源码保持纯 ASCII，以兼容 Windows PowerShell 5.1 无 BOM 解析。

## 开源卫生与文档纪律

- **源码树禁入项**：跟踪目录内禁止出现本机绝对路径、凭据/私钥、进程内存读取 API 字样；禁止提交二进制/构建/游戏资源后缀、符号链接/目录联接或超限文件（JSON > 256 KiB，其他 > 512 KiB）。
- **合规声明完整**：不得破坏 `LICENSE`、`NOTICE`、`THIRD_PARTY.md`、各组件 `licenses/*.txt` 及 `src/arkrogue/materials/compatibility.json` 的 `lua_variants` 结构；第三方组件按来源与许可交付。
- **发布树边界**：便携包排除私有规则、凭据与官方材料；若新增根目录辅助文件，需核对 [build_opensource_release.py](tools/build_opensource_release.py) 的打包白名单与目录规则。
- **Markdown 链接校验**：相对路径与标题锚点须符合大小写敏感规则（GitHub 环境校验）。
- **README 克制原则**：**禁止在开发或排障过程中将临时问题、过渡方案或排查细节写入 `README.md` / `README.en.md`**。`README` 只维护稳定的对外入口；专题实现与操作说明归入 `docs/`，开发期排查笔记留在 `.local/`。

## 常用命令与验证矩阵

```powershell
# 常规无客户端全量门禁（源码卫生 + 契约 + Ruff 检查/格式 + unittest）
python tools/check_opensource_hygiene.py

# 刷新 Player 协议生成的 Python / C++ 绑定
python tools/check_player_contract.py --write

# 构建原生 Player（内置 C++ 契约检查）与 LZ4AK
powershell.exe -NoProfile -File ./src/arkrogue/player/native/build.ps1
powershell.exe -NoProfile -File ./src/arkrogue/materials/formats/build_lz4ak.ps1
```

| 改动类型 | 必跑验证 |
| --- | --- |
| 纯文档 | `python tools/check_opensource_hygiene.py --tree-only`（链接、锚点与卫生）及人工核对内容一致性 |
| Python 代码 / 规格 / 配置 | `python tools/check_opensource_hygiene.py` |
| Player 契约 / Schema | `python tools/check_player_contract.py --write`、`python tools/check_opensource_hygiene.py` 及原生 Player 构建 |
| 原生 C++ / Rust | 对应原生构建脚本 + `python tools/check_opensource_hygiene.py` |
| 资源接入 / 进程 / 战斗链路 | 常规门禁 + 按影响范围做独立启动、离线加载、原版显示与同进程切关实机验收 |

- **禁止假修与绕过验证**：禁止擅自跳过测试、删弱断言、用 mock 或硬编码掩盖原版行为差异。
- **变更与汇报纪律**：修改聚焦任务范围；报错须说明所处阶段与原因；验证报告必须明确区分 **已通过**、**已跳过（附原因）** 与 **待实机/人工验收**，禁止将未执行项汇报为通过。

## Git 与交付

- 保留用户未提交改动；变更结果未知时先检查工作区与 Git 状态再操作。
- 提交、推送、创建 PR 与发布均须在维护者明确授权后执行。
- 保留支撑结论的必要证据；收尾仅清理本次创建且已无用途的临时文件。
