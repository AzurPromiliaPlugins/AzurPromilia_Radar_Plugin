[CmdletBinding()]
param([string]$DistributionDirectory = (Join-Path $PSScriptRoot 'dist'))

$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) {
    throw 'The Windows .NET Framework 4.x compiler is required for Radar.'
}
$dist = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($DistributionDirectory)
New-Item -ItemType Directory -Path $dist -Force | Out-Null
$workspace = $PSScriptRoot
$localization = Join-Path $workspace 'Localization'
$shared = Join-Path $workspace 'KiboTracker\desktop'
$sdk = Join-Path $workspace 'plugin_sdk\PluginManifest.cs'
$plugin = Join-Path $dist 'AzurPromilia_Radar_Plugin.dll'
$icon = Join-Path $PSScriptRoot 'assets\AzurPromilia_Radar_Plugin.ico'
$kibo = Join-Path $workspace 'KiboTracker\kibo_tracker.py'
$resources = @('puzzle_tracker.py', 'radar_plugin.py', 'playable_progress.py', 'capture_history.py', 'kibo_catalog.py',
    'puzzle-catalog.json', 'encounter-locations.json', 'kibo-catalog.json', 'interface.tsv') |
    ForEach-Object { "/resource:$(Join-Path $PSScriptRoot $_),$_" }
$versionSource = Join-Path $PSScriptRoot 'release\Version.cs'
& $compiler /nologo /target:library /platform:x64 /optimize+ /warnaserror+ /codepage:65001 "/out:$plugin" `
    "/win32icon:$icon" "/resource:$icon,plugin.ico" `
    @resources "/resource:$kibo,kibo_tracker.py" /reference:System.Drawing.dll /reference:System.Windows.Forms.dll `
    /reference:System.Web.Extensions.dll $versionSource $sdk `
    /reference:System.Runtime.Serialization.dll (Join-Path $shared 'MinimapWindow.cs') `
    (Join-Path $shared 'PuzzleMarkerIcons.cs') `
    (Join-Path $shared 'MinimapRangeSettings.cs') `
    (Join-Path $PSScriptRoot 'desktop\KiboPicker.cs') (Join-Path $PSScriptRoot 'desktop\KiboWatchlist.cs') `
    (Join-Path $PSScriptRoot 'desktop\Plugin.cs') (Join-Path $localization 'LocalText.cs') `
    "/resource:$(Join-Path $localization 'local_text.py'),local_text.py"
if ($LASTEXITCODE -ne 0) { throw 'Radar plugin compilation failed.' }
Write-Output $plugin
