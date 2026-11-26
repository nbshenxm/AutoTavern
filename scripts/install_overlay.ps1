# The Battlegrounds advice overlay as its own program (plugin\TavernAdvisor.Overlay; HDT ends plugins on Nov 30, 2026;
# the constructed advisor's scripts\install_overlay.ps1, adapted):
#   powershell -ExecutionPolicy Bypass -File scripts\install_overlay.ps1 [-NoStart]
# Builds it into %LOCALAPPDATA%\TavernAdvisor\Overlay (the running one is asked to close first), writes its settings
# (%APPDATA%\TavernAdvisor\overlay.json, from the HDT plugin's taverngym.plugin.json on the first install), moves the
# HDT plugin's DLL out of HDT's Plugins folder (it would draw too and start a second advisor; kept in
# %APPDATA%\TavernAdvisor\hdt_plugin_backup), registers the logon task "TavernAdvisor Overlay" (a window program: no
# console) and starts it. It idles until Hearthstone runs, then starts advisor.live and draws the advice.
# Only while HDT is closed (it holds the plugin's DLL).
param([switch]$NoStart)
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$Dest = Join-Path $env:LOCALAPPDATA "TavernAdvisor\Overlay"
$Exe = Join-Path $Dest "TavernAdvisor.Overlay.exe"
$Dotnet = "C:\Program Files\dotnet\dotnet.exe"
$TaskName = "TavernAdvisor Overlay"
$PluginDir = Join-Path $env:APPDATA "HearthstoneDeckTracker\Plugins\TavernAdvisor"

if (Get-Process -Name "HearthstoneDeckTracker" -ErrorAction SilentlyContinue) {
    Write-Output "install_overlay: HDT is running; skipped (close it: its plugin would draw too)"
    exit 2
}

# The running overlay closes (it holds its files)
if (Test-Path $Exe) {
    & $Exe --exit
    for ($i = 0; $i -lt 40 -and (Get-Process -Name "TavernAdvisor.Overlay" -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 250 }
    if (Get-Process -Name "TavernAdvisor.Overlay" -ErrorAction SilentlyContinue) {
        Write-Output "install_overlay: the running overlay didn't close; skipped"
        exit 3
    }
}

& $Dotnet build (Join-Path $Repo "plugin\TavernAdvisor.Overlay") -c Release -o $Dest -nologo -v q
if ($LASTEXITCODE -ne 0) { throw "install_overlay: build failed" }

# Settings: the plugin's carried over the first time, its repo the checkout this runs from
$own = Join-Path $env:APPDATA "TavernAdvisor\overlay.json"
if (-not (Test-Path $own)) {
    New-Item -ItemType Directory -Force (Split-Path $own) | Out-Null
    $plugin = Join-Path $PluginDir "taverngym.plugin.json"
    $s = if (Test-Path $plugin) { Get-Content $plugin -Raw | ConvertFrom-Json } else { [pscustomobject]@{ locale = "enUS" } }
    $s | Add-Member -Force -NotePropertyName repo -NotePropertyValue $Repo
    $s | ConvertTo-Json | Set-Content -Path $own -Encoding UTF8
    Write-Output "install_overlay: settings -> $own"
}

# The HDT plugin steps out (its settings file stays, for a way back: move the DLL back)
$dll = Join-Path $PluginDir "TavernAdvisor.HdtPlugin.dll"
if (Test-Path $dll) {
    $backup = Join-Path $env:APPDATA "TavernAdvisor\hdt_plugin_backup"
    New-Item -ItemType Directory -Force $backup | Out-Null
    Move-Item $dll (Join-Path $backup "TavernAdvisor.HdtPlugin.dll") -Force
    Write-Output "install_overlay: the HDT plugin's DLL moved to $backup"
}

# At logon, for this user, no time limit, restarted if it fails
$action = New-ScheduledTaskAction -Execute $Exe -WorkingDirectory $Dest
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null

if (-not $NoStart) {
    Start-ScheduledTask -TaskName $TaskName
    Start-Sleep -Seconds 2
    if (Get-Process -Name "TavernAdvisor.Overlay" -ErrorAction SilentlyContinue) { Write-Output "install_overlay: running ($Exe)" }
    else { Write-Output "install_overlay: ALERT the overlay didn't start (%LOCALAPPDATA%\TavernAdvisor\overlay.log)" }
}
