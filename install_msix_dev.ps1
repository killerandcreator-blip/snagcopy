#Requires -RunAsAdministrator
<#
.SYNOPSIS
    Trusts the SnagCopy development signing certificate and installs the MSIX package.

.DESCRIPTION
    For local sideloading, Windows only trusts package signing certificates that
    are in the Local Computer > Trusted People store. That store requires
    administrator rights, so run this script from an elevated PowerShell window.

    The script extracts the signer certificate from the MSIX signature, imports
    the public certificate into LocalMachine\TrustedPeople, installs the
    package for the current user, and prints the installed package details.

    Development certificate only: never share the private key (.pfx). For the
    Microsoft Store, replace the identity in AppxManifest.xml with your Partner
    Center identity and submit the package; the Store re-signs it.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install_msix_dev.ps1 `
        -MsixPath .\dist\SnagCopy_1.1.0.0_x64.msix
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$MsixPath
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $MsixPath)) {
    throw "MSIX package not found: $MsixPath"
}
$msix = (Resolve-Path -LiteralPath $MsixPath).Path

$signature = Get-AuthenticodeSignature -FilePath $msix
if ($signature.Status -ne "Valid" -or -not $signature.SignerCertificate) {
    throw "The package signature is not valid ($($signature.Status)). Sign the package first (build_msix.ps1 -CertPfx ...)."
}
$cert = $signature.SignerCertificate
Write-Host "==> Signer: $($cert.Subject) (thumbprint $($cert.Thumbprint))"

$cerPath = Join-Path $env:TEMP ("SnagCopy-signer-{0}.cer" -f $cert.Thumbprint)
Export-Certificate -Cert $cert -FilePath $cerPath -Force | Out-Null
Import-Certificate -FilePath $cerPath -CertStoreLocation "Cert:\LocalMachine\TrustedPeople" | Out-Null
Remove-Item -LiteralPath $cerPath -Force -ErrorAction SilentlyContinue
Write-Host "==> Trusted signer in LocalMachine\TrustedPeople"

Get-Process SnagCopy -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Add-AppxPackage -Path $msix -ForceApplicationShutdown
Write-Host "==> Installed $msix"

$pkg = Get-AppxPackage -Name SnagCopy | Sort-Object Version -Descending | Select-Object -First 1
if ($pkg) {
    $pkg | Select-Object Name, PackageFullName, PackageFamilyName, Version, InstallLocation, Status | Format-List
    Write-Host "Launch SnagCopy from the Start menu, or run:"
    Write-Host ("    explorer.exe shell:AppsFolder\{0}!SnagCopy" -f $pkg.PackageFamilyName)
}
