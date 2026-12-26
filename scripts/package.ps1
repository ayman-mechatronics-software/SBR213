# Builds the installation package from a committed version. Only files tracked by Git enter it: no password, no backup.
param([string]$Version = 'HEAD')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$label = (& git -C $root describe --tags --always $Version).TrimStart('v')
$folder = Join-Path $root 'dist'
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$package = Join-Path $folder "SBR213-$label-windows.zip"
& git -C $root archive --format=zip "--prefix=SBR213-$label/" -o $package $Version
if ($LASTEXITCODE -ne 0) { throw 'The package was not built.' }
$hash = (Get-FileHash $package -Algorithm SHA256).Hash.ToLower()
Set-Content "$package.sha256" "$hash  $(Split-Path $package -Leaf)" -Encoding ascii
Write-Output $package
Write-Output "SHA-256 $hash"
