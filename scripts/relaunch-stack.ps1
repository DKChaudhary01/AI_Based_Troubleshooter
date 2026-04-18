param(
  [switch]$SkipSync,
  [switch]$OpenLogOnFailure
)

$ErrorActionPreference = "Stop"

function Write-Step {
  param([string]$Message)
  Write-Host "[CTRL+YOU] $Message" -ForegroundColor Cyan
}

function Sync-Path {
  param(
    [string]$SourceRoot,
    [string]$RuntimeRoot,
    [string]$RelativePath
  )

  $sourcePath = Join-Path $SourceRoot $RelativePath
  if (-not (Test-Path $sourcePath)) {
    return
  }

  $runtimePath = Join-Path $RuntimeRoot $RelativePath
  New-Item -ItemType Directory -Force -Path $runtimePath | Out-Null

  $robocopyArgs = @(
    $sourcePath,
    $runtimePath,
    "/E",
    "/XO",
    "/NFL",
    "/NDL",
    "/NJH",
    "/NJS",
    "/NP",
    "/XD",
    "node_modules",
    "dist",
    "build",
    "target",
    "backend-dist",
    "__pycache__",
    ".venv",
    ".git",
    ".next",
    ".turbo",
    "/XF",
    "*.pyc"
  )

  & robocopy @robocopyArgs | Out-Null
  if ($LASTEXITCODE -ge 8) {
    throw "Sync failed for '$RelativePath' (robocopy exit code: $LASTEXITCODE)."
  }
}

function Get-ProjectProcesses {
  param([string]$RuntimeRoot)

  $escapedRoot = [Regex]::Escape($RuntimeRoot)
  Get-CimInstance Win32_Process | Where-Object {
    $_.ProcessId -ne $PID -and
    $_.Name -match "^(CTRL\+YOU\.exe|ctrl-you-backend\.exe|node\.exe|python(?:w)?\.exe|cmd\.exe|powershell\.exe|cargo\.exe|rustc\.exe)$" -and
    (
      ($_.ExecutablePath -and $_.ExecutablePath -like "$RuntimeRoot*") -or
      ($_.CommandLine -and $_.CommandLine -match $escapedRoot)
    )
  }
}

function Stop-PortListeners {
  param(
    [string]$RuntimeRoot,
    [int[]]$Ports
  )

  $listeners = foreach ($port in $Ports) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
  }

  if (-not $listeners) {
    return
  }

  $seen = @{}
  foreach ($listener in $listeners) {
    $procId = [int]$listener.OwningProcess
    if ($seen.ContainsKey($procId)) {
      continue
    }

    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue
    if (-not $processInfo) {
      continue
    }

    $isProjectProcess =
      (($processInfo.ExecutablePath -and $processInfo.ExecutablePath -like "$RuntimeRoot*")) -or
      (($processInfo.CommandLine) -and ($processInfo.CommandLine -match [Regex]::Escape($RuntimeRoot))) -or
      (
        $processInfo.Name -match "^python(?:w)?\.exe$" -and
        $processInfo.CommandLine -and
        $processInfo.CommandLine -match "uvicorn\s+main:app\s+--host\s+127\.0\.0\.1\s+--port\s+8000"
      )

    if (-not $isProjectProcess) {
      continue
    }

    Write-Step "Freeing localhost port $($listener.LocalPort) from $($processInfo.Name) ($procId)..."
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    $seen[$procId] = $true
  }
}

function Stop-UvicornProcesses {
  $backendPythonProcesses = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match "^python(?:w)?\.exe$" -and
    $_.CommandLine -and
    (
      $_.CommandLine -match "uvicorn\s+main:app\s+--host\s+127\.0\.0\.1\s+--port\s+8000" -or
      (
        $_.CommandLine -match "multiprocessing\.spawn" -and
        $_.CommandLine -match "--multiprocessing-fork"
      )
    )
  }

  if (-not $backendPythonProcesses) {
    return
  }

  Write-Step "Stopping stale backend Python processes..."
  foreach ($processInfo in $backendPythonProcesses) {
    Stop-Process -Id $processInfo.ProcessId -Force -ErrorAction SilentlyContinue
  }
}

$sourceCandidates = @(
  (Join-Path $PSScriptRoot ".."),
  "C:\Users\dkcha\OneDrive\Desktop\Projects\ctrl+you",
  "C:\Users\dkcha\OneDrive\Desktop\ctrl-you"
) | Select-Object -Unique
$sourceRoot = $sourceCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $sourceRoot) {
  throw "No usable source project path was found."
}
$sourceRoot = (Resolve-Path $sourceRoot).Path
$runtimeCandidates = @(
  "D:\Softwares\ctrl+you",
  $sourceRoot
)
$runtimeRoot = $runtimeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $runtimeRoot) {
  throw "No usable project path was found."
}

$tempRoot = if (Test-Path "D:\") { "D:\temp\ctrl-you-run" } else { Join-Path $env:TEMP "ctrl-you-run" }
$npmCache = if (Test-Path "D:\") { "D:\temp\npm-cache" } else { Join-Path $env:TEMP "npm-cache" }
$logFile = Join-Path $tempRoot "tauri-dev.log"

New-Item -ItemType Directory -Force -Path $tempRoot | Out-Null
New-Item -ItemType Directory -Force -Path $npmCache | Out-Null

Write-Step "Source root: $sourceRoot"
Write-Step "Runtime root: $runtimeRoot"

if (-not $SkipSync -and $sourceRoot -ne $runtimeRoot) {
  Write-Step "Syncing latest source into the runtime copy..."
  foreach ($path in @("backend", "frontend", "scripts", "src-tauri")) {
    Sync-Path -SourceRoot $sourceRoot -RuntimeRoot $runtimeRoot -RelativePath $path
  }

  foreach ($fileName in @("package.json", "package-lock.json")) {
    $sourceFile = Join-Path $sourceRoot $fileName
    $runtimeFile = Join-Path $runtimeRoot $fileName
    if (Test-Path $sourceFile) {
      Copy-Item -Path $sourceFile -Destination $runtimeFile -Force
    }
  }
}

$existing = @(Get-ProjectProcesses -RuntimeRoot $runtimeRoot)
if ($existing.Count -gt 0) {
  Write-Step "Stopping existing CTRL+YOU dev processes..."
  $existing | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
  Start-Sleep -Seconds 2
}

Stop-PortListeners -RuntimeRoot $runtimeRoot -Ports @(8000, 1420)
Stop-UvicornProcesses
Start-Sleep -Seconds 2

$launchCommand = @"
`$env:TEMP = '$tempRoot'
`$env:TMP = '$tempRoot'
`$env:npm_config_cache = '$npmCache'
Set-Location '$runtimeRoot'
npm run dev *>&1 | Tee-Object -FilePath '$logFile'
"@

Write-Step "Starting CTRL+YOU dev stack..."
$launcher = Start-Process powershell -ArgumentList @(
  "-NoLogo",
  "-NoProfile",
  "-ExecutionPolicy",
  "Bypass",
  "-Command",
  $launchCommand
) -WindowStyle Hidden -PassThru

$backendHealthy = $false
$appRunning = $false
$appPath = Join-Path $runtimeRoot "src-tauri\target\debug\CTRL+YOU.exe"
$deadline = (Get-Date).AddMinutes(2)

do {
  try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 4
    if ($health.status -eq "ok") {
      $backendHealthy = $true
    }
  } catch {
  }

  $appRunning = @(Get-Process CTRL+YOU -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -eq $appPath
  }).Count -gt 0

  if ($backendHealthy -and $appRunning) {
    break
  }

  Start-Sleep -Seconds 2
} while ((Get-Date) -lt $deadline)

if (-not $backendHealthy -or -not $appRunning) {
  Write-Error "CTRL+YOU did not come back cleanly. Check $logFile"
  if ($OpenLogOnFailure -and (Test-Path $logFile)) {
    Start-Process notepad.exe $logFile
  }
  exit 1
}

Write-Step "Stack is ready."
Write-Step "App: $appPath"
Write-Step "Frontend: http://localhost:1420"
Write-Step "Backend: http://127.0.0.1:8000/health"
Write-Step "Log: $logFile"
