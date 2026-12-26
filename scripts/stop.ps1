# Stops the server started by Start.bat, and no other program.
param([string]$Config = 'C:\odoo-custom-addons\odoo.conf')
$ErrorActionPreference = 'Stop'
trap { Write-Host "ERROR: $_" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
$options = Read-OdooConfig $Config
$port = if ($options.http_port) { [int]$options.http_port } else { 8069 }
$pidFile = Join-Path $options.data_dir "sbr213_$port.pid"
$server = Get-OwnServer $pidFile $Config
if ($server) {
    Stop-Process -Id $server.ProcessId -Confirm:$false
    Write-Output 'SBR213 is stopped.'
} else { Write-Output 'SBR213 was not running.' }
if (Test-Path $pidFile) { Remove-Item $pidFile }
