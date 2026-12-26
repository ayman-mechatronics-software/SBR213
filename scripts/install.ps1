# Installs SBR213 on a computer that already has Odoo 17 Community, or updates it.
#   - copies the modules to C:\odoo-custom-addons (a module that changes is saved first)
#   - writes odoo.conf when there is none, readable by you and the administrators only
#   - creates the demonstration factory, or updates the database when it exists
# Nothing is downloaded, no Windows service or security setting is changed.
param(
    [string]$Database = 'smart_factory', [string]$AddonsPath = 'C:\odoo-custom-addons', [string]$DataDir = 'C:\odoo-data',
    [int]$Port = 8070, [string]$DbUser, [string]$TimeZone = 'Europe/Paris', [switch]$Quiet
)
$ErrorActionPreference = 'Stop'
trap { Write-Host "ERROR: $_" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
$source = Join-Path (Split-Path $PSScriptRoot) 'odoo-custom-addons'
$modules = 'industrial_oee', 'industrial_eam', 'industrial_quality', 'industrial_control', 'industrial_twin', 'industrial_plant_demo'
$config = Join-Path $AddonsPath 'odoo.conf'

Write-Output '[1/4] Checking Odoo and PostgreSQL'
$odoo = Get-Odoo
Write-Output "      $($odoo.Home)"
if (-not (Test-Path $config) -and -not (Test-Port 5432)) { throw 'PostgreSQL does not answer on port 5432. Start its Windows service, then start again.' }

Write-Output "[2/4] Modules in $AddonsPath"
New-Item -ItemType Directory -Force -Path $AddonsPath, $DataDir | Out-Null
$target = Get-Item $AddonsPath
$real = if ($target.LinkType) { [string]@($target.Target)[0] } else { $target.FullName }
if ($real.TrimEnd('\') -eq (Get-Item $source).FullName.TrimEnd('\')) {
    Write-Output '      this folder is already used by Odoo, nothing to copy'
} else {
    $saved = Join-Path $DataDir ('backup\modules_{0:yyyyMMdd_HHmmss}' -f (Get-Date))
    foreach ($module in $modules) {
        $destination = Join-Path $AddonsPath $module
        if (Test-Path $destination) {
            New-Item -ItemType Directory -Force -Path $saved | Out-Null
            Move-Item $destination $saved
        }
        Copy-Item (Join-Path $source $module) $destination -Recurse
    }
    if (Test-Path $saved) { Write-Output "      previous modules saved in $saved" }
}

Write-Output "[3/4] Configuration $config"
if (Test-Path $config) {
    Write-Output '      kept as it is'
    if (Test-ConfigOpen $config) { Write-Output '      WARNING: other Windows accounts can read its passwords. Run scripts\protect_config.ps1.' }
} else {
    if (-not $DbUser) {
        Write-Output '      PostgreSQL account of Odoo, chosen during the Odoo setup (it proposes odoo / odoopwd).'
        $DbUser = Read-Host '      User'
    }
    $secret = $env:SBR213_DB_PASSWORD
    if (-not $secret) {
        $typed = Read-Host '      Password' -AsSecureString
        $secret = (New-Object System.Net.NetworkCredential('', $typed)).Password
    }
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $master = [Convert]::ToBase64String($bytes) -replace '[^A-Za-z0-9]', ''
    New-Item -ItemType File -Path $config | Out-Null
    Protect-Config $config
    $lines = '[options]', "addons_path = $($odoo.Core),$AddonsPath", "admin_passwd = $master", 'db_host = localhost', 'db_port = 5432',
        "db_user = $DbUser", "db_password = $secret", '; Local access only. Remove this line to open Odoo to the network.',
        'http_interface = 127.0.0.1', "http_port = $Port", "data_dir = $DataDir", "logfile = $DataDir\odoo.log", 'list_db = False'
    [System.IO.File]::WriteAllLines($config, $lines)
    Write-Output '      written; the master password is random and stored only there'
}

$options = Read-OdooConfig $config
$env:PGPASSWORD = $options.db_password
try {
    $found = & $odoo.Psql -h $options.db_host -p $options.db_port -U $options.db_user -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$($Database -replace "'", "''")'"
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL refused the connection. Correct db_user and db_password in $config, then start again." }
} finally { Remove-Item Env:PGPASSWORD }

if ($found) {
    Write-Output "[4/4] Updating the database '$Database' (it is saved first)"
    & (Join-Path $PSScriptRoot 'backup_database.ps1') -Database $Database -Config $config
    & $odoo.Python $odoo.Bin -c $config -d $Database -u industrial_oee --stop-after-init --no-http
    if ($LASTEXITCODE -ne 0) { throw "The update failed: read $($options.logfile). The backup is intact." }
} else {
    Write-Output "[4/4] Creating the demonstration factory '$Database' (about 5 to 10 minutes)"
    & (Join-Path $PSScriptRoot 'create_demo_database.ps1') -Database $Database -Config $config -TimeZone $TimeZone
}

if (-not $Quiet -and (Read-Host 'Create a shortcut on the desktop? (y/n)') -eq 'y') {
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'SBR213.lnk'))
    $shortcut.TargetPath = Join-Path (Split-Path $PSScriptRoot) 'Start.bat'
    $shortcut.WorkingDirectory = Split-Path $PSScriptRoot
    $shortcut.IconLocation = (Join-Path (Split-Path $PSScriptRoot) 'brand\sbr213.ico')
    $shortcut.Save()
}
Write-Output ''
Write-Output 'SBR213 is installed. Double-click Start.bat. First sign-in: admin / admin. Changing this password is mandatory before any real use: see documentation\SECURITY.md.'
