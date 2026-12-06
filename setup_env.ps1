$ErrorActionPreference = "Stop"

function Find-PythonExe {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe",
        "C:\Python312\python.exe",
        "C:\Python311\python.exe",
        "C:\Program Files\Python312\python.exe",
        "C:\Program Files\Python311\python.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) {
            return $c
        }
    }
    return $null
}

$py = Find-PythonExe
if (-not $py) {
    Write-Host "Installation de Python 3.12 via winget..."
    winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
    $py = Find-PythonExe
}

if (-not $py) {
    throw "Impossible de trouver python.exe apres installation."
}

Write-Host "Python trouve : $py"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creation de l'environnement virtuel .venv..."
    & $py -m venv .venv
}

Write-Host "Installation des dependances (PyQt6, python-osc, PyOpenGL, numpy)..."
& ".venv\Scripts\python.exe" -m pip install --upgrade pip
& ".venv\Scripts\python.exe" -m pip install -r requirements.txt
Write-Host "Installation terminee avec succes !"
