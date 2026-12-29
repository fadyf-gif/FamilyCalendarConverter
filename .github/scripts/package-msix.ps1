$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = (Get-Location).Path
$sourceApp = Join-Path $repoRoot "dist\FamilyCalendarConverter"
$iconPath = Join-Path $repoRoot "app\resources\app.ico"
$packageRoot = Join-Path $env:RUNNER_TEMP "FccPackage"
$outputPackage = Join-Path $env:RUNNER_TEMP "FamilyCalendarConverter.msix"
$validationRoot = Join-Path $env:RUNNER_TEMP "FccValidation"

if (-not (Test-Path -LiteralPath (Join-Path $sourceApp "FamilyCalendarConverter.exe"))) {
    throw "PyInstaller output is missing FamilyCalendarConverter.exe."
}
if (-not (Test-Path -LiteralPath $iconPath)) {
    throw "Application icon is missing: $iconPath"
}

# Start from a clean directory and preserve the complete PyInstaller output.
foreach ($path in @($packageRoot, $validationRoot)) {
    if (Test-Path -LiteralPath $path) {
        Remove-Item -LiteralPath $path -Recurse -Force
    }
}
New-Item -ItemType Directory -Path $packageRoot -Force | Out-Null
Copy-Item -Path (Join-Path $sourceApp "*") -Destination $packageRoot -Recurse -Force

# python-docx 1.2.0 ships an unpacked editable source template directory.
# Its runtime API uses docx/templates/default.docx instead; the unpacked
# source directory is not read at runtime and contains the MSIX-invalid
# package path _rels/.rels. Remove only this non-runtime build artifact.
$docxSourceTemplate = Join-Path $packageRoot "_internal\docx\templates\default-docx-template"
$docxRuntimeTemplate = Join-Path $packageRoot "_internal\docx\templates\default.docx"
if (-not (Test-Path -LiteralPath $docxRuntimeTemplate -PathType Leaf)) {
    throw "python-docx runtime template is missing: _internal\docx\templates\default.docx"
}
if (Test-Path -LiteralPath $docxSourceTemplate -PathType Container) {
    Remove-Item -LiteralPath $docxSourceTemplate -Recurse -Force
    Write-Host "Excluded python-docx editable source template; retained default.docx runtime template."
}

# Create required MSIX logo assets from the application's existing icon.
$assetsPath = Join-Path $packageRoot "Assets"
New-Item -ItemType Directory -Path $assetsPath -Force | Out-Null
$env:FCC_PACKAGE_ROOT = $packageRoot
@'
import os
from pathlib import Path
from PIL import Image

source = Image.open(r"app/resources/app.ico").convert("RGBA")
output = Path(os.environ["FCC_PACKAGE_ROOT"]) / "Assets"
for filename, size in (
    ("Square44x44Logo.png", 44),
    ("Square150x150Logo.png", 150),
    ("StoreLogo.png", 50),
):
    source.resize((size, size), Image.Resampling.LANCZOS).save(
        output / filename, format="PNG"
    )
'@ | Set-Content -LiteralPath (Join-Path $env:RUNNER_TEMP "create_msix_assets.py") -Encoding UTF8
python (Join-Path $env:RUNNER_TEMP "create_msix_assets.py")
if ($LASTEXITCODE -ne 0) {
    throw "Failed to create the MSIX logo assets."
}

# Microsoft Store package identity supplied in Partner Center.
$manifest = @'
<?xml version="1.0" encoding="utf-8"?>
<Package
  xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
  xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
  xmlns:uap10="http://schemas.microsoft.com/appx/manifest/uap/windows10/10"
  xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
  IgnorableNamespaces="uap uap10 rescap">
  <Identity
    Name="MaplebyteSoftware.FamilyCalendarConverter"
    Publisher="CN=0F3F37D3-3532-402C-B0B0-81AFCA0DA15D"
    Version="1.0.0.0"
    ProcessorArchitecture="x64" />
  <Properties>
    <DisplayName>Family Calendar Converter</DisplayName>
    <PublisherDisplayName>Maplebyte Software</PublisherDisplayName>
    <Description>Convert family schedules and documents into calendar files.</Description>
    <Logo>Assets\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19041.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Resources>
    <Resource Language="en-us" />
  </Resources>
  <Applications>
    <Application
      Id="FamilyCalendarConverter"
      Executable="FamilyCalendarConverter.exe"
      uap10:RuntimeBehavior="packagedClassicApp"
      uap10:TrustLevel="mediumIL">
      <uap:VisualElements
        DisplayName="Family Calendar Converter"
        Description="Convert family schedules and documents into calendar files."
        Square150x150Logo="Assets\Square150x150Logo.png"
        Square44x44Logo="Assets\Square44x44Logo.png"
        BackgroundColor="#101827" />
    </Application>
  </Applications>
  <Capabilities>
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
</Package>
'@
$manifestPath = Join-Path $packageRoot "AppxManifest.xml"
[System.IO.File]::WriteAllText($manifestPath, $manifest, [System.Text.UTF8Encoding]::new($false))
[xml]$manifestXml = Get-Content -LiteralPath $manifestPath -Raw
if ($manifestXml.Package.Identity.Name -ne "MaplebyteSoftware.FamilyCalendarConverter") {
    throw "The MSIX manifest identity is incorrect."
}

$requiredPayloads = @(
    "FamilyCalendarConverter.exe",
    "_internal\ocr\tesseract.exe",
    "_internal\ocr\tessdata\eng.traineddata",
    "Assets\Square44x44Logo.png",
    "Assets\Square150x150Logo.png",
    "Assets\StoreLogo.png"
)
foreach ($relativePath in $requiredPayloads) {
    if (-not (Test-Path -LiteralPath (Join-Path $packageRoot $relativePath) -PathType Leaf)) {
        throw "Required MSIX payload is missing: $relativePath"
    }
}

# Record the complete payload. Nothing is renamed or silently excluded.
$expectedFiles = @(Get-ChildItem -LiteralPath $packageRoot -Recurse -File -Force)
Write-Host "MSIX staging contains $($expectedFiles.Count) files."
Write-Host "Staging root: $packageRoot"

# Locate MakeAppx in the Windows SDK. Microsoft documents the standard
# installation under Program Files (x86), not Program Files.
$sdkRoots = @(
    (Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\bin"),
    (Join-Path $env:ProgramFiles "Windows Kits\10\bin")
) | Select-Object -Unique

$makeAppxCandidates = @()
foreach ($sdkRoot in $sdkRoots) {
    if (Test-Path -LiteralPath $sdkRoot -PathType Container) {
        $makeAppxCandidates += Get-ChildItem -LiteralPath $sdkRoot -Filter "MakeAppx.exe" -File -Recurse -ErrorAction SilentlyContinue |
            Where-Object { $_.Directory.Name -eq "x64" }
    }
}

# Also support the Windows SDK App Certification Kit fallback location.
$appCertificationKitPaths = @(
    (Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\App Certification Kit\MakeAppx.exe"),
    (Join-Path $env:ProgramFiles "Windows Kits\10\App Certification Kit\MakeAppx.exe")
)
foreach ($candidatePath in $appCertificationKitPaths) {
    if (Test-Path -LiteralPath $candidatePath -PathType Leaf) {
        $makeAppxCandidates += Get-Item -LiteralPath $candidatePath
    }
}

$makeAppx = $makeAppxCandidates |
    Sort-Object -Property FullName -Descending |
    Select-Object -First 1

if (-not $makeAppx) {
    Write-Host "Windows SDK locations checked:"
    $sdkRoots | ForEach-Object { Write-Host "  $_" }
    throw "MakeAppx.exe was not found. The Windows SDK must be installed on this runner."
}
if (Test-Path -LiteralPath $outputPackage) {
    Remove-Item -LiteralPath $outputPackage -Force
}
Write-Host "Using MakeAppx: $($makeAppx.FullName)"
Write-Host "Creating unsigned MSIX package from the staged directory..."
& $makeAppx.FullName pack /v /d $packageRoot /p $outputPackage /o
$packExitCode = $LASTEXITCODE
if ($packExitCode -ne 0) {
    throw "MakeAppx failed with exit code $packExitCode. No payload files were renamed or excluded; the verbose MakeAppx output above is the diagnostic."
}
if (-not (Test-Path -LiteralPath $outputPackage -PathType Leaf)) {
    throw "MakeAppx reported success but did not create the MSIX file."
}

# Unpack and verify every staged file survived packaging.
& $makeAppx.FullName unpack /v /p $outputPackage /d $validationRoot /o
$unpackExitCode = $LASTEXITCODE
if ($unpackExitCode -ne 0) {
    throw "The generated MSIX could not be unpacked (exit code $unpackExitCode)."
}
foreach ($file in $expectedFiles) {
    $relativePath = $file.FullName.Substring($packageRoot.Length).TrimStart([char[]]@([char]92, [char]47))
    $unpackedPath = Join-Path $validationRoot $relativePath
    if (-not (Test-Path -LiteralPath $unpackedPath -PathType Leaf)) {
        throw "A staged file is missing from the unpacked MSIX: $relativePath"
    }
}

$unpackedManifestPath = Join-Path $validationRoot "AppxManifest.xml"
if (-not (Test-Path -LiteralPath $unpackedManifestPath)) {
    throw "The unpacked MSIX does not contain AppxManifest.xml."
}
[xml]$unpackedManifest = Get-Content -LiteralPath $unpackedManifestPath -Raw
$identity = $unpackedManifest.Package.Identity
if ($identity.Name -ne "MaplebyteSoftware.FamilyCalendarConverter" -or
    $identity.Publisher -ne "CN=0F3F37D3-3532-402C-B0B0-81AFCA0DA15D" -or
    $unpackedManifest.Package.Properties.PublisherDisplayName -ne "Maplebyte Software") {
    throw "The unpacked MSIX does not contain the expected Microsoft Store identity."
}
# The Store rejects a second upload with a version it has already seen, so the
# package must carry the version in the VERSION file (e.g. 1.3.0 -> 1.3.0.0).
if ($env:FCC_MSIX_VERSION -and $identity.Version -ne $env:FCC_MSIX_VERSION) {
    throw "The MSIX version is $($identity.Version) but VERSION says $env:FCC_MSIX_VERSION."
}
Write-Host "MSIX version: $($identity.Version)"
foreach ($relativePath in $requiredPayloads) {
    if (-not (Test-Path -LiteralPath (Join-Path $validationRoot $relativePath) -PathType Leaf)) {
        throw "The final MSIX is missing a required file: $relativePath"
    }
}

New-Item -ItemType Directory -Path "dist\msix" -Force | Out-Null
$finalPackage = Join-Path $repoRoot "dist\msix\FamilyCalendarConverter.msix"
Copy-Item -LiteralPath $outputPackage -Destination $finalPackage -Force
Write-Host "MSIX created and unpacked successfully."
Write-Host "Verified all $($expectedFiles.Count) staged files are present in the package."
Get-Item -LiteralPath $finalPackage | Format-List Name, Length
