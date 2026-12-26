# Dumps the database and its filestore to C:\odoo-data\backup.
# Credentials are read from the local odoo.conf and are never printed.
param([string]$Database = 'smart_factory', [string]$Config = 'C:\odoo-custom-addons\odoo.conf')
$ErrorActionPreference = 'Stop'
$options = @{}
Get-Content $Config | Where-Object { $_ -match '^\s*(\w+)\s*=\s*(.*)$' } | ForEach-Object {
    $key, $value = $_ -split '=', 2
    $options[$key.Trim()] = $value.Trim()
}
$pgDump = Get-ChildItem 'C:\Program Files\Odoo 17*\PostgreSQL\bin\pg_dump.exe' | Select-Object -First 1
if (-not $pgDump) { throw 'pg_dump.exe was not found.' }
$folder = Join-Path $options.data_dir ("backup\{0}_{1:yyyyMMdd_HHmmss}" -f $Database, (Get-Date))
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$env:PGPASSWORD = $options.db_password
try {
    & $pgDump.FullName -h $options.db_host -p $options.db_port -U $options.db_user -Fc -f "$folder\database.dump" $Database
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with code $LASTEXITCODE." }
} finally { Remove-Item Env:PGPASSWORD }
$filestore = Join-Path $options.data_dir "filestore\$Database"
if (Test-Path $filestore) { Copy-Item $filestore "$folder\filestore" -Recurse }
Write-Output "Backup written to $folder"
