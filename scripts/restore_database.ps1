# Restores a backup made by backup_database.ps1 into a NEW database (never overwrites one).
# Example: .\restore_database.ps1 -Backup C:\odoo-data\backup\smart_factory_20261226_132452 -Database smart_factory_restored
param([Parameter(Mandatory)][string]$Backup, [Parameter(Mandatory)][string]$Database,
      [string]$Config = 'C:\odoo-custom-addons\odoo.conf')
$ErrorActionPreference = 'Stop'
$options = @{}
Get-Content $Config | Where-Object { $_ -match '^\s*(\w+)\s*=\s*(.*)$' } | ForEach-Object {
    $key, $value = $_ -split '=', 2
    $options[$key.Trim()] = $value.Trim()
}
$bin = (Get-Item 'C:\Program Files\Odoo 17*\PostgreSQL\bin' | Select-Object -First 1).FullName
if (-not $bin) { throw 'The PostgreSQL tools were not found.' }
$connection = @('-h', $options.db_host, '-p', $options.db_port, '-U', $options.db_user)
$target = Join-Path $options.data_dir "filestore\$Database"
if (Test-Path $target) { throw "The filestore $target already exists: choose another name." }
$env:PGPASSWORD = $options.db_password
try {
    & "$bin\createdb.exe" @connection -E UTF8 -T template0 $Database
    if ($LASTEXITCODE -ne 0) { throw 'The database could not be created (does it already exist?).' }
    & "$bin\pg_restore.exe" @connection --no-owner -d $Database "$Backup\database.dump"
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed with code $LASTEXITCODE." }
} finally { Remove-Item Env:PGPASSWORD }
if (Test-Path "$Backup\filestore") { Copy-Item "$Backup\filestore" $target -Recurse }
Write-Output "Restored into $Database"
