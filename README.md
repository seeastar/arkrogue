# ArkRogue

ArkRogue 在 Windows x64 上用独立 Player 运行《明日方舟》集成战略战斗，当前支持主题 6「沉沦者的黑流树海」。用 `serve` 打开一次战斗窗口，再用 `start` 逐场提交同一主题的关卡。每场可以指定编队、练度、藏品和入场状态，手动操作或只读观察。

[English](README.en.md) · [两场快速上手](docs/guide/getting-started.md) · [客户端兼容性](docs/guide/client-compatibility.md) · [战斗配置](docs/guide/battle-spec.md) · [文档导航](docs/README.md)

## 开始一场常驻会话

准备已完成热更新的本机 PC 客户端和 Microsoft Visual C++ x64 运行组件。解压 [Windows x64 便携包](https://github.com/seeastar/arkrogue/releases/tag/v0.1.0-alpha.1)，在包目录打开 PowerShell，逐步执行：

~~~powershell
./arkrogue.cmd setup
./arkrogue.cmd serve --detach
./arkrogue.cmd session status --json
~~~

`setup` 默认探测官服和 B 服的常见安装目录。有自定义数据目录的用户应始终沿用原来的 `--state`。记下 `listening` 输出的 Player PID，等状态名 `state_name` 为 `EnvironmentReady` 再提交第一场：

~~~powershell
./arkrogue.cmd start examples/rogue6-normal.json
./arkrogue.cmd session status --json
~~~

`Running` 表示已开战。在独立窗口操作；本场结束并回到 `EnvironmentReady` 后，用同一个 `start` 命令换一份配置即可切关。全部打完用 `./arkrogue.cmd session quit` 退出。只打一场、不保留会话，可在没有常驻会话时改用 `./arkrogue.cmd run examples/rogue6-normal.json`。

## 接入自己的工具

- [接入本地 UI](docs/integration/automation.md#自己做上层-ui)：桌面程序或网页的同机后端可以用 CLI 查目录、校验配置、启动战斗和显示状态。
- [安装 AI Skill](docs/integration/automation.md#安装-ai-skill)：让 AI 按实际目录填配置。例如：「用维什戴尔三技能打 `ro6_n_1_2`。只生成并校验配置，关键缺项先问我，不要开战。」
- [实验性作战轴](docs/development/battle-axis.md)用于独立验证预编的部署序列。需要含此功能的源码构建；上面链接的 `v0.1.0-alpha.1` 早于该功能。

命令名为 `arkrogue`，简写为 `arkr`。CLI 也接受冻结的单场输入 `arkrogue-battle-input-v1`。它只读本机安装文件以及注册表中的键位偏好，不连接运行中的官方游戏进程。不包含完整肉鸽探索、主线或其他玩法，也不附带桌面管理界面。[Player 接口](docs/integration/protocol-v1.md) · [规格定义](schemas/cli/battle-spec.schema.json) · [架构](ARCHITECTURE.md)

## 从源码构建

需要 Python 3.12、Windows x64 MSVC、Windows SDK 和 MinHook 1.3.4。LZ4AK 解码器另需 Rust 的 Windows MSVC 工具链。

~~~powershell
python -m pip install --no-deps -r src/arkrogue/release/requirements.lock
python -m pip install --no-deps -e .
powershell.exe -NoProfile -File ./src/arkrogue/player/native/build.ps1 -MinHookDir "<minhook-1.3.4 目录>"
powershell.exe -NoProfile -File ./src/arkrogue/materials/formats/build_lz4ak.ps1
python -m arkrogue catalog topics
~~~

默认从 `.local/installation/minhook/minhook-1.3.4` 读取 MinHook 源码，使用默认路径时可省略 `-MinHookDir`。便携包中可使用 `dependencies/sources/minhook-1.3.4`。默认输出为 `.local/installation/player/ArkRoguePlayer.exe`，可用 `-Python` 与 `-OutputDir` 分别指定 Python 解释器和输出目录。完整便携包和材料读取依赖准备方式见[构建说明](docs/development/build-and-release.md)。

项目代码使用 AGPL-3.0-or-later，附加许可和依赖来源见 [LICENSE](LICENSE)、[NOTICE](NOTICE) 与 [THIRD_PARTY.md](THIRD_PARTY.md)。
