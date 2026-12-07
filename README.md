# ArkRogue

ArkRogue 是面向《明日方舟》集成战略的 Windows x64 命令行工具。首版支持主题 6「沉沦者的黑流树海」。使用者提供本机客户端目录和单场配置，独立的 ArkRoguePlayer 运行战斗。命令为 `arkrogue`，短命令为 `arkr`。

[English](README.en.md) · [使用指南](docs/guide/getting-started.md) · [配置格式](docs/guide/battle-spec.md) · [Player 接口](docs/integration/protocol-v1.md) · [规格定义](schemas/cli/battle-spec.schema.json)

命令行协调材料、规格、资源和 Player 四个引擎。[文档导航](docs/README.md) · [架构](ARCHITECTURE.md)

## 范围

- 支持单场编队、练度、关卡、藏品和入场状态，并可直接提交 `arkrogue-battle-input-v1`。
- 支持在独立战斗窗口手动操作、以命令读取观察数据，并在同一个 Player 中承载多场战斗。
- 产品范围仅限集成战略。主线、常规活动、危机合约、生息演算、整局探索和桌面管理界面均在范围之外。
- 初始化按文件探测本机客户端。运行中的官方客户端内存和操作接口均不参与。独立 Player 从本机注册表只读获取《明日方舟》键位偏好。

## 快速上手

解压 Windows x64 便携包，在 PowerShell 进入包目录。准备完成热更新的本机官方客户端和 Microsoft Visual C++ x64 运行组件。首次 `setup` 会按 [profile.json](src/arkrogue/release/profile.json) 自动下载并校验托管的 Unity `2021.3.39f1` 运行包，也可用 `--unity-runtime` 指定本地目录或 ZIP，或使用[空白工程模板](unity_player_template/README.md)自行构建。

~~~powershell
./arkrogue.cmd setup --client "E:/Arknights Game"
./arkrogue.cmd catalog stages
./arkrogue.cmd validate examples/rogue6-normal.json
./arkrogue.cmd run examples/rogue6-normal.json
~~~

离线导入时用 `--unity-runtime <目录或 ZIP>` 指定本地 Unity 运行包，用 `--state <目录>` 指定本地材料、缓存和运行记录的位置。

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
