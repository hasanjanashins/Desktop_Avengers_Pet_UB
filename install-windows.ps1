<#
.SYNOPSIS
PokeDeskBuddy - Windows 10/11 from-scratch installer & clean-reinstall script.

.DESCRIPTION
Sets up PokeDeskBuddy on Windows using native Win32 32-bit per-pixel transparent
layered windows (UpdateLayeredWindow) and Pillow inside a clean local venv (win-env\).

Re-running this script cleanly resets previous PokeDeskBuddy launchers, command
shims, virtualenvs, and runtime state before reinstalling from scratch, while
preserving your persistent %APPDATA%\poke-deskbuddy\config.json file.

.PARAMETER Python
Optional path to a specific Python 3.9+ executable (e.g. C:\Python312\python.exe).

.PARAMETER Uninstall
Stop running pets, remove all installed command shims, PATH entry, win-env\,
and runtime state, then exit.

.PARAMETER Help
Show usage help and exit.
#>

[CmdletBinding()]
param(
    [string]$Python = "",
    [switch]$Uninstall,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $ProjectDir "win-env"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPythonW = Join-Path $VenvDir "Scripts\pythonw.exe"
$LauncherCmd = Join-Path $ProjectDir "launch-windows.cmd"
$ReqFile = Join-Path $ProjectDir "requirements-windows.txt"
$MainPy = Join-Path $ProjectDir "main.py"

$LocalAppData = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { Join-Path $HOME "AppData\Local" }
$BinDir = Join-Path $LocalAppData "PokeDeskBuddy\bin"
$StateDir = Join-Path $LocalAppData "poke-deskbuddy"

$SpawnAliases = [ordered]@{
    "spawn-ironman"        = "ironman"
    "spawn-iron-man"       = "ironman"
    "spwan-ironman"        = "ironman"
    "spwan-iron-man"       = "ironman"
    "spawn-captainamerica" = "captainamerica"
    "spawn-captain-america"= "captainamerica"
    "spawn-cap"            = "captainamerica"
    "spwan-captainamerica" = "captainamerica"
    "spwan-captain-america"= "captainamerica"
    "spawn-thor"           = "thor"
    "spwan-thor"           = "thor"
    "spawn-hulk"           = "hulk"
    "spwan-hulk"           = "hulk"
    "spawn-spiderman"      = "spiderman"
    "spawn-spider-man"     = "spiderman"
    "spwan-spiderman"      = "spiderman"
    "spwan-spider-man"     = "spiderman"
    "spawn-blackwidow"     = "blackwidow"
    "spawn-black-widow"    = "blackwidow"
    "spwan-blackwidow"     = "blackwidow"
    "spwan-black-widow"    = "blackwidow"
    "spawn-hawkeye"        = "hawkeye"
    "spawn-hawk-eye"       = "hawkeye"
    "spwan-hawkeye"        = "hawkeye"
    "spawn-doctorstrange"  = "doctorstrange"
    "spawn-doctor-strange" = "doctorstrange"
    "spawn-drstrange"      = "doctorstrange"
    "spawn-dr-strange"     = "doctorstrange"
    "spwan-doctorstrange"  = "doctorstrange"
    "spwan-doctor-strange" = "doctorstrange"
    "spawn-blackpanther"   = "blackpanther"
    "spawn-black-panther"  = "blackpanther"
    "spwan-blackpanther"   = "blackpanther"
    "spwan-black-panther"  = "blackpanther"
    "spawn-scarletwitch"   = "scarletwitch"
    "spawn-scarlet-witch"  = "scarletwitch"
    "spwan-scarletwitch"   = "scarletwitch"
    "spwan-scarlet-witch"  = "scarletwitch"
    "spawn-mario"          = "mario"
    "spwan-mario"          = "mario"
    "spawn-luigi"          = "luigi"
    "spwan-luigi"          = "luigi"
    "spawn-lugie"          = "luigi"
    "spwan-lugie"          = "luigi"
    "spawn-dexter"         = "dexter"
    "spwan-dexter"         = "dexter"
    "spawn-johnnybravo"    = "johnnybravo"
    "spwan-johnnybravo"    = "johnnybravo"
    "spawn-johnny-bravo"   = "johnnybravo"
    "spwan-johnny-bravo"   = "johnnybravo"
    "spawn-jhony-bravo"    = "johnnybravo"
    "spwan-jhony-bravo"    = "johnnybravo"
}

function Write-Log([string]$Message) {
    Write-Host "[PokeDeskBuddy] $Message" -ForegroundColor Cyan
}

function Write-WarnLog([string]$Message) {
    Write-Host "[PokeDeskBuddy] WARNING: $Message" -ForegroundColor Yellow
}

function Fail([string]$Message) {
    Write-Host "[PokeDeskBuddy] ERROR: $Message" -ForegroundColor Red
    exit 1
}

function Show-Usage {
    @"
Usage:
  powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 [OPTIONS]
  install-windows.bat [OPTIONS]

Options:
  -Python <PATH>   Use a specific Python 3.9+ executable.
  -Uninstall       Remove PokeDeskBuddy launchers, PATH entry, win-env\, and logs.
  -Help            Show this help message and exit.

Examples:
  .\install-windows.bat
  powershell -ExecutionPolicy Bypass -File .\install-windows.ps1
  powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 -Python C:\Python312\python.exe
  powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 -Uninstall
"@ | Write-Host
}

function Remove-FromUserPath([string]$TargetDir) {
    $current = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $current) { return }
    $normTarget = $TargetDir.TrimEnd("\").ToLowerInvariant()
    $parts = $current -split ";" | Where-Object {
        $_.Trim() -ne "" -and $_.Trim().TrimEnd("\").ToLowerInvariant() -ne $normTarget
    }
    $newPath = ($parts -join ";")
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
}

function Add-ToUserPath([string]$TargetDir) {
    $current = [Environment]::GetEnvironmentVariable("Path", "User")
    $normTarget = $TargetDir.TrimEnd("\").ToLowerInvariant()
    $parts = @()
    if ($current) {
        $parts = $current -split ";" | Where-Object { $_.Trim() -ne "" }
    }
    $exists = $false
    foreach ($p in $parts) {
        if ($p.Trim().TrimEnd("\").ToLowerInvariant() -eq $normTarget) {
            $exists = $true
            break
        }
    }
    if (-not $exists) {
        $parts += $TargetDir
        [Environment]::SetEnvironmentVariable("Path", ($parts -join ";"), "User")
        Write-Log "Added $TargetDir to your User PATH."
    }
    # Also update current shell session PATH
    $sessionParts = ($env:Path -split ";") | Where-Object { $_.Trim() -ne "" }
    $inSession = $false
    foreach ($p in $sessionParts) {
        if ($p.Trim().TrimEnd("\").ToLowerInvariant() -eq $normTarget) {
            $inSession = $true
            break
        }
    }
    if (-not $inSession) {
        $env:Path = "$TargetDir;$env:Path"
    }
}

function Resolve-Python {
    $candidates = @()
    if ($Python) {
        $candidates += ,@($Python)
    } else {
        $candidates += ,@("py", "-3")
        $candidates += ,@("python")
        $candidates += ,@("python3")
    }

    foreach ($cand in $candidates) {
        $exe = $cand[0]
        $extra = if ($cand.Count -gt 1) { $cand[1..($cand.Count - 1)] } else { @() }
        try {
            $cmdInfo = Get-Command $exe -ErrorAction SilentlyContinue
            if (-not $cmdInfo -and -not (Test-Path $exe)) { continue }
            $resolved = & $exe @extra -c "import sys; assert sys.version_info >= (3, 9); print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $resolved) {
                $pyPath = ($resolved | Select-Object -First 1).Trim()
                if (Test-Path $pyPath) {
                    return $pyPath
                }
            }
        } catch {
            continue
        }
    }

    Fail "Python 3.9+ was not found. Install Python from https://www.python.org/downloads/windows/ (check 'Add python.exe to PATH') or run 'winget install Python.Python.3.12', then re-run this installer."
}

function Erase-OldInstall {
    Write-Log "Cleaning any previous Windows PokeDeskBuddy installation..."

    # Stop any running pet instances via existing venv if present.
    if (Test-Path $VenvPython) {
        try {
            & $VenvPython $MainPy --stop 2>$null | Out-Null
        } catch { }
    }

    # Remove installed command shims directory.
    if (Test-Path $BinDir) {
        Remove-Item -Recurse -Force $BinDir -ErrorAction SilentlyContinue
    }
    $binParent = Split-Path -Parent $BinDir
    if ((Test-Path $binParent) -and ((Get-ChildItem -Force $binParent | Measure-Object).Count -eq 0)) {
        Remove-Item -Force $binParent -ErrorAction SilentlyContinue
    }

    Remove-FromUserPath $BinDir

    # Remove runtime state/PIDs/logs (preserves %APPDATA%\poke-deskbuddy\config.json).
    if (Test-Path $StateDir) {
        Remove-Item -Recurse -Force $StateDir -ErrorAction SilentlyContinue
    }

    # Remove generated Windows venv & launcher.
    foreach ($p in @($VenvDir, $LauncherCmd, (Join-Path $ProjectDir "__pycache__"))) {
        if (Test-Path $p) {
            Remove-Item -Recurse -Force $p -ErrorAction SilentlyContinue
        }
    }

    Write-Log "Clean reset complete."
}

function Install-WindowsVenv([string]$BasePython) {
    Write-Log "Using Python: $BasePython"
    Write-Log "Creating clean virtual environment in $VenvDir..."
    & $BasePython -m venv $VenvDir
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
        Fail "Failed to create virtual environment at $VenvDir."
    }

    Write-Log "Installing Windows dependencies from requirements-windows.txt..."
    & $VenvPython -m pip install --upgrade pip --quiet
    & $VenvPython -m pip install -r $ReqFile
    if ($LASTEXITCODE -ne 0) {
        Fail "pip install failed. Check your internet connection and re-run."
    }

    Write-Log "Verifying Pillow and native Win32 overlay imports..."
    & $VenvPython -c "import ctypes, PIL, win_overlay, activity_monitor; from PIL import Image; print('Windows runtime OK')"
    if ($LASTEXITCODE -ne 0) {
        Fail "Runtime verification failed inside $VenvDir."
    }

    Write-Log "Validating bundled sprite assets..."
    & $VenvPython $MainPy --check-assets
    if ($LASTEXITCODE -ne 0) {
        Fail "Bundled asset check failed. Ensure the assets\ folder is complete."
    }
}

function Write-Launchers {
    Write-Log "Generating Windows launcher and command shims in $BinDir..."
    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

    $pythonForBg = if (Test-Path $VenvPythonW) { $VenvPythonW } else { $VenvPython }

    # Main launcher script supporting silent background launch (pythonw.exe) and foreground --debug / CLI flags.
    $launcherContent = @"
@echo off
setlocal EnableExtensions
set "PROJECT_DIR=$ProjectDir"
set "VENV_PY=$VenvPython"
set "VENV_PYW=$pythonForBg"
set "MAIN_PY=%PROJECT_DIR%\main.py"

set "FOREGROUND=0"
set "ARGS="
:parse_loop
if "%~1"=="" goto done_parse
if /I "%~1"=="--debug" (
    set "FOREGROUND=1"
    shift
    goto parse_loop
)
if /I "%~1"=="--stop" set "FOREGROUND=1"
if /I "%~1"=="--list-pets" set "FOREGROUND=1"
if /I "%~1"=="--check-assets" set "FOREGROUND=1"
if /I "%~1"=="-h" set "FOREGROUND=1"
if /I "%~1"=="--help" set "FOREGROUND=1"
set "ARGS=%ARGS% "%~1""
shift
goto parse_loop

:done_parse
pushd "%PROJECT_DIR%" >nul
if "%FOREGROUND%"=="1" (
    "%VENV_PY%" "%MAIN_PY%" %ARGS%
    set "RC=%ERRORLEVEL%"
    popd >nul
    exit /b %RC%
)
start "" /B "%VENV_PYW%" "%MAIN_PY%" %ARGS%
popd >nul
exit /b 0
"@
    Set-Content -Path $LauncherCmd -Value $launcherContent -Encoding ASCII

    # Create spawn-* / spwan-* shims
    foreach ($alias in $SpawnAliases.Keys) {
        $pet = $SpawnAliases[$alias]
        $shimPath = Join-Path $BinDir "$alias.cmd"
        $shimContent = "@echo off`r`ncall `"$LauncherCmd`" $pet %*`r`n"
        Set-Content -Path $shimPath -Value $shimContent -Encoding ASCII
    }

    # spawn-all / spwan-all
    foreach ($allAlias in @("spawn-all", "spwan-all")) {
        $shimPath = Join-Path $BinDir "$allAlias.cmd"
        $shimContent = "@echo off`r`ncall `"$LauncherCmd`" --all %*`r`n"
        Set-Content -Path $shimPath -Value $shimContent -Encoding ASCII
    }

    # stop-pokemon / stop-all
    $stopPetShim = Join-Path $BinDir "stop-pokemon.cmd"
    Set-Content -Path $stopPetShim -Value "@echo off`r`ncall `"$LauncherCmd`" --stop %*`r`n" -Encoding ASCII

    $stopAllShim = Join-Path $BinDir "stop-all.cmd"
    Set-Content -Path $stopAllShim -Value "@echo off`r`ncall `"$LauncherCmd`" --stop --all %*`r`n" -Encoding ASCII

    Add-ToUserPath $BinDir
}

# --- Main flow ---
if ($Help) {
    Show-Usage
    exit 0
}

if (-not (Test-Path $MainPy)) {
    Fail "main.py not found in $ProjectDir."
}

Erase-OldInstall

if ($Uninstall) {
    Write-Log "PokeDeskBuddy has been completely uninstalled from Windows."
    Write-Log "(Your optional settings file at %APPDATA%\poke-deskbuddy\config.json was preserved.)"
    exit 0
}

$basePy = Resolve-Python
Install-WindowsVenv $basePy
Write-Launchers

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " PokeDeskBuddy for Windows installed successfully!" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Write-Host " Open a NEW PowerShell or Command Prompt window and run:"
Write-Host "   spawn-ironman       spawn-captainamerica spawn-thor"
Write-Host "   spawn-hulk          spawn-spiderman      spawn-mario"
Write-Host "   spawn-all           (launch all 14 buddies at once)"
Write-Host "   stop-pokemon        (stop all running buddies)"
Write-Host ""
Write-Host " Interactive mode:     spawn-mario --interactive"
Write-Host " Foreground debug:     spawn-mario --debug"
Write-Host " Config file path:     %APPDATA%\poke-deskbuddy\config.json"
Write-Host "============================================================" -ForegroundColor Green
