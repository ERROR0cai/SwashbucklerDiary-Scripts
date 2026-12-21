# 侠客日记个性化修改脚本

这是我为个人使用整理的 [侠客日记](https://github.com/Yu-Core/SwashbucklerDiary) 源码修改脚本，包含写作图表、成就校准与个性化、日期和时间选择器调整、目标框架调整、截图流上限调整、长按成就重算、媒体库按添加时间或日记时间排序、日记分享扩展与 Windows 本地图片截图修复。

**仅在 1.31.5 版本测试通过。** 其他版本或其他人的环境可能需要修改配置或脚本。使用前请备份日记和源码，建议先预览修改。

## 准备环境

以下步骤以 Windows 为例。

- 安装 [Git](https://git-scm.com/download/win) 和 [Python 3](https://www.python.org/downloads/windows/)，确保命令行可以运行它们。
- 如需编译或发布，安装 [.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0) 和 [.NET MAUI 工作负载](https://learn.microsoft.com/dotnet/maui/get-started/installation)。也可以通过 Visual Studio Installer 安装 MAUI 开发工作负载。
- 如需发布 Android，准备 Android SDK 和 JDK，并在配置中填写实际目录。

检查环境

```bat
git --version
py -3 --version
dotnet --version
dotnet workload list
```

如使用 .NET 命令行安装 MAUI 工作负载，可在 Windows 上运行

```bat
dotnet workload install maui
```

## 克隆原项目

在 CMD 中进入希望存放项目的目录。以下以 `D:\Git` 为例。

```bat
cd /d D:\Git
git clone https://github.com/Yu-Core/SwashbucklerDiary.git
cd SwashbucklerDiary
git switch -c personal-v1.31.5 v1.31.5
```

版本说明见 [1.31.5 发布页](https://github.com/Yu-Core/SwashbucklerDiary/releases/tag/v1.31.5)。若目录已存在，请换一个目录或使用干净的工作分支。

## 使用脚本

1. 下载本仓库，保持脚本及其目录结构完整。将脚本目录与原项目仓库分开放置。
2. 打开 `config.json`，修改 `installer.default_project` 为刚才克隆的仓库路径，例如 `"D:\\Git\\SwashbucklerDiary"`。需要发布 Android 时，修改 `publish.android` 中的 `sdk_directory` 和 `jdk_directory`。Windows 路径在 JSON 中使用双反斜杠。
3. 根据需要修改 `charts.default_blacklist`。如无需预设黑名单，将其设为 `[]`。
4. 双击 `OneClick.cmd`，输入原项目根目录，选择要安装的功能。
5. 建议先选择预览，再执行普通更新。遇到冲突时可以查看差异、覆盖或跳过。完成后可按提示检查差异并发布 Windows 或 Android。

更多配置和操作说明见 [使用说明](使用说明.md)。

## 注意

- 不保证下载即用，如有问题请询问 AI。
- 脚本会修改克隆仓库的源码，并将被覆盖的已有文件备份到仓库内的备份目录。请检查差异并编译验证。
- 上游源码结构变化时，脚本可能无法匹配。请检查报错位置后再适配。
- 配置可能包含个人日记 ID 和本机路径，公开分享前请检查并清理。
- 本项目为个人维护的修改脚本，原应用由 [Yu-Core](https://github.com/Yu-Core) 维护。
