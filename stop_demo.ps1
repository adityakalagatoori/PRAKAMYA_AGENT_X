# Stops the backend and frontend started by run_demo.ps1.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$pidFile = Join-Path $root ".demo_pids.json"
if (-not (Test-Path $pidFile)) { Write-Host "No running demo recorded."; exit 0 }
$pids = Get-Content $pidFile -Raw | ConvertFrom-Json
foreach ($id in @($pids.backend, $pids.frontend)) {
    # /T stops child processes too (npm starts a Node server as its child).
    $p = Get-Process -Id $id -ErrorAction SilentlyContinue
    if ($p) { cmd /c "taskkill /PID $id /T /F >nul 2>&1"; Write-Host "Stopped process tree $id" }
}
Remove-Item $pidFile -Force
Write-Host "Demo stopped."

# Safety net: free the demo ports even if the recorded process has already exited.
foreach ($port in @(8000, 5173)) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        cmd /c "taskkill /PID $($_.OwningProcess) /T /F >nul 2>&1"
        Write-Host "Freed port $port (process $($_.OwningProcess))"
    }
}
