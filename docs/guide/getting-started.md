# 快速上手

ArkRogue 在 Windows x64 上运行《明日方舟》集成战略单场战斗。准备完成热更新的官方 PC 客户端和 Microsoft Visual C++ x64 运行组件。首次 `setup` 会自动下载并校验托管的 Unity `2021.3.39f1` 运行包；如需离线导入，可附加 `--unity-runtime "<Unity 目录或 ZIP>"`，或使用空白工程模板自行构建。[Unity 构建模板](../../unity_player_template/README.md)

在解压后的便携包目录打开 PowerShell。源码开发者先准备 Python 和原生组件。[源码构建说明](../development/build-and-release.md)

```powershell
./arkrogue.cmd --state .local/first-run setup --client "<客户端目录>"
./arkrogue.cmd --state .local/first-run catalog stages
./arkrogue.cmd --state .local/first-run validate examples/rogue6-normal.json
./arkrogue.cmd --state .local/first-run run examples/rogue6-normal.json
```

将尖括号和其中内容替换为实际路径。后续命令继续使用同一个状态目录。单场战斗窗口支持手动操作，归档后进程退出。

## 数据目录

所有子命令前后均可携带 `--state <目录>`，用于存放固定材料、目录缓存、Unity 组件缓存、运行目录和单场归档。

- **优先级（从高到低）**：命令行 `--state <目录>` → 环境变量 `ARKROGUE_STATE_ROOT` → `settings.json` 中的 `state_root` → 默认位置。
- **默认位置**：便携包为 `%LOCALAPPDATA%/ArkRogue`；源码开发为仓库内的 `.local/`。
- **其他环境变量**：
  - `ARKROGUE_PC_CLIENT`：未传 `--client` 时的首选客户端目录。
  - `ARKROGUE_DEPENDENCIES`：源码模式下指定预编译依赖目录（如便携包的 `dependencies/`）。
  - `ARKROGUE_SETTINGS_PATH`：覆盖 `settings.json` 的读写位置。

> 同一数据目录同时只允许一个持有写入租约的 `setup`、`run` 或 `serve` 进程运行。若需隔离环境，用不同的 `--state` 目录即可。

---


编配其他关卡时，先查询当前材料目录中的关卡编号和可选项。[命令手册](cli.md) · [战斗规格](battle-spec.md)
