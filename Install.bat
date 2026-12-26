@echo off
rem SBR213: see scripts\install.ps1 for what this does. Optional argument: -Database name
title SBR213
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" %*
if not "%errorlevel%"=="0" (pause) else (timeout /t 6 >nul 2>&1)
