# One-time setup for the PC companion app. Safe to re-run (e.g. after git pull).
#   Run:  powershell -ExecutionPolicy Bypass -File setup.ps1
#   (or double-click setup.bat)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Find-Python {
    # Returns the command for a Python >= 3.11, or $null.
    foreach ($cmd in @("py -3", "python")) {
        $exe, $arg = $cmd.Split(" ", 2)
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        try {
            $ver = & $exe $arg -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        } catch { continue }
        if ($ver -and [version]$ver -ge [version]"3.11") { return $cmd }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host "Python 3.11+ not found. Installing Python 3.12 with winget..." -ForegroundColor Yellow
    winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements
    # winget updates PATH for new shells only; refresh it for this one.
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    $py = Find-Python
    if (-not $py) { throw "Python install finished but python still isn't on PATH. Close this window, open a new one, and re-run setup." }
}
Write-Host "Using: $py"

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment in .venv ..."
    $exe, $arg = $py.Split(" ", 2)
    & $exe $arg -m venv .venv
}

& .venv\Scripts\python.exe -m pip install --upgrade pip --quiet
& .venv\Scripts\python.exe -m pip install -r pc\requirements.txt --quiet
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

Write-Host ""
Write-Host "Setup OK." -ForegroundColor Green
& .venv\Scripts\python.exe --version
Write-Host "Next: run.bat --mock --print"
