# Live benchmark: run the kit's scoring on seeds 0-4, write a results bundle, then verify the newest bundle.
# Usage (from anywhere):  powershell -ExecutionPolicy Bypass -File run_live_benchmark.ps1
$ErrorActionPreference = 'Stop'
$kit = Join-Path $PSScriptRoot 'ps2-kit'
$bench = Join-Path $kit 'bench\live_bench.py'
Push-Location $kit
try {
    Write-Host '=== 1/2  RUN LIVE BENCHMARK ===' -ForegroundColor Cyan
    & python $bench
    if ($LASTEXITCODE -ne 0) { Write-Host "RUN FAILED (exit $LASTEXITCODE)" -ForegroundColor Red; exit $LASTEXITCODE }

    $bundle = Get-ChildItem -Path (Join-Path $kit 'bench\results') -Directory | Sort-Object Name | Select-Object -Last 1
    if (-not $bundle) { Write-Host 'No results bundle found' -ForegroundColor Red; exit 1 }

    Write-Host ''
    Write-Host "=== 2/2  VERIFY NEWEST BUNDLE: $($bundle.Name) ===" -ForegroundColor Cyan
    & python $bench --verify $bundle.FullName
    $verifyExit = $LASTEXITCODE
    if ($verifyExit -eq 0) {
        Write-Host 'RESULT: run and verify both OK' -ForegroundColor Green
    } else {
        Write-Host "RESULT: VERIFY FAILED (exit $verifyExit)" -ForegroundColor Red
    }
    exit $verifyExit
} finally {
    Pop-Location
}
