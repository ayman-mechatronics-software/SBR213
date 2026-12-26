# Limits odoo.conf, which holds passwords, to the current user, the administrators and the system.
#   -Check   shows the present rights and changes nothing
#   -Undo    puts back the rights saved by the last change
param([string]$Config = 'C:\odoo-custom-addons\odoo.conf', [switch]$Check, [switch]$Undo)
$ErrorActionPreference = 'Stop'
trap { Write-Host "ERROR: $_" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
$options = Read-OdooConfig $Config
$saved = Join-Path $options.data_dir 'odoo.conf.rights'
if ($Undo) {
    if (-not (Test-Path $saved)) { throw 'No saved rights were found.' }
    $rights = Get-Acl $Config
    $rights.SetSecurityDescriptorSddlForm((Get-Content $saved -Raw).Trim(), 'Access')
    [System.IO.File]::SetAccessControl($Config, $rights)
    Write-Output 'The previous rights were put back.'
} elseif (-not $Check) {
    if (Test-ConfigOpen $Config) {
        Set-Content $saved (Get-Acl $Config).GetSecurityDescriptorSddlForm('Access') -Encoding ascii
        Protect-Config $Config
        Get-Content $Config -TotalCount 1 | Out-Null
        Write-Output "Protected. The previous rights are saved in $saved (use -Undo)."
    } else { Write-Output 'Already protected.' }
}
(Get-Acl $Config).Access | Format-Table IdentityReference, FileSystemRights, IsInherited -AutoSize
if (Test-ConfigOpen $Config) { Write-Output 'OPEN: other Windows accounts can read this file.' } else { Write-Output 'CLOSED: only the accounts above can read this file.' }
if ($options.list_db -ne 'False') { Write-Output 'NOTE: the database manager is open. Write "list_db = False" in this file, then restart SBR213.' }
