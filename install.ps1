# Maral installer for Windows.
# Run:  powershell -ExecutionPolicy Bypass -File .\install.ps1

$Host.UI.RawUI.WindowTitle = "Maral Installer"
Set-Location -LiteralPath $PSScriptRoot

function Stop-Install($message) {
    Write-Host "`n$message" -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

# Returns the path of a Python 3.10+ that includes tkinter, or $null.
function Find-Python {
    $check = "import sys, tkinter; sys.version_info >= (3, 10) and print(sys.executable)"
    $candidates = @("py", "python", "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe")
    foreach ($candidate in $candidates) {
        if (Get-Command $candidate -ErrorAction SilentlyContinue) {
            $path = & $candidate -c $check 2>$null
            if ($LASTEXITCODE -eq 0 -and $path) { return $path }
        }
    }
    return $null
}

Write-Host "=== Maral installer ===" -ForegroundColor Magenta

if (-not (Test-Path -LiteralPath ".\robot.py")) {
    Stop-Install "robot.py is missing. Keep it in the same folder as install.ps1."
}
if (Get-Process -Name "Maral" -ErrorAction SilentlyContinue) {
    Stop-Install "Maral is open. Right-click the robot, choose Quit, then run this again."
}

Write-Host "Checking for Python..."
$python = Find-Python
if (-not $python) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Stop-Install "Install Python from https://www.python.org/downloads/ and run this again."
    }
    Write-Host "Installing Python..."
    winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
    $python = Find-Python
    if (-not $python) { Stop-Install "Python setup failed. Restart the PC and run this again." }
}

Write-Host "Using $python"
Write-Host "Installing Maral. This takes a few minutes..."
& $python -m ensurepip --upgrade | Out-Null
& $python ".\robot.py" --install
if ($LASTEXITCODE -ne 0) {
    Stop-Install "Installation failed. Check your internet connection and the messages above."
}

Write-Host "`nSUCCESS. Open Maral from your Desktop, then add your API key in Settings." -ForegroundColor Green
Read-Host "Press Enter to close"
