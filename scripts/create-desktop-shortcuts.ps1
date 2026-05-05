param(
  [string]$ReleaseExe = "",
  [string]$RuntimeRoot = "D:\Softwares\ctrl+you"
)

$ErrorActionPreference = "Stop"

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptRoot
$desktop = [Environment]::GetFolderPath("Desktop")
$shell = New-Object -ComObject WScript.Shell
$appIcon = Join-Path $repoRoot "src-tauri\icons\ctrl-you-bolt.ico"
if (-not (Test-Path -LiteralPath $appIcon)) {
  $appIcon = Join-Path $repoRoot "src-tauri\icons\icon.ico"
}

if (-not $ReleaseExe) {
  $releaseCandidates = @(
    (Join-Path $RuntimeRoot "src-tauri\target\release\CTRL+YOU.exe"),
    (Join-Path $repoRoot "src-tauri\target\release\CTRL+YOU.exe")
  )
  $ReleaseExe = $releaseCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
  if (-not $ReleaseExe) {
    $ReleaseExe = $releaseCandidates[0]
  }
}

function Write-Batch {
  param(
    [string]$Path,
    [string]$Body
  )
  Set-Content -LiteralPath $Path -Value $Body -Encoding ASCII
}

function New-Shortcut {
  param(
    [string]$Path,
    [string]$Target,
    [string]$Arguments = "",
    [string]$WorkingDirectory = "",
    [string]$Description = "",
    [string]$IconLocation = ""
  )

  $shortcut = $shell.CreateShortcut($Path)
  $shortcut.TargetPath = $Target
  $shortcut.Arguments = $Arguments
  $shortcut.WorkingDirectory = $WorkingDirectory
  $shortcut.Description = $Description
  if ($IconLocation) {
    $shortcut.IconLocation = $IconLocation
  }
  $shortcut.Save()
}

$devBatch = Join-Path $desktop "CTRL+YOU Relaunch Stack.bat"
$approveBatch = Join-Path $repoRoot "scripts\CTRL+YOU Approve Release.bat"
$pushBatch = Join-Path $repoRoot "scripts\CTRL+YOU Push Approved.bat"
$relaunchScript = Join-Path $repoRoot "scripts\relaunch-stack.ps1"
$approveScript = Join-Path $repoRoot "scripts\approve-release.ps1"
$pushScript = Join-Path $repoRoot "scripts\push-approved.ps1"

Write-Batch -Path $devBatch -Body @"
@echo off
setlocal
cd /d "$repoRoot"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "$relaunchScript" -OpenLogOnFailure
if errorlevel 1 (
  echo.
  echo CTRL+YOU relaunch failed. Check D:\temp\ctrl-you-run\tauri-dev.log
  pause
)
"@

Write-Batch -Path $approveBatch -Body @"
@echo off
setlocal
cd /d "$repoRoot"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "$approveScript" -Launch
if errorlevel 1 (
  echo.
  echo CTRL+YOU approve release failed.
  pause
)
"@

Write-Batch -Path $pushBatch -Body @"
@echo off
setlocal
cd /d "$repoRoot"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "$pushScript"
if errorlevel 1 (
  echo.
  echo CTRL+YOU push approved failed.
  pause
)
"@

New-Shortcut `
  -Path (Join-Path $desktop "CTRL+YOU.lnk") `
  -Target $ReleaseExe `
  -WorkingDirectory (Split-Path $ReleaseExe -Parent) `
  -Description "Launch the approved packaged CTRL+YOU desktop app" `
  -IconLocation "$(if (Test-Path -LiteralPath $appIcon) { $appIcon } else { 'shell32.dll' }),0"

New-Shortcut `
  -Path (Join-Path $desktop "CTRL+YOU Relaunch Stack.lnk") `
  -Target $devBatch `
  -WorkingDirectory $desktop `
  -Description "Run latest CTRL+YOU source in dev mode" `
  -IconLocation "shell32.dll,238"

New-Shortcut `
  -Path (Join-Path $desktop "CTRL+YOU Approve Release.lnk") `
  -Target $approveBatch `
  -WorkingDirectory $repoRoot `
  -Description "Build latest approved CTRL+YOU source into the packaged EXE" `
  -IconLocation "imageres.dll,102"

New-Shortcut `
  -Path (Join-Path $desktop "CTRL+YOU Push Approved.lnk") `
  -Target $pushBatch `
  -WorkingDirectory $repoRoot `
  -Description "Commit and push approved CTRL+YOU source changes to GitHub" `
  -IconLocation "shell32.dll,167"

Write-Host "Created CTRL+YOU desktop shortcuts:" -ForegroundColor Green
Write-Host "  Direct app: $(Join-Path $desktop 'CTRL+YOU.lnk')"
Write-Host "  Latest dev: $(Join-Path $desktop 'CTRL+YOU Relaunch Stack.lnk')"
Write-Host "  Approve release: $(Join-Path $desktop 'CTRL+YOU Approve Release.lnk')"
Write-Host "  Push approved: $(Join-Path $desktop 'CTRL+YOU Push Approved.lnk')"
