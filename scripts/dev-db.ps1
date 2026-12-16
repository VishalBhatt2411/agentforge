<#
.SYNOPSIS
  Start (creating on first run) a private, throw-away PostgreSQL 16 cluster for AgentForge development and tests.
  No Docker needed. Never touches any other PostgreSQL server on the machine.
.PARAMETER Port   TCP port for the private cluster (default 5544).
.PARAMETER Stop   Stop the cluster instead of starting it.
#>
param([int]$Port = 5544, [switch]$Stop)
$ErrorActionPreference = 'Stop'

$pgBin = $env:AGENTFORGE_PG_BIN
if (-not $pgBin) {
  $cand = Get-ChildItem "C:\Program Files\PostgreSQL" -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1
  if ($cand) { $pgBin = Join-Path $cand.FullName 'bin' }
}
if (-not $pgBin -or -not (Test-Path (Join-Path $pgBin 'pg_ctl.exe'))) { throw "PostgreSQL binaries not found. Set AGENTFORGE_PG_BIN." }

$root = Join-Path $env:LOCALAPPDATA 'agentforge'
$data = Join-Path $root 'pgdata'
New-Item -ItemType Directory -Force $root | Out-Null

if ($Stop) { & (Join-Path $pgBin 'pg_ctl.exe') -D $data stop -m fast; exit 0 }

if (-not (Test-Path (Join-Path $data 'PG_VERSION'))) {
  Write-Host "Initialising private cluster in $data"
  & (Join-Path $pgBin 'initdb.exe') -D $data -U postgres --auth=trust --encoding=UTF8 --locale=C | Out-Null
}
$status = & (Join-Path $pgBin 'pg_ctl.exe') -D $data status 2>&1
if ($status -notmatch 'server is running') {
  # Start detached with redirected handles: pg_ctl's child would otherwise inherit this console and block callers.
  Start-Process -FilePath (Join-Path $pgBin 'pg_ctl.exe') -WindowStyle Hidden `
    -ArgumentList @('-D', "`"$data`"", '-o', "`"-p $Port -c listen_addresses=127.0.0.1`"", '-l', "`"$(Join-Path $root 'pg.log')`"", '-w', 'start') `
    -RedirectStandardOutput (Join-Path $root 'pg_ctl.out') -RedirectStandardError (Join-Path $root 'pg_ctl.err')
  for ($i = 0; $i -lt 30; $i++) {
    & (Join-Path $pgBin 'pg_isready.exe') -h 127.0.0.1 -p $Port | Out-Null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Milliseconds 500
  }
}
Write-Host "Private PostgreSQL ready: postgresql://postgres@127.0.0.1:$Port/postgres  (trust auth, localhost only)"
