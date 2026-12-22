# Builds the SnagCopy MSIX package for sideloading or Microsoft Store submission.
#
# Prerequisites:
#   1. Build dist\SnagCopy\SnagCopy.exe first (build.ps1).
#   2. makeappx.exe and signtool.exe from the Windows SDK or the
#      Microsoft.Windows.SDK.BuildTools NuGet package. Pass -BuildToolsDir or
#      have them on PATH / in the default Windows Kits location.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\build_msix.ps1 -BuildToolsDir <dir>
#   powershell -ExecutionPolicy Bypass -File .\build_msix.ps1 -BuildToolsDir <dir> `
#       -CertPfx <cert.pfx> -CertPassword <password>
#
# Store submission: set -IdentityName, -Publisher and -PublisherDisplayName to
# the values from Partner Center > Product management > Product identity.
param(
    [string]$BuildToolsDir = "",
    [string]$CertPfx = "",
    [string]$CertPassword = "",
    [string]$IdentityName = "",
    [string]$Publisher = "",
    [string]$PublisherDisplayName = "",
    [string]$Version = "",
    [switch]$SkipBuildCheck
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Find-SdkTool {
    param([string]$ToolName)
    if ($BuildToolsDir) {
        $hit = Get-ChildItem -LiteralPath $BuildToolsDir -Recurse -Filter "$ToolName.exe" -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match '\\x64\\' } | Select-Object -First 1
        if ($hit) { return $hit.FullName }
        throw "$ToolName.exe was not found under -BuildToolsDir '$BuildToolsDir'."
    }
    $cmd = Get-Command "$ToolName.exe" -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($root in @(
            (Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\bin"),
            (Join-Path $env:ProgramFiles "Windows Kits\10\bin"))) {
        if ($root -and (Test-Path -LiteralPath $root)) {
            $hit = Get-ChildItem -LiteralPath $root -Recurse -Filter "$ToolName.exe" -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -match '\\x64\\' } | Sort-Object FullName -Descending | Select-Object -First 1
            if ($hit) { return $hit.FullName }
        }
    }
    throw "$ToolName.exe was not found. Install the Windows SDK or Microsoft.Windows.SDK.BuildTools, or pass -BuildToolsDir."
}

$project = $PSScriptRoot
$dist = Join-Path $project "dist\SnagCopy"
$exe = Join-Path $dist "SnagCopy.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "dist\SnagCopy\SnagCopy.exe was not found. Run .\build.ps1 first."
}

$makeappx = Find-SdkTool "makeappx"
$signtool = if ($CertPfx) { Find-SdkTool "signtool" } else { $null }
Write-Host "==> makeappx: $makeappx"
if ($signtool) { Write-Host "==> signtool: $signtool" }

$stage = Join-Path $project "build\msix\SnagCopy"
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null

# 1. Application files: SnagCopy.exe and the _internal runtime folder.
Copy-Item -LiteralPath $exe -Destination $stage
$internal = Join-Path $dist "_internal"
if (Test-Path -LiteralPath $internal) {
    Copy-Item -LiteralPath $internal -Destination (Join-Path $stage "_internal") -Recurse
}

# 2. Manifest and tile assets.
$manifestSource = Join-Path $project "packaging\msix\AppxManifest.xml"
$manifestTarget = Join-Path $stage "AppxManifest.xml"
Copy-Item -LiteralPath $manifestSource -Destination $manifestTarget
Copy-Item -LiteralPath (Join-Path $project "packaging\msix\Assets") -Destination (Join-Path $stage "Assets") -Recurse

# 3. Optional identity overrides (for the Microsoft Store identity).
$manifest = New-Object System.Xml.XmlDocument
$manifest.PreserveWhitespace = $true
$manifest.Load($manifestTarget)
$ns = New-Object System.Xml.XmlNamespaceManager($manifest.NameTable)
$ns.AddNamespace("m", "http://schemas.microsoft.com/appx/manifest/foundation/windows10")
$identity = $manifest.SelectSingleNode("//m:Identity", $ns)
if (-not $identity) { throw "Identity element not found in AppxManifest.xml" }
if ($IdentityName) { $identity.SetAttribute("Name", $IdentityName) }
if ($Publisher) { $identity.SetAttribute("Publisher", $Publisher) }
if ($Version) { $identity.SetAttribute("Version", $Version) }
if ($PublisherDisplayName) {
    $displayNode = $manifest.SelectSingleNode("//m:Properties/m:PublisherDisplayName", $ns)
    if ($displayNode) { $displayNode.InnerText = $PublisherDisplayName }
}
$identityName = $identity.GetAttribute("Name")
$packageVersion = $identity.GetAttribute("Version")
$publisherValue = $identity.GetAttribute("Publisher")
$manifest.Save($manifestTarget)
Write-Host "==> Package identity: Name=$identityName Publisher=$publisherValue Version=$packageVersion"

# 4. Pack.
$outDir = Join-Path $project "dist"
New-Item -ItemType Directory -Path $outDir -Force | Out-Null
$outFile = Join-Path $outDir ("SnagCopy_{0}_x64.msix" -f $packageVersion)
if (Test-Path -LiteralPath $outFile) { Remove-Item -LiteralPath $outFile -Force }
& $makeappx pack /d $stage /p $outFile /o
if ($LASTEXITCODE -ne 0) { throw "makeappx failed with exit code $LASTEXITCODE" }

# 5. Optional signing (needed for local sideloading; the Store re-signs uploads).
if ($CertPfx) {
    $certPath = (Resolve-Path -LiteralPath $CertPfx).Path
    $signArgs = @("sign", "/fd", "SHA256", "/f", $certPath)
    if ($CertPassword) { $signArgs += @("/p", $CertPassword) }
    $signArgs += @("/d", "SnagCopy", $outFile)
    & $signtool @signArgs
    if ($LASTEXITCODE -ne 0) { throw "signtool failed with exit code $LASTEXITCODE" }
    Write-Host "==> Signed $outFile"
} else {
    Write-Host "==> Built unsigned $outFile (pass -CertPfx/-CertPassword to sign for sideloading)"
}

$sizeMb = [Math]::Round((Get-Item -LiteralPath $outFile).Length / 1MB, 1)
Write-Host "==> MSIX: $outFile ($sizeMb MB)"
