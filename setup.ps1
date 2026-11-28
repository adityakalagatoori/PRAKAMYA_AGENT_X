# One-time setup for the local seller-intelligence demo. No API keys are needed.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$kit = Join-Path $root "ps2-kit"
$front = Join-Path $kit "frontend"

function Need($cmd, $hint) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd not found. $hint" }
}

Write-Host "Checking tools..."
Need "python" "Install Python 3.9+ from python.org and tick 'Add to PATH'."
Need "node" "Install Node.js LTS from nodejs.org."
Need "npm" "npm ships with Node.js; reinstall Node.js."
python --version
node --version

Write-Host "Checking data files..."
foreach ($f in @("store.csv", "policy.json", "harness.py", "evaluate.py", "my_seller.py", "demo_server.py", "demo_scenarios.py", "demo_buyers.py")) {
    if (-not (Test-Path (Join-Path $kit $f))) { throw "Missing $f in ps2-kit. Restore it from the starter kit or the snapshot." }
}

Write-Host "Installing Python dependencies..."
cmd /c "python -m pip install -q -r `"$(Join-Path $kit 'requirements.txt')`" 2>&1"
if ($LASTEXITCODE -ne 0) { throw "pip install failed (exit $LASTEXITCODE)." }

Write-Host "Installing frontend dependencies..."
Push-Location $front
try {
    # npm writes warnings to stderr; run it through cmd and check the exit code instead.
    cmd /c "npm install --no-audit --no-fund 2>&1"
    if ($LASTEXITCODE -ne 0) { throw "npm install failed (exit $LASTEXITCODE)." }
    Write-Host "Building frontend..."
    cmd /c "npm run build 2>&1"
    if ($LASTEXITCODE -ne 0) { throw "frontend build failed (exit $LASTEXITCODE)." }
} finally { Pop-Location }

Write-Host "Setup complete. Start the demo with: .\run_demo.ps1"
