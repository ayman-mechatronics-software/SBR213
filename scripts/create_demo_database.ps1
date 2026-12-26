# Creates a new database, installs the modules and loads one demonstration scenario:
#   plant   the complete platform with a simulated factory of six machines (default)
#   simple  the OEE module alone with 2 work centers and 10 orders over 20 days
# The history always ends yesterday (last working day for "simple"): run it again
# with a new name just before recording the video to get fresh dates.
param(
    [string]$Database = 'smart_factory',
    [ValidateSet('plant', 'simple')][string]$Scenario = 'plant',
    [string]$TimeZone = 'Europe/Paris',
    [string]$Config = 'C:\odoo-custom-addons\odoo.conf'
)
$module, $loader = if ($Scenario -eq 'plant') { 'industrial_plant_demo', 'load_plant.py' } else { 'industrial_oee', 'load_scenario.py' }
$odoo = Get-ChildItem 'C:\Program Files' -Directory -Filter 'Odoo 17*' | Select-Object -Last 1
if (-not $odoo) { throw 'Odoo 17 was not found in C:\Program Files.' }
$python = Join-Path $odoo.FullName 'python\python.exe'
$bin = Join-Path $odoo.FullName 'server\odoo-bin'

Write-Output "Installing the modules in database '$Database' (several minutes)..."
& $python $bin -c $Config -d $Database -i $module --without-demo=all --stop-after-init --no-http
if ($LASTEXITCODE -ne 0) { throw 'Installation failed: read the Odoo log.' }

Write-Output 'Loading the demonstration scenario (3 to 5 minutes for the plant)...'
# Files are used instead of a pipe: Windows PowerShell adds a byte order mark to piped text.
$env:OEE_DEMO_TZ = $TimeZone
$output = [System.IO.Path]::GetTempFileName()
$arguments = "`"$bin`" shell -c `"$Config`" -d $Database --no-http"
Start-Process $python -ArgumentList $arguments -NoNewWindow -Wait `
    -RedirectStandardInput (Join-Path $PSScriptRoot $loader) -RedirectStandardOutput $output
$result = Get-Content $output | Select-String 'SCENARIO LOADED'
Remove-Item $output
if (-not $result) { throw 'The scenario was not loaded: read the Odoo log.' }
Write-Output $result.Line
