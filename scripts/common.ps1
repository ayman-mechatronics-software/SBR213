# Shared by install.ps1, start.ps1 and stop.ps1.
function Get-Odoo {
    $folder = Get-ChildItem $env:ProgramFiles -Directory -Filter 'Odoo 17*' | Sort-Object Name | Select-Object -Last 1
    if (-not $folder) {
        throw "Odoo 17 is not installed. Install it with its PostgreSQL component from https://nightly.odoo.com/17.0/nightly/windows/ (see documentation\INSTALLATION.md), then start again."
    }
    [pscustomobject]@{
        Home = $folder.FullName; Python = Join-Path $folder.FullName 'python\python.exe'
        Bin = Join-Path $folder.FullName 'server\odoo-bin'; Core = Join-Path $folder.FullName 'server\odoo\addons'
        Psql = Join-Path $folder.FullName 'PostgreSQL\bin\psql.exe' }
}
function Read-OdooConfig([string]$Path) {
    if (-not (Test-Path $Path)) { throw "$Path does not exist. Run Install.bat first." }
    $options = @{}
    foreach ($line in Get-Content $Path) {
        if ($line -match '^\s*(\w+)\s*=\s*(.*?)\s*$') { $options[$Matches[1]] = $Matches[2] }
    }
    $options
}
# Only the current user, the administrators and the system keep access.
function Protect-Config([string]$Path) {
    & icacls $Path /inheritance:r /grant:r "*$([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value):F" '*S-1-5-32-544:F' '*S-1-5-18:F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "The rights of $Path could not be changed." }
}
# True when an account other than these three can use the file.
function Test-ConfigOpen([string]$Path) {
    $allowed = 'S-1-5-32-544', 'S-1-5-18', [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $rules = (Get-Acl $Path).GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier])
    [bool]($rules | Where-Object { $_.AccessControlType -eq 'Allow' -and $allowed -notcontains $_.IdentityReference.Value })
}
function Test-Port([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try { $client.Connect('127.0.0.1', $Port); $true } catch { $false } finally { $client.Close() }
}
function Test-Odoo([int]$Port) {
    try { (Invoke-WebRequest "http://localhost:$Port/web/login" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch { $false }
}
# The Odoo server that Start.bat launched, or nothing. Its command line is checked: Windows reuses process numbers.
function Get-OwnServer([string]$PidFile, [string]$Config) {
    if (-not (Test-Path $PidFile)) { return }
    $number = [int](Get-Content $PidFile -TotalCount 1)
    Get-CimInstance Win32_Process -Filter "ProcessId = $number" |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains('odoo-bin') -and $_.CommandLine.Contains($Config) }
}
