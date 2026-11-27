# Runs the remaining real-stack experiments one after another and writes logs\*.log. Start it in PowerShell from the project folder:
#   powershell -ExecutionPolicy Bypass -File scripts\overnight.ps1
# Needs Docker Desktop running AND the compose database up:  docker compose -f docker-compose.master.yml up -d
# It WIPES telemetry/incident tables of the compose database. Total time is roughly 4 hours; keep the PC awake.
Set-Location (Split-Path $PSScriptRoot -Parent)
New-Item -ItemType Directory -Force logs | Out-Null
$py = ".\venv\Scripts\python"
function Step($name, $cmd) {
  Write-Host "[$(Get-Date -Format 'HH:mm:ss')] START $name"
  cmd /c "$cmd > logs\$name.log 2>&1"
  Write-Host "[$(Get-Date -Format 'HH:mm:ss')] DONE  $name (exit $LASTEXITCODE)"
}
Step "00_docker_ps" "docker compose -f docker-compose.master.yml ps"
if ($LASTEXITCODE -ne 0) { Write-Host "Docker/database not available: start Docker Desktop and run the compose up command first."; exit 1 }
Step "01_live_full"             "$py -m incidentbench.live_main --out frontend\data\run_live.json"
Step "02_stability_v1ok_vs_v4"  "$py -m incidentbench.stability_main --broken v4 --candidate v1ok --repeat 8 --out incidentbench\results\stability_v1ok_v4.json"
Step "03_stability_v2fix_vs_v2" "$py -m incidentbench.stability_main --broken v2 --candidate v2fix --repeat 8 --out incidentbench\results\stability_v2fix_v2.json"
Step "04_benchmark_run3"        "$py -m incidentbench.compose_main --out incidentbench\results\run3"
Write-Host "ALL DONE. You can close this window. Tell Claude: finished."
