# Starts the local backend and frontend, checks both, and prints the URL. No API keys are needed.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$kit = Join-Path $root "ps2-kit"
$front = Join-Path $kit "frontend"
$pidFile = Join-Path $root ".demo_pids.json"

if (-not (Test-Path (Join-Path $front "dist\index.html"))) {
    throw "Frontend is not built. Run .\setup.ps1 first."
}
if (Test-Path $pidFile) { throw "Demo may already be running. Run .\stop_demo.ps1 first." }

# Explicit operating modes. These are the defaults; nothing external is called.
$env:DEMO_MODE = "local"
$env:BUYER_MODE = "simulated"
$env:LLM_PROVIDER = "none"
$env:TRACEWARE_MODE = "local"

$backend = Start-Process -FilePath "python" -ArgumentList @("-m", "uvicorn", "demo_server:app", "--host", "127.0.0.1", "--port", "8000") -WorkingDirectory $kit -PassThru -WindowStyle Hidden
$frontend = Start-Process -FilePath "npm.cmd" -ArgumentList @("run", "preview") -WorkingDirectory $front -PassThru -WindowStyle Hidden
@{ backend = $backend.Id; frontend = $frontend.Id } | ConvertTo-Json | Set-Content -Path $pidFile -Encoding utf8

function Wait-Url($url, $label) {
    for ($i = 0; $i -lt 40; $i++) {
        try { Invoke-RestMethod -Uri $url -TimeoutSec 2 | Out-Null; Write-Host "$label is healthy."; return }
        catch { Start-Sleep -Milliseconds 500 }
    }
    throw "$label did not become healthy. Check the logs with the window hidden: run the backend command by hand from ps2-kit."
}
Wait-Url "http://127.0.0.1:8000/api/health" "Backend"
Wait-Url "http://127.0.0.1:5173/" "Frontend"
Write-Host ""
Write-Host "Open: http://127.0.0.1:5173"
Write-Host "API docs: http://127.0.0.1:8000/docs"
Write-Host "Stop with: .\stop_demo.ps1"
