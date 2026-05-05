param(
  [switch]$Launch,
  [switch]$KeepRunningApps,
  [string]$RuntimeRoot = "D:\Softwares\ctrl+you"
)

$ErrorActionPreference = "Stop"

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptRoot
$desktop = [Environment]::GetFolderPath("Desktop")
$buildRoot = if ($RuntimeRoot -and (Test-Path -LiteralPath (Split-Path -Parent $RuntimeRoot))) { $RuntimeRoot } else { $repoRoot }
$releaseExe = Join-Path $buildRoot "src-tauri\target\release\CTRL+YOU.exe"
$devCmdCandidates = @(
  "D:\BuildTools\VS2022\Common7\Tools\VsDevCmd.bat",
  "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2022\BuildTools\Common7\Tools\VsDevCmd.bat",
  "${env:ProgramFiles}\Microsoft Visual Studio\2022\BuildTools\Common7\Tools\VsDevCmd.bat"
)
$devCmd = $devCmdCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

function Write-Step($message) {
  Write-Host ""
  Write-Host "==> $message" -ForegroundColor Cyan
}

function Stop-CtrlYouProcesses {
  Write-Step "Stopping running CTRL+YOU windows and dev servers"
  $processNames = @("CTRL+YOU", "ctrl-you-backend", "tauri", "vite")
  foreach ($name in $processNames) {
    Get-Process -Name $name -ErrorAction SilentlyContinue |
      Where-Object { $_.Id -ne $PID } |
      Stop-Process -Force -ErrorAction SilentlyContinue
  }

  foreach ($port in @(8000, 1420)) {
    $connections = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
    foreach ($connection in $connections) {
      if ($connection.OwningProcess -and $connection.OwningProcess -ne $PID) {
        Stop-Process -Id $connection.OwningProcess -Force -ErrorAction SilentlyContinue
      }
    }
  }
}

function Sync-ProjectToRuntime {
  param(
    [string]$SourceRoot,
    [string]$DestinationRoot
  )

  if ($SourceRoot -eq $DestinationRoot) {
    return
  }

  Write-Step "Syncing approved source into runtime build copy"
  New-Item -ItemType Directory -Force -Path $DestinationRoot | Out-Null

  foreach ($path in @("backend", "frontend", "scripts", "src-tauri")) {
    $sourcePath = Join-Path $SourceRoot $path
    $destinationPath = Join-Path $DestinationRoot $path
    if (-not (Test-Path -LiteralPath $sourcePath)) {
      continue
    }

    & robocopy $sourcePath $destinationPath /E /XO /NFL /NDL /NJH /NJS /NP /XD node_modules dist build target backend-dist __pycache__ .venv .git .next .turbo /XF *.pyc config.local.json | Out-Null
    if ($LASTEXITCODE -ge 8) {
      throw "Sync failed for $path with robocopy exit code $LASTEXITCODE."
    }
  }

  foreach ($fileName in @("package.json", "package-lock.json", ".gitignore")) {
    $sourceFile = Join-Path $SourceRoot $fileName
    if (Test-Path -LiteralPath $sourceFile) {
      Copy-Item -LiteralPath $sourceFile -Destination (Join-Path $DestinationRoot $fileName) -Force
    }
  }
}

if (-not (Test-Path -LiteralPath (Join-Path $repoRoot "package.json"))) {
  throw "Could not find package.json at repo root: $repoRoot"
}

if (-not $devCmd) {
  throw "Visual Studio Build Tools were not found. Install Build Tools or set up D:\BuildTools\VS2022 first."
}

if (-not $KeepRunningApps) {
  Stop-CtrlYouProcesses
}

Sync-ProjectToRuntime -SourceRoot $repoRoot -DestinationRoot $buildRoot

Write-Step "Building approved packaged release"
$env:TEMP = "D:\temp\vs-install"
$env:TMP = "D:\temp\vs-install"
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null

$buildCommand = "`"$devCmd`" -arch=x64 -host_arch=x64 && cd /d `"$buildRoot`" && npm run build"
cmd.exe /d /c $buildCommand

if (-not (Test-Path -LiteralPath $releaseExe)) {
  throw "Build finished but release EXE was not found: $releaseExe"
}

Write-Step "Refreshing normal CTRL+YOU desktop shortcut"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File (Join-Path $scriptRoot "create-desktop-shortcuts.ps1") -ReleaseExe $releaseExe

$setupExe = Get-ChildItem -LiteralPath (Join-Path $buildRoot "src-tauri\target\release\bundle\nsis") -Filter "CTRL+YOU_*setup.exe" -ErrorAction SilentlyContinue |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1

Write-Host ""
Write-Host "Approved release is ready." -ForegroundColor Green
Write-Host "App shortcut: $(Join-Path $desktop 'CTRL+YOU.lnk')"
Write-Host "Source root: $repoRoot"
Write-Host "Runtime/build root: $buildRoot"
Write-Host "Release EXE: $releaseExe"
if ($setupExe) {
  Write-Host "Installer: $($setupExe.FullName)"
}

if ($Launch) {
  Write-Step "Launching approved packaged app"
  Start-Process -FilePath $releaseExe -WorkingDirectory (Split-Path $releaseExe -Parent)
}
