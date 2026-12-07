<#
.SYNOPSIS
    Compile QStack en exécutable Windows (PyInstaller), crée l'archive ZIP portable
    et génère automatiquement l'installateur Windows (Inno Setup) si ISCC.exe est présent.

.EXAMPLE
    .\build_windows.ps1
    .\build_windows.ps1 -Version "1.2.2"
    .\build_windows.ps1 -OneFile
    .\build_windows.ps1 -SkipInstaller
#>
[CmdletBinding()]
param(
    [string]$Version = "1.2.2",
    [string]$PythonExe = "python",
    [switch]$OneFile,
    [switch]$SkipVenv,
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RootDir

Write-Host "=== QStack v$Version — Build Windows x64 ===" -ForegroundColor Cyan

if (-not $SkipVenv) {
    $BuildVenv = Join-Path $RootDir ".venv_build"
    if (-not (Test-Path $BuildVenv)) {
        Write-Host "[1/6] Création de l'environnement de build (.venv_build)..." -ForegroundColor Yellow
        & $PythonExe -m venv $BuildVenv
    }
    $Py = Join-Path $BuildVenv "Scripts\python.exe"
} else {
    $Py = $PythonExe
}

Write-Host "[2/6] Installation des dépendances et de PyInstaller..." -ForegroundColor Yellow
& $Py -m pip install --upgrade pip
& $Py -m pip install -r (Join-Path $RootDir "requirements.txt") pyinstaller

Write-Host "[3/6] Préparation de Extras/Companion et de l'icône qstack.ico..." -ForegroundColor Yellow
& $Py -c "import companion_profile; companion_profile.ensure_companion_extras_dir(force_update_profile=True, base_dir=r'$RootDir')"
& $Py -c "import os; os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen'); from PyQt6.QtGui import QGuiApplication; app = QGuiApplication([]); import main; main.ensure_qstack_ico(r'$RootDir')"

Write-Host "[4/6] Compilation PyInstaller (qstack.spec)..." -ForegroundColor Yellow
if ($OneFile) {
    $env:QSTACK_ONEFILE = "1"
} else {
    $env:QSTACK_ONEFILE = "0"
}
& $Py -m PyInstaller --clean --noconfirm (Join-Path $RootDir "qstack.spec")

Write-Host "[5/6] Création de l'archive portable Windows (.zip)..." -ForegroundColor Yellow
$DistDir = Join-Path $RootDir "dist"
$ArchivePath = Join-Path $DistDir "QStack-v$Version-Windows-x64.zip"
if (Test-Path $ArchivePath) {
    Remove-Item $ArchivePath -Force
}

if ($OneFile) {
    $ExePath = Join-Path $DistDir "QStack.exe"
    Compress-Archive -Path $ExePath -DestinationPath $ArchivePath -CompressionLevel Optimal
} else {
    $FolderPath = Join-Path $DistDir "QStack"
    Compress-Archive -Path $FolderPath -DestinationPath $ArchivePath -CompressionLevel Optimal
}
Write-Host "Archive portable générée : $ArchivePath" -ForegroundColor Green

# ------------------------------------------------------------------------------
# [6/6] Génération de l'installateur Windows avec assistant (Inno Setup)
# ------------------------------------------------------------------------------
function Find-InnoSetupCompiler {
    $cmd = Get-Command "iscc.exe" -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and (Test-Path $cmd.Source)) {
        return $cmd.Source
    }
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "C:\ProgramData\chocolatey\bin\ISCC.exe"
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) {
            return $c
        }
    }
    return $null
}

if (-not $SkipInstaller) {
    $IssPath = Join-Path $RootDir "installer_windows.iss"
    $Iscc = Find-InnoSetupCompiler
    if ($Iscc -and (Test-Path $IssPath)) {
        Write-Host "[6/6] Compilation de l'installateur Windows (Inno Setup : $Iscc)..." -ForegroundColor Yellow
        $OneFileFlag = if ($OneFile) { "1" } else { "0" }
        $SourceDir = if ($OneFile) { $DistDir } else { Join-Path $DistDir "QStack" }
        $IcoFile = Join-Path $RootDir "qstack.ico"
        & $Iscc `
            "/DMyAppVersion=$Version" `
            "/DMyOneFile=$OneFileFlag" `
            "/DMySourceDir=$SourceDir" `
            "/DMyOutputDir=$DistDir" `
            "/DMyIconFile=$IcoFile" `
            $IssPath
        if ($LASTEXITCODE -ne 0) {
            throw "Échec de compilation Inno Setup (code $LASTEXITCODE)."
        }
        $SetupPath = Join-Path $DistDir "QStack-Setup-$Version-x64.exe"
        Write-Host "Installateur Windows généré : $SetupPath" -ForegroundColor Green
    } else {
        Write-Host "[6/6] Inno Setup (ISCC.exe) non détecté : génération de l'installateur ignorée." -ForegroundColor DarkYellow
        Write-Host "      Pour générer l'installateur .exe, installez Inno Setup 6 : winget install JRSoftware.InnoSetup" -ForegroundColor DarkYellow
    }
} else {
    Write-Host "[6/6] Étape installateur ignorée (-SkipInstaller)." -ForegroundColor DarkGray
}

Write-Host "Build Windows terminé avec succès." -ForegroundColor Green
