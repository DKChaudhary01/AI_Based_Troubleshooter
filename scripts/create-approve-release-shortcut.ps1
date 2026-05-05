param(
  [string]$ShortcutPath = "$([Environment]::GetFolderPath('Desktop'))\CTRL+YOU Approve Release.lnk"
)

$ErrorActionPreference = "Stop"

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptRoot
$batPath = Join-Path $repoRoot "scripts\CTRL+YOU Approve Release.bat"
$approveScript = Join-Path $repoRoot "scripts\approve-release.ps1"
$iconPath = Join-Path $repoRoot "src-tauri\icons\icon.ico"

if (-not (Test-Path -LiteralPath $approveScript)) {
  throw "Approve release script was not found: $approveScript"
}

$batContent = @"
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

Set-Content -LiteralPath $batPath -Value $batContent -Encoding ASCII

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($ShortcutPath)
$shortcut.TargetPath = $batPath
$shortcut.WorkingDirectory = $repoRoot
if (Test-Path -LiteralPath $iconPath) {
  $shortcut.IconLocation = "$iconPath,0"
}
$shortcut.Description = "Build current CTRL+YOU code into the approved packaged app"
$shortcut.Save()

Write-Host "Created approve-release shortcut: $ShortcutPath"
