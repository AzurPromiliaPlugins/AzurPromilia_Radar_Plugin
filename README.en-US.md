# Azur Promilia Radar Plugin

[简体中文](README.md) · **English (US)**

[![Total downloads](https://img.shields.io/github/downloads/AzurPromiliaPlugins/AzurPromilia_Radar_Plugin/total.svg)](https://github.com/AzurPromiliaPlugins/AzurPromilia_Radar_Plugin/releases)

## Description

Radar is a plugin for the [Azur Promilia Plugin Platform](https://github.com/AzurPromiliaPlugins/AzurPromilia_PacketParser). It shows nearby and distant targets on a minimap centered on your character and lists them by distance.

![Radar minimap with tracked wild Kibos and a list of their coordinates and distances](docs/images/radar-minimap.png)

| Target | Detection range | Coverage details |
| --- | --- | --- |
| Special Kibos | **Full map** on first entry to each map after reset. **About 300 m** for later detections. | Reported mainland client behavior after the **04:00 Beijing time (UTC+8)** daily reset. Both ranges are unverified. |
| Tracked wild Kibos | **300 m** | Shows wild Kibos on your watchlist. |
| Kibo eggs | **Full map for known locations** | Shows active wild eggs. |
| Exploration targets | **Full map for known locations** | Covers Astraxioms, treasure chests, Kibo and Wumi puzzles, repair points, and exploration challenges on supported maps. Some targets require discovery or progress updates. |
| Daily chests | **Full map for known locations** | Shows unopened daily chests. |
| Books | **Full map for known locations** | Shows unread books on supported maps once read status is available. |

Full-map coverage applies to targets known from the game data or the bundled location catalog on the current map. The separate **Display range** slider controls the minimap's **150–500 m** zoom. Known targets beyond it appear as edge arrows and remain in the list.

## Installation

1. Install the [Azur Promilia Plugin Platform](https://github.com/AzurPromiliaPlugins/AzurPromilia_PacketParser). Radar requires managed plugin manifest ABI version 1.
2. Download Radar’s Windows ZIP and verify it against the release’s `SHA256SUMS`. For a trusted ZIP, run `Unblock-File -LiteralPath .\AzurPromilia_Radar_Plugin-<version>-win-x64.zip` before extracting it. Substitute the downloaded version for `<version>`.
3. Copy `AzurPromilia_Radar_Plugin.dll` into the platform’s `plugins` directory or select it with **Add DLL…**. Stop the session and close the Radar window before replacing an installed DLL.

## Usage

- Enable **Radar** before entering the map, then select **Start** for live capture or **Open replay…** for a saved capture. Starting before map entry lets Radar receive the initial map and progress data.
- Click **Add** to choose wild Kibo species to track. Search by Chinese or Japanese name, filter by element, select species, and click **Apply**. The watchlist shows how many individuals Radar has detected. Special Kibos appear automatically with their reported traits.
- Click a legend label to show or hide its markers and rows. The header counts known targets, including targets outside the display range and targets awaiting coordinates. A hollow marker can indicate an approximate group location or an unverified target.
- Completed targets disappear as their progress updates. During the same session, Radar can retain last-seen Special Kibo locations when returning to a map. A new world owner, channel, or capture clears those locations.

For command-line replay, run this from the platform’s installation directory.

```powershell
.\AzurPromilia_PacketParser.exe --plugin AzurPromilia_Radar_Plugin --replay .\session.capture
```

## Build

Use Windows x64, PowerShell, and the .NET Framework 4.x x64 compiler. Run these commands from the Radar repository root.

```powershell
.\build_plugin.ps1
python -B .\release\package.py
```

The first command builds the DLL into `dist/`. Use `-DistributionDirectory` to specify a different destination. The second creates the Windows ZIP, matching source ZIP, and checksums in `dist/releases/<version>/`. Radar builds independently using its included SDK and localization source.

### Tests

Clone the platform repository beside Radar, or set `AZUR_PARSER_SOURCE` to the directory that contains `analyze_capture.py`. Install the platform’s pinned Protobuf dependency with the interpreter used for tests.

```powershell
$env:AZUR_PARSER_SOURCE = (Resolve-Path ..\AzurPromilia_PacketParser).Path
python -m pip install -r (Join-Path $env:AZUR_PARSER_SOURCE 'requirements.txt')
python -B -m unittest discover -s .\tests
python -B -m unittest discover -s .\KiboTracker\tests
```

The DLL includes the Radar model and catalogs. Run `python -B build_catalog.py` or `python -B build_kibo_catalog.py` to regenerate the location or Kibo catalog from the pinned mainland client data. [Interface languages and terminology](Localization/README.md)
