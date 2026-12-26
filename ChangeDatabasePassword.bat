@echo off
rem SBR213: changes the password of a PostgreSQL account. Optional argument: -Account name
title SBR213
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\change_database_password.ps1" %*
pause
