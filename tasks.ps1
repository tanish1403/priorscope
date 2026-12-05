# Windows task runner (same tasks as the Makefile).
# Run it through tasks.cmd (or install.cmd / start.cmd): they bypass PowerShell's script-signing rules for this one run.
#   tasks.cmd <task> [args]
# Tasks: install, serve, doctor, backup, restore, sandbox-install, build-ui | developers: dev, test, smoke, license-audit
# After install, the normal way to run Priorscope is simply:  priorscope serve
# Keep this file plain ASCII: Windows PowerShell 5.1 misreads UTF-8 characters in scripts without a byte-order mark.
# A plain param block (no [Parameter] attributes) keeps this a simple script: PowerShell then adds no common parameters, so
# options such as --out or --port reach the program instead of being mistaken for -OutVariable and friends.
param([string]$Task = "help")
$Rest = @($args)

# Native tools (uv, npm, python) print progress on stderr. Windows PowerShell 5.1 turns that into a terminating error under
# "Stop", so we use "Continue" and check every exit code ourselves.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

$IsWin = ($env:OS -eq "Windows_NT")
$BinDir = if ($IsWin) { "Scripts" } else { "bin" }
$Ext = if ($IsWin) { ".exe" } else { "" }
$VenvBin = Join-Path (Join-Path $PSScriptRoot ".venv") $BinDir        # developer environment only (tests, dev server)
$Py = Join-Path $VenvBin ("python" + $Ext)
$Npm = if ($IsWin) { "npm.cmd" } else { "npm" }     # npm.cmd, because npm.ps1 is blocked by strict execution policies
$Yes = $Rest -contains "--yes"
$NoStart = $Rest -contains "--no-start"
$Static = Join-Path (Join-Path (Join-Path (Join-Path $PSScriptRoot "backend") "priorscope") "static") "index.html"

function Run([string]$exe, [string[]]$a) {
  & $exe @a
  if ($LASTEXITCODE -ne 0) { throw "'$exe $($a -join ' ')' failed with exit code $LASTEXITCODE. Read the messages above it." }
}

function Need-Uv {
  if (Get-Command uv -ErrorAction SilentlyContinue) { return }
  Write-Host "uv is not installed. It manages Python and the environment for Priorscope."
  if (-not $Yes) {
    $a = Read-Host "Install uv now with its official installer (https://astral.sh/uv)? [y/N]"
    if ($a -ne "y") { throw "Install uv from https://docs.astral.sh/uv/ and run this again." }
  }
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
  $env:PATH = "$HOME\.local\bin;$HOME\.cargo\bin;$($env:PATH)"
  if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "uv was installed but this window cannot find it yet. Close this window, open a new one, and run install.cmd again."
  }
}

function Add-ToolBinToPath {
  $sep = [System.IO.Path]::PathSeparator
  $env:PATH = (Join-Path $HOME ".local") + [System.IO.Path]::DirectorySeparatorChar + "bin" + $sep + $env:PATH
  if (Get-Command uv -ErrorAction SilentlyContinue) {
    $bin = (& uv tool dir --bin)
    if ($bin) { $env:PATH = "$bin$sep$($env:PATH)" }
  }
}

# The installed command. It lives in uv's tool folder and is normally on PATH after install (in a NEW window).
function Get-Cli {
  $c = Get-Command priorscope -ErrorAction SilentlyContinue
  if ($c) { return $c.Source }
  Add-ToolBinToPath
  $c = Get-Command priorscope -ErrorAction SilentlyContinue
  if ($c) { return $c.Source }
  throw "Priorscope is not installed yet. Run install.cmd first."
}

function Need-Dev {
  if (-not (Test-Path $Py)) {
    Run uv @("venv", "--python", "3.12", ".venv")
    Run uv @("pip", "install", "--python", $Py, "-q", "-e", ".[dev]", "pytest-asyncio")
  }
}

try {
  switch ($Task) {
    "install" {
      Need-Uv
      Write-Host "Installing Priorscope ..."
      if (-not (Test-Path $Static)) {
        if ((Get-Command $Npm -ErrorAction SilentlyContinue) -and (Test-Path (Join-Path "frontend" "package.json"))) {
          Write-Host "Building the web interface (needs Node.js, one time) ..."
          Push-Location frontend
          try { Run $Npm @("ci", "--no-audit", "--no-fund"); Run $Npm @("run", "build") } finally { Pop-Location }
        } else {
          Write-Host "NOTE: the web interface is not built and Node.js was not found."
          Write-Host "      Install Node.js (winget install OpenJS.NodeJS.LTS), open a NEW window, and run install.cmd again."
          Write-Host "      Priorscope still installs; the page will say what is missing."
        }
      }
      & uv tool install --force --python 3.12 .
      if ($LASTEXITCODE -ne 0) { Run uv @("tool", "install", "--force", ".") }
      Add-ToolBinToPath
      & uv tool update-shell
      $Cli = Get-Cli
      if ($env:PRIORSCOPE_ADMIN_USER -and $env:PRIORSCOPE_ADMIN_PASSWORD) {
        & $Cli create-admin --username $env:PRIORSCOPE_ADMIN_USER --password $env:PRIORSCOPE_ADMIN_PASSWORD
      }
      & $Cli doctor
      Write-Host ""
      Write-Host "Installed."
      Write-Host "To start Priorscope at any time, open a NEW terminal window and run:   priorscope serve"
      Write-Host "(or double-click start.cmd in this folder)"
      if (-not $Yes -and -not $NoStart) { & $Cli serve }
    }
    "serve"           { & (Get-Cli) serve @Rest }
    "dev"             { Need-Dev; $env:PYTHONPATH = "backend"; Run $Py @("-m", "priorscope.cli", "serve") }
    "test"            { Need-Dev; $env:PYTHONPATH = "backend"; Run $Py @("-m", "pytest", "-q") }
    "smoke"           { Need-Dev; $env:PYTHONPATH = "backend"; Run $Py @((Join-Path "scripts" "smoke.py")) }
    "doctor"          { & (Get-Cli) doctor }
    "backup"          { & (Get-Cli) backup @Rest }
    "restore"         { & (Get-Cli) restore @Rest }
    "sandbox-install" { & (Get-Cli) sandbox-install }
    "build-ui"        {
      Push-Location frontend
      try { Run $Npm @("ci", "--no-audit", "--no-fund"); Run $Npm @("run", "build") } finally { Pop-Location }
    }
    "license-audit"   { Need-Dev; Run $Py @((Join-Path "scripts" "license_audit.py")) }
    default { Write-Host "Tasks: install, serve, doctor, backup, restore, sandbox-install, build-ui | developers: dev, test, smoke, license-audit" }
  }
} catch {
  Write-Host ""
  Write-Host ("ERROR: " + $_.Exception.Message) -ForegroundColor Red
  exit 1
}
