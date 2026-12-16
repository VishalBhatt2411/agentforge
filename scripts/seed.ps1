<#
.SYNOPSIS
  Migrate the dev database, sync the template registry and (optionally) create the demo tenant.
  Requires the dev database (scripts/dev-db.ps1) and the venv (scripts/setup.ps1).
.PARAMETER Demo  Also create the "Demo Partners" organization with one user per role (local dev auth only).
#>
param([switch]$Demo)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$py = Join-Path $env:LOCALAPPDATA 'agentforge\venv\Scripts\python.exe'
$admin = "postgresql://postgres@127.0.0.1:5544/postgres"

# Create the dev database and the two least-privilege LOGIN roles on first run (idempotent).
$psql = Get-ChildItem "C:\Program Files\PostgreSQL" -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1
if ($psql) {
  $ps = Join-Path $psql.FullName 'bin\psql.exe'
  $exists = & $ps -d $admin -tAc "SELECT 1 FROM pg_database WHERE datname='agentforge'"
  if (-not $exists) { & $ps -d $admin -c "CREATE DATABASE agentforge" | Out-Null }
}
Push-Location "$repo\apps\api"
try {
  $args = @('scripts/seed.py'); if ($Demo) { $args += '--demo' }
  $env:ENVIRONMENT = 'local'
  $prev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'   # alembic logs INFO to stderr
  & $py @args
  $code = $LASTEXITCODE; $ErrorActionPreference = $prev
  if ($code -ne 0) { throw "seed failed (exit $code)" }
  if ($psql) {
    $dev = "postgresql://postgres@127.0.0.1:5544/agentforge"
    & $ps -d $dev -c "ALTER ROLE agentforge_app LOGIN PASSWORD 'agentforge_app'" | Out-Null
    & $ps -d $dev -c "ALTER ROLE agentforge_worker LOGIN PASSWORD 'agentforge_worker'" | Out-Null
  }
} finally { Pop-Location }
