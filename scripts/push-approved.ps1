param(
  [string]$Message = ""
)

$ErrorActionPreference = "Stop"

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptRoot

function Write-Step($message) {
  Write-Host ""
  Write-Host "==> $message" -ForegroundColor Cyan
}

if (-not (Test-Path -LiteralPath (Join-Path $repoRoot ".git"))) {
  throw "This is not the CTRL+YOU Git source repo: $repoRoot"
}

Set-Location $repoRoot

$secretMatches = git status --short --untracked-files=all | Select-String -Pattern "config\.local\.json|\.env" -CaseSensitive:$false
if ($secretMatches) {
  throw "Refusing to push because a local secret/config file appears in Git status. Check .gitignore before pushing."
}

$changes = git status --short
if (-not $changes) {
  Write-Step "No source changes to push"
  git status --short
  exit 0
}

if (-not $Message) {
  $stamp = Get-Date -Format "yyyy-MM-dd HH:mm"
  $Message = "Approve CTRL+YOU update ($stamp)"
}

Write-Step "Staging approved source changes"
git add -A -- . `
  ':!*.log' `
  ':!backend/*.db' `
  ':!backend/*.sqlite3' `
  ':!backend/guided-fix/**' `
  ':!backend/repair-snapshots/**' `
  ':!backend-dist/**' `
  ':!.pyinstaller-work/**' `
  ':!frontend/dist/**' `
  ':!src-tauri/target/**'

Write-Step "Creating commit"
git commit -m $Message

Write-Step "Pushing to GitHub"
$branch = git branch --show-current
if (-not $branch) {
  $branch = "main"
}
git push origin $branch

Write-Host ""
Write-Host "Pushed approved CTRL+YOU update to origin/$branch." -ForegroundColor Green
