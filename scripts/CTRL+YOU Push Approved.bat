@echo off
setlocal
cd /d "C:\Users\dkcha\OneDrive\Desktop\ctrl-you"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "C:\Users\dkcha\OneDrive\Desktop\ctrl-you\scripts\push-approved.ps1"
if errorlevel 1 (
  echo.
  echo CTRL+YOU push approved failed.
  pause
)
