<#
.SYNOPSIS
  One-time developer setup (Windows PowerShell): Python venv OUTSIDE OneDrive + API dependencies, web dependencies.
  Idempotent. Does not start any services (see scripts/dev-db.ps1 and docs/PROGRESS.md).
.PARAMETER SkipWeb  Do not install the web app's dependencies.
#>
param([switch]$SkipWeb)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$root = Join-Path $env:LOCALAPPDATA 'agentforge'
$venv = Join-Path $root 'venv'
New-Item -ItemType Directory -Force $root | Out-Null

if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
  Write-Host "Creating venv at $venv"
  if (Get-Command uv -ErrorAction SilentlyContinue) { uv venv $venv --python 3.14 } else { python -m venv $venv }
}
$py = Join-Path $venv 'Scripts\python.exe'
Write-Host 'Installing API (editable, with dev tools)'
if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install --python $py -e "$repo\apps\api[dev]" } else { & $py -m pip install -e "$repo\apps\api[dev]" }

if (-not $SkipWeb -and (Test-Path "$repo\apps\web\package.json")) {
  # node_modules and .next live outside OneDrive; the repo folder gets junctions to them.
  foreach ($name in 'node_modules', '.next') {
    $target = Join-Path $root ("web_" + $name.TrimStart('.'))
    $link = Join-Path "$repo\apps\web" $name
    New-Item -ItemType Directory -Force $target | Out-Null
    if (-not (Test-Path $link)) { New-Item -ItemType Junction -Path $link -Target $target | Out-Null }
  }
  Push-Location "$repo\apps\web"
  try { npm ci } finally { Pop-Location }
}
Write-Host "Done. Venv: $venv   Next: scripts/dev-db.ps1, then scripts/seed.ps1"
