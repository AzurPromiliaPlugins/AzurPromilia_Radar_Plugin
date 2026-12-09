# 《蓝色星原：旅谣》雷达插件

**简体中文** · [English (US)](README.en-US.md)

[![总下载量](https://img.shields.io/github/downloads/AzurPromiliaPlugins/AzurPromilia_Radar_Plugin/total.svg)](https://github.com/AzurPromiliaPlugins/AzurPromilia_Radar_Plugin/releases)

## 简介

雷达是[《蓝色星原：旅谣》插件平台](https://github.com/AzurPromiliaPlugins/AzurPromilia_PacketParser)的插件。它在以角色为中心的小地图上标出已知的近处和远处目标，并按距离排列目标列表。

![雷达小地图显示追踪的野生奇波，下方列表显示坐标和距离](docs/images/radar-minimap.png)

| 追踪目标 | 探测范围 | 覆盖说明 |
| --- | --- | --- |
| 特殊奇波 | **全图**（刷新后首次进入每张地图），之后新发现的目标约在 **300 米**内。 | 据国服玩家观察，每日**北京时间 04:00（UTC+8）**刷新。两种探测范围均尚未验证。 |
| 追踪的野生奇波 | **300 米** | 显示追踪列表中的野生奇波。 |
| 奇波蛋 | **全图（已知位置）** | 显示处于可拾取状态的野外奇波蛋。 |
| 探索目标 | **全图（已知位置）** | 覆盖支持地图上的星律、宝箱、奇波解谜、乌咪、修复点和探索挑战。部分目标需要先发现或等待进度更新。 |
| 每日宝箱 | **全图（已知位置）** | 显示尚未开启的每日宝箱。 |
| 书籍 | **全图（已知位置）** | 获取已读状态后，在支持的地图上显示未读书籍。 |

全图覆盖适用于当前地图上通过游戏数据或随附点位图录获知的目标。界面上的**显示范围**滑块用于调整小地图的缩放范围，范围为 **150 至 500 米**。已知目标超出显示范围时，以边缘箭头表示，并保留在目标列表中。

## 安装

1. 安装[《蓝色星原：旅谣》插件平台](https://github.com/AzurPromiliaPlugins/AzurPromilia_PacketParser)。雷达需要第 1 版托管插件清单 ABI。
2. 下载雷达的 Windows ZIP，并用同一版本的 `SHA256SUMS` 校验。确认来源可信后，在解压前运行 `Unblock-File -LiteralPath .\AzurPromilia_Radar_Plugin-<version>-win-x64.zip`，将 `<version>` 替换为实际下载的版本号。
3. 将 `AzurPromilia_Radar_Plugin.dll` 复制到插件平台的 `plugins` 目录，或使用 **添加 DLL…** 选择它。替换已安装的 DLL 前，请先停止本次采集或回放，并关闭雷达窗口。

## 使用

- 在进入地图前勾选 **雷达**。实时采集时点击 **开始**，回放时点击 **打开回放…**。进入地图前开始采集，可获取初始地图信息和进度。
- 点击 **添加** 选择要追踪的野生奇波。可按中文或日文名称搜索，也可按属性筛选。选好种类后点击 **应用**。追踪清单会显示已探测到的个体数量。特殊奇波会自动显示，并标注游戏上报的特性。
- 点击图例可切换对应的标记和列表项。顶部统计包含已知目标，包括超出显示范围和暂缺坐标的目标。空心标记可能代表群落的大致位置或尚未确认的目标。
- 游戏更新进度后，已完成目标会消失。同一次采集中返回地图时，雷达可保留特殊奇波上次出现的位置。更换世界所有者、线路或采集会话时会清除这些位置。

使用命令行回放时，请在插件平台的安装目录运行以下命令。

```powershell
.\AzurPromilia_PacketParser.exe --plugin AzurPromilia_Radar_Plugin --replay .\session.capture
```

## 构建

需要 Windows x64、PowerShell 和 .NET Framework 4.x 的 x64 编译器。在雷达仓库根目录运行以下命令。

```powershell
.\build_plugin.ps1
python -B .\release\package.py
```

第一条命令将 DLL 输出到 `dist/`。可用 `-DistributionDirectory` 指定其他输出目录。第二条命令将 Windows ZIP、对应的源码 ZIP 及校验文件输出到 `dist/releases/<version>/`。雷达使用仓库内的 SDK 和本地化源码，可独立构建。

### 测试

将插件平台仓库克隆到与雷达仓库并列的目录，或将 `AZUR_PARSER_SOURCE` 指向包含 `analyze_capture.py` 的目录。使用运行测试的 Python 解释器安装插件平台指定版本的 Protobuf 依赖。

```powershell
$env:AZUR_PARSER_SOURCE = (Resolve-Path ..\AzurPromilia_PacketParser).Path
python -m pip install -r (Join-Path $env:AZUR_PARSER_SOURCE 'requirements.txt')
python -B -m unittest discover -s .\tests
python -B -m unittest discover -s .\KiboTracker\tests
```

雷达模型和图录均内置于 DLL。可运行 `python -B build_catalog.py` 或 `python -B build_kibo_catalog.py`，用指定版本的国服客户端数据重新生成点位图录或奇波图录。[界面语言和游戏术语（英文）](Localization/README.md)
