# Starts SBR213 and opens the browser when the server is ready. Running it twice is harmless.
param([string]$Database = 'smart_factory', [string]$Config = 'C:\odoo-custom-addons\odoo.conf', [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
trap { Write-Host "ERROR: $_" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
$odoo = Get-Odoo
$options = Read-OdooConfig $Config
$port = if ($options.http_port) { [int]$options.http_port } else { 8069 }
$pidFile = Join-Path $options.data_dir "sbr213_$port.pid"
$address = "http://localhost:$port/web"

if (Test-Port $port) {
    $running = Get-OwnServer $pidFile $Config
    if (-not $running) { throw "Port $port is used by another program. Close it, or change http_port in $Config." }
    if (-not $running.CommandLine.Contains("-d $Database ")) { throw 'SBR213 is running with another database. Use Stop.bat first.' }
    Write-Output 'SBR213 is already running.'
} else {
    if (-not (Test-Port ([int]$options.db_port))) { throw "PostgreSQL does not answer on port $($options.db_port). Start its Windows service, then start again." }
    Write-Output "Starting SBR213 with the database '$Database'..."
    $arguments = "`"$($odoo.Bin)`" -c `"$Config`" -d $Database --db-filter=^$Database`$"
    $server = Start-Process $odoo.Python -ArgumentList $arguments -WindowStyle Hidden -PassThru
    Set-Content -Path $pidFile -Value $server.Id -Encoding ascii
    $limit = (Get-Date).AddMinutes(3)
    while (-not (Test-Odoo $port)) {
        if ($server.HasExited) { throw "The server stopped during its start. Read $($options.logfile)." }
        if ((Get-Date) -gt $limit) { throw "The server does not answer after 3 minutes. Read $($options.logfile)." }
        Start-Sleep -Milliseconds 700
    }
}
Write-Output "SBR213 is ready: $address"
Write-Output 'You may close this window. Use Stop.bat to stop the server.'
if (-not $NoBrowser) { Start-Process $address }
