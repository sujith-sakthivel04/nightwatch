<#
.SYNOPSIS
  One-command demo of the NightWatch operator console (SIMULATED runtime).

.DESCRIPTION
  1. checks the Docker engine is running
  2. docker compose -f docker-compose.master.yml up -d   (never `down -v`), waits until Postgres is healthy
  3. checks .env has NW_CONSOLE_TOKEN (and the database passwords); it never prints or generates secrets
  4. finds the newest incident's scope, reuses an operator for that scope or creates one (role 'operator'); safe to run repeatedly
  5. starts the console with --demo-executor, opens http://127.0.0.1:8765, and stops it again on Ctrl+C

  It reads the database through `docker compose exec` as the container's own superuser, only to look up / create the operator row.
  It does not run a benchmark. Do NOT run it while a timing-sensitive benchmark is running on the same database.

.EXAMPLE
  .\scripts\demo.ps1
  .\scripts\demo.ps1 -Port 8766 -NoBrowser
#>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    [switch]$NoBrowser
)

# 'Continue', not 'Stop': Windows PowerShell 5.1 turns any stderr line of a native command (docker) into a terminating error under 'Stop'.
# Every native call below is checked through $LASTEXITCODE instead.
$ErrorActionPreference = 'Continue'
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$Compose = @('compose', '-f', 'docker-compose.master.yml')
$Python = Join-Path $Repo 'venv\Scripts\python.exe'
$Url = "http://127.0.0.1:$Port"

function Fail([string]$msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }
function Step([string]$msg) { Write-Host "==> $msg" -ForegroundColor Cyan }

# ---- 0. prerequisites -------------------------------------------------------------------------------------------------
if (-not (Test-Path $Python)) { Fail "venv python not found at $Python. Create the venv and install the project first (see README, 'Run it')." }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail 'docker is not on PATH. Install Docker Desktop and start it.' }

Step 'Checking the Docker engine'
& docker info *> $null
if ($LASTEXITCODE -ne 0) { Fail 'The Docker engine is not running. Start Docker Desktop, wait until it says "Engine running", then run this script again.' }

# ---- 1. .env (names only; values are never printed) ----------------------------------------------------------------------
$EnvFile = Join-Path $Repo '.env'
if (-not (Test-Path $EnvFile)) { Fail ".env not found. Run: copy .env.example .env   then set POSTGRES_PASSWORD, NW_ROLE_PASSWORD and NW_CONSOLE_TOKEN." }
function Has-EnvKey([string]$name) {
    foreach ($line in Get-Content $EnvFile) {
        if ($line -match "^\s*$name\s*=\s*(\S.*)$" -and $Matches[1].Trim().Trim('"').Trim("'") -ne '') { return $true }
    }
    return $false
}
$missing = @('POSTGRES_PASSWORD', 'NW_ROLE_PASSWORD') | Where-Object { -not (Has-EnvKey $_) }
if ($missing) { Fail ("Missing in .env: " + ($missing -join ', ') + ". Set them (see .env.example) and run again.") }
if (-not (Has-EnvKey 'NW_CONSOLE_TOKEN')) {
    Write-Host 'NW_CONSOLE_TOKEN is not set in .env, so the console would be read-only (approve / execute disabled).' -ForegroundColor Yellow
    Write-Host 'Add one line to .env, with a long random string that you choose yourself (this script will not generate or print one):' -ForegroundColor Yellow
    Write-Host '    NW_CONSOLE_TOKEN=<your own long random string>' -ForegroundColor Yellow
    Write-Host 'Then run .\scripts\demo.ps1 again. You paste the same string into the console page to approve / execute.' -ForegroundColor Yellow
    exit 1
}

# ---- 2. database up (never down -v) ---------------------------------------------------------------------------------
Step 'Starting PostgreSQL: docker compose -f docker-compose.master.yml up -d'
& docker @Compose up -d
if ($LASTEXITCODE -ne 0) { Fail 'docker compose up -d failed (see the output above; a port clash on 5432 is fixed with NW_PG_PORT / NW_DB_PORT in .env).' }

Step 'Waiting for Postgres to be healthy (up to 120 s)'
$cid = (& docker @Compose ps -q postgres).Trim()
if (-not $cid) { Fail 'compose did not report a postgres container.' }
$deadline = (Get-Date).AddSeconds(120)
$health = ''
while ((Get-Date) -lt $deadline) {
    $health = (& docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' $cid).Trim()
    if ($health -eq 'healthy') { break }
    Start-Sleep -Seconds 2
}
if ($health -ne 'healthy') { Fail "Postgres is '$health' after 120 s. Check: docker compose -f docker-compose.master.yml logs postgres" }
Write-Host 'Postgres is healthy.'

# ---- 3. newest incident -> scope -> operator ------------------------------------------------------------------------------
function Run-Sql([string]$query) {
    $out = & docker @Compose exec -T postgres psql -U postgres -d nightwatch -X -A -t -v ON_ERROR_STOP=1 -c $query
    if ($LASTEXITCODE -ne 0) { Fail "SQL failed: $query" }
    return ($out | Out-String).Trim()
}

Step 'Looking for the newest incident'
$scope = Run-Sql 'SELECT scope FROM ctl.incident ORDER BY created DESC LIMIT 1'
if (-not $scope) {
    Write-Host 'There is no incident in ctl.incident yet, so there is nothing for the console to show.' -ForegroundColor Yellow
    Write-Host 'Create one first, for example:  .\venv\Scripts\python.exe -m incidentbench.live_main --out frontend\data\run_live.json' -ForegroundColor Yellow
    Write-Host '(that run wipes and rewrites the incident tables of the compose database). Then run this script again.' -ForegroundColor Yellow
    exit 1
}
if ($scope -notmatch '^[0-9a-fA-F-]{36}$') { Fail "Unexpected scope value from the database: '$scope'" }
Write-Host "Newest incident scope: $scope"

Step "Looking for an operator for that scope"
$op = Run-Sql "SELECT op FROM ctl.principal_scope WHERE scope='$scope' AND role='operator' ORDER BY op LIMIT 1"
if ($op) {
    Write-Host "Reusing operator $op"
} else {
    $op = Run-Sql "INSERT INTO ctl.principal_scope(op,scope,role) VALUES (gen_random_uuid(),'$scope','operator') RETURNING op"
    # psql prints the row plus an 'INSERT 0 1' tag; keep the first line only
    $op = ($op -split "`r?`n")[0].Trim()
    Write-Host "Created operator $op"
}
if ($op -notmatch '^[0-9a-fA-F-]{36}$') { Fail "Unexpected operator value from the database: '$op'" }

# ---- 4. console ---------------------------------------------------------------------------------------------------------
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    Fail "Port $Port is already in use (an earlier console still running?). Stop it, or run with -Port <other>."
}

Step 'Starting the console (SIMULATED runtime: Execute never touches a real cluster)'
$consoleArgs = @('-m', 'nightwatch.console', '--operator', $op, '--scope', $scope, '--port', "$Port", '--demo-executor')
$proc = Start-Process -FilePath $Python -ArgumentList $consoleArgs -WorkingDirectory $Repo -NoNewWindow -PassThru
try {
    $up = $false
    for ($i = 0; $i -lt 60; $i++) {
        if ($proc.HasExited) { Fail "The console exited early (exit code $($proc.ExitCode)). See its output above." }
        try { Invoke-WebRequest -Uri "$Url/api/config" -UseBasicParsing -TimeoutSec 2 *> $null; $up = $true; break } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $up) { Fail "The console did not answer on $Url within 30 s." }

    Write-Host ''
    Write-Host "Console running at $Url   (operator $op)" -ForegroundColor Green
    Write-Host 'Paste the NW_CONSOLE_TOKEN value from .env into the "Operator token" box to approve / execute.'
    Write-Host 'To stop: press Ctrl+C in this window (or run  Stop-Process -Id ' -NoNewline; Write-Host "$($proc.Id)" -NoNewline; Write-Host ' ).'
    if (-not $NoBrowser) { Start-Process $Url }
    Wait-Process -Id $proc.Id
} finally {
    if ($proc -and -not $proc.HasExited) {
        Write-Host 'Stopping the console...'
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    }
}
