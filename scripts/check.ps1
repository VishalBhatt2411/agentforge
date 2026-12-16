<#
.SYNOPSIS
  The pre-commit gate: ruff + mypy --strict + pytest (api) and lint + typecheck + test + build (web).
  Requires the dev database (scripts/dev-db.ps1). Exits non-zero on the first failure.
.PARAMETER ApiOnly / WebOnly  Restrict to one side.
#>
param([switch]$ApiOnly, [switch]$WebOnly)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$bin = Join-Path $env:LOCALAPPDATA 'agentforge\venv\Scripts'

function Step($name, [scriptblock]$cmd) {
  Write-Host "`n== $name" -ForegroundColor Cyan
  & $cmd
  if ($LASTEXITCODE -ne 0) { throw "$name failed (exit $LASTEXITCODE)" }
}

if (-not $WebOnly) {
  Push-Location "$repo\apps\api"
  try {
    Step 'ruff check'  { & "$bin\ruff.exe" check src tests scripts }
    Step 'ruff format' { & "$bin\ruff.exe" format --check src tests scripts }
    Step 'mypy --strict' { & "$bin\mypy.exe" src/agentforge }
    Step 'pytest' { & "$bin\python.exe" -m pytest tests -q -p no:cacheprovider }
  } finally { Pop-Location }
}
if (-not $ApiOnly -and (Test-Path "$repo\apps\web\package.json")) {
  Push-Location "$repo\apps\web"
  try {
    Step 'web lint'      { npm run lint }
    Step 'web typecheck' { npm run typecheck }
    Step 'web test'      { npm test }
    Step 'web build'     { npm run build }
  } finally { Pop-Location }
}
Write-Host "`nAll checks passed." -ForegroundColor Green
