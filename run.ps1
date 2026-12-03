#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$AllowExistingData,
    [switch]$SkipBrowserOpen
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$dataDir = Join-Path $env:LOCALAPPDATA "rent"
$database = Join-Path $dataDir "rent.db"

if (!(Test-Path (Join-Path $backend "uv.lock")) -or
    !(Test-Path (Join-Path $frontend "package-lock.json"))) {
    throw "Run this script from the complete rent project folder. backend/uv.lock or frontend/package-lock.json is missing."
}

if (Test-Path $database) {
    if (!$AllowExistingData) {
        throw @"
An existing local database was found at:
  $database

Starting rent also starts its worker. Before using existing data, back it up and
pre-flight the worker on a copy. Then run this script with -AllowExistingData.
"@
    }

    Write-Warning "The existing database will be opened and the worker will start."
    $confirmation = Read-Host "After backing up and pre-flighting this database, type START to continue"
    if ($confirmation -cne "START") {
        throw "Startup cancelled. No rent processes were started."
    }
}

function Test-TcpPort {
    param([int]$Port)

    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $client.Connect("127.0.0.1", $Port)
        return $true
    }
    catch [System.Net.Sockets.SocketException] {
        return $false
    }
    finally {
        $client.Dispose()
    }
}

foreach ($port in @(8000, 5173)) {
    if (Test-TcpPort -Port $port) {
        throw "Port $port is already in use. Close the other app using it, then run this script again."
    }
}

function Invoke-Native {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    & $Path @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "'$Path' failed with exit code $LASTEXITCODE."
    }
}

function Refresh-Path {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $parts = @($machinePath, $userPath, $env:Path) | Where-Object { $_ }
    $env:Path = $parts -join ";"
}

$wingetCommand = Get-Command winget -CommandType Application -ErrorAction SilentlyContinue
if (!$wingetCommand) {
    throw @"
Windows Package Manager (winget) is required to install Python and Node.js.
Install or update "App Installer" from the Microsoft Store, close this window,
open PowerShell again, and rerun .\run.ps1.
"@
}

$pythonLauncher = Get-Command py -CommandType Application -ErrorAction SilentlyContinue
$python312Available = $false
if ($pythonLauncher) {
    & $pythonLauncher.Source -3.12 --version *> $null
    $python312Available = ($LASTEXITCODE -eq 0)
}

if (!$python312Available) {
    Write-Host "Installing Python 3.12..."
    Invoke-Native -Path $wingetCommand.Source -Arguments @(
        "install", "--exact", "--id", "Python.Python.3.12",
        "--accept-source-agreements", "--accept-package-agreements", "--silent"
    )
    Refresh-Path
    $pythonLauncher = Get-Command py -CommandType Application -ErrorAction SilentlyContinue
    if (!$pythonLauncher) {
        throw "Python was installed but the 'py' launcher is not on PATH. Restart PowerShell and run this script again."
    }
}

& $pythonLauncher.Source -3.12 --version
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.12 is not available. Install it with winget, restart PowerShell, and try again."
}

$nodeCommand = Get-Command node -CommandType Application -ErrorAction SilentlyContinue
$npmCommand = Get-Command npm -CommandType Application -ErrorAction SilentlyContinue
if (!$nodeCommand -or !$npmCommand) {
    Write-Host "Installing Node.js LTS..."
    Invoke-Native -Path $wingetCommand.Source -Arguments @(
        "install", "--exact", "--id", "OpenJS.NodeJS.LTS",
        "--accept-source-agreements", "--accept-package-agreements", "--silent"
    )
    Refresh-Path
    $nodeCommand = Get-Command node -CommandType Application -ErrorAction SilentlyContinue
    $npmCommand = Get-Command npm -CommandType Application -ErrorAction SilentlyContinue
}

if (!$nodeCommand -or !$npmCommand) {
    throw "Node.js or npm is not available on PATH. Restart PowerShell and run this script again."
}

$nodeVersion = (& $nodeCommand.Source --version).Trim()
if ($LASTEXITCODE -ne 0) {
    throw "Could not read the Node.js version."
}
$nodeMajor = [int]($nodeVersion.TrimStart("v").Split(".")[0])
if ($nodeMajor -lt 20) {
    throw "Node.js 20 or newer is required. Upgrade Node.js LTS, then rerun this script."
}

$uvCommand = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue
if ($uvCommand) {
    $uvExe = $uvCommand.Source
}
else {
    Write-Host "Installing uv..."
    Invoke-Native -Path $pythonLauncher.Source -Arguments @(
        "-3.12", "-m", "pip", "install", "--user", "--upgrade", "uv"
    )
    $userBase = (& $pythonLauncher.Source -3.12 -m site --user-base).Trim()
    if ($LASTEXITCODE -ne 0) {
        throw "Could not locate Python's user install directory."
    }
    $uvExe = Join-Path (Join-Path $userBase "Python312\Scripts") "uv.exe"
    if (!(Test-Path $uvExe)) {
        throw "uv was installed but its executable was not found at $uvExe."
    }
    $uvDirectory = Split-Path -Parent $uvExe
    $env:Path = "$uvDirectory;$env:Path"
}

Write-Host "Installing backend dependencies..."
Push-Location $backend
try {
    Invoke-Native -Path $uvExe -Arguments @("sync", "--frozen", "--no-dev")
    Invoke-Native -Path $uvExe -Arguments @("run", "--no-sync", "playwright", "install", "chromium")
}
finally {
    Pop-Location
}

Write-Host "Installing dashboard dependencies..."
Push-Location $frontend
try {
    Invoke-Native -Path $npmCommand.Source -Arguments @("ci", "--no-audit", "--no-fund")
}
finally {
    Pop-Location
}

New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
$env:RENT_MODE = "local"
$env:RENT_DATA_DIR = $dataDir

$powerShell = Get-Command powershell.exe -CommandType Application -ErrorAction SilentlyContinue
if (!$powerShell) {
    throw "Windows PowerShell was not found."
}

Write-Host "Starting rent in local mode..."
$backendWindow = Start-Process -FilePath $powerShell.Source `
    -WorkingDirectory $backend `
    -ArgumentList @("-NoExit", "-Command", "uv run --no-sync rent serve") `
    -PassThru
$frontendWindow = Start-Process -FilePath $powerShell.Source `
    -WorkingDirectory $frontend `
    -ArgumentList @("-NoExit", "-Command", "npm run dev -- --host localhost --strictPort") `
    -PassThru

function Wait-ForUrl {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 90
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $lastError = "No response yet."
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 5
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400) {
                return $true
            }
            $lastError = "HTTP status $($response.StatusCode)."
        }
        catch {
            $lastError = $_.Exception.Message
        }
        Start-Sleep -Seconds 2
    }

    Write-Warning "Timed out waiting for $Url. Last response: $lastError"
    return $false
}

if (!(Wait-ForUrl -Url "http://127.0.0.1:8000/api/health")) {
    throw "The API did not become ready. Check the backend window. It remains open for its error output."
}
if (!(Wait-ForUrl -Url "http://localhost:5173")) {
    throw "The dashboard did not become ready. Check the dashboard window. It remains open for its error output."
}

Write-Host ""
Write-Host "Rent is running locally at http://localhost:5173"
Write-Host "Local data and database: $dataDir"
Write-Host "Close each rent PowerShell window or press Ctrl+C in it to stop that process."
if (!$SkipBrowserOpen) {
    Start-Process "http://localhost:5173"
}
