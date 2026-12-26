# Runs change_database_password.py with the Python of Odoo.
param([string]$Account = 'openpg', [string]$Config = 'C:\odoo-custom-addons\odoo.conf')
$ErrorActionPreference = 'Stop'
trap { Write-Host "ERROR: $_" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
& (Get-Odoo).Python (Join-Path $PSScriptRoot 'change_database_password.py') -Account $Account -Config $Config
exit $LASTEXITCODE
