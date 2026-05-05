param(
  [string]$ShortcutPath = "$([Environment]::GetFolderPath('Desktop'))\CTRL+YOU.lnk",
  [string]$ReleaseExe = ""
)

$ErrorActionPreference = "Stop"

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptRoot
$releaseCandidates = @(
  (Join-Path $repoRoot "src-tauri\target\release\CTRL+YOU.exe"),
  "D:\Softwares\ctrl+you\src-tauri\target\release\CTRL+YOU.exe"
)

if (-not $ReleaseExe) {
  $ReleaseExe = $releaseCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}

if (-not (Test-Path $ReleaseExe)) {
  throw "Release EXE was not found: $ReleaseExe. Run npm run build after installing Visual Studio Build Tools."
}

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($ShortcutPath)
$shortcut.TargetPath = $ReleaseExe
$shortcut.WorkingDirectory = Split-Path $ReleaseExe -Parent
$iconPath = Join-Path $repoRoot "src-tauri\icons\ctrl-you-bolt.ico"
if (-not (Test-Path $iconPath)) {
  $iconPath = Join-Path $repoRoot "src-tauri\icons\icon.ico"
}
if (-not (Test-Path $iconPath)) {
  $iconPath = "D:\Softwares\ctrl+you\src-tauri\icons\ctrl-you-bolt.ico"
}
if (-not (Test-Path $iconPath)) {
  $iconPath = "D:\Softwares\ctrl+you\src-tauri\icons\icon.ico"
}
if (Test-Path $iconPath) {
  $shortcut.IconLocation = "$iconPath,0"
}
$shortcut.Description = "Launch CTRL+YOU packaged desktop app"
$shortcut.Save()

Write-Host "Created direct CTRL+YOU shortcut: $ShortcutPath"
Write-Host "Tip: use scripts\create-desktop-shortcuts.ps1 to refresh all CTRL+YOU desktop shortcuts."
