@echo off
setlocal
cd /d "C:\Users\dkcha\OneDrive\Desktop\ctrl-you"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "C:\Users\dkcha\OneDrive\Desktop\ctrl-you\scripts\approve-release.ps1" -Launch
if errorlevel 1 (
  echo.
  echo CTRL+YOU approve release failed.
  pause
)
