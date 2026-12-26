@echo off
rem Starts Odoo 17 with the custom addons on http://localhost:8070 (keep this window open).
rem Usage: start_odoo.bat [database]      default: smart_factory
setlocal
set "DB=%~1"
if "%DB%"=="" set "DB=smart_factory"
for /d %%D in ("C:\Program Files\Odoo 17*") do set "ODOO=%%D"
if not defined ODOO echo Odoo 17 was not found in C:\Program Files. & pause & exit /b 1
echo Odoo is starting on http://localhost:8070 with database %DB%
"%ODOO%\python\python.exe" "%ODOO%\server\odoo-bin" -c "C:\odoo-custom-addons\odoo.conf" -d "%DB%" "--db-filter=^%DB%$"
pause
