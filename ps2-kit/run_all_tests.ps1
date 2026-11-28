# Runs every offline test suite and the public benchmark (seed 0) for the seller in this folder.
# Exit code 0 only if every step passes. Usage (from any directory):
#   powershell -ExecutionPolicy Bypass -File run_all_tests.ps1
#   powershell -ExecutionPolicy Bypass -File run_all_tests.ps1 -ExpectedScore 51.5
param([double]$ExpectedScore = 51.5)

$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
$failed = New-Object System.Collections.Generic.List[string]

# 1. unittest suites: every test_*.py in this folder
Write-Host "== unittest suites"
foreach ($file in Get-ChildItem -Path . -Filter 'test_*.py' | Sort-Object Name) {
    $module = [System.IO.Path]::GetFileNameWithoutExtension($file.Name)
    if ($module -eq 'test_e2e_mock_suite') { continue }   # pytest-style, run in step 1b
    Write-Host "-- $module"
    & python -m unittest $module
    if ($LASTEXITCODE -ne 0) { $failed.Add("unittest $module") }
}
# 1b. end-to-end mock suite (pytest: fixtures and parametrised cases)
Write-Host "-- test_e2e_mock_suite (pytest)"
& python -m pytest -q -p no:cacheprovider test_e2e_mock_suite.py
if ($LASTEXITCODE -ne 0) { $failed.Add("pytest test_e2e_mock_suite") }

# 2. redteam mutation suite: the baseline checks must pass on my_seller.py (no results files are written)
Write-Host "`n== redteam: mutant baseline checks"
$mutantCheck = @'
import sys
sys.path.insert(0, "redteam")
import mutants
base, _, _ = mutants.run_mutants()
bad = sorted(k for k, v in base.items() if v is not True)
print("baseline checks:", len(base), "failing:", bad)
sys.exit(1 if bad else 0)
'@
$mutantCheck | & python -
if ($LASTEXITCODE -ne 0) { $failed.Add("redteam mutant baseline") }

# 3. redteam property suite: every property must pass, except the ones listed as expected failures
Write-Host "`n== redteam: property checks"
$propCheck = @'
import sys
sys.path.insert(0, "redteam")
import props
bad = []
for p in props.PROPS:
    try:
        p()
        print(p.__name__, "PASS")
    except Exception as e:
        print(p.__name__, "FAIL", str(e)[:200].replace("\n", " "))
        if p.__name__ not in props.EXPECTED_FAIL:
            bad.append(p.__name__)
print("unexpected failures:", bad)
sys.exit(1 if bad else 0)
'@
$propCheck | & python -
if ($LASTEXITCODE -ne 0) { $failed.Add("redteam property checks") }

# 4. public benchmark, seed 0, without the baseline run
Write-Host "`n== public benchmark, seed 0"
$out = & python evaluate.py --seller my_seller.py --no-baseline --seed 0
$exit = $LASTEXITCODE
$out | ForEach-Object { Write-Host $_ }
if ($exit -ne 0) { $failed.Add("benchmark exit code $exit") }
if (($out -join "`n") -match 'SCORE\s+([\d.]+)') {
    $score = [double]$Matches[1]
    if ([math]::Abs($score - $ExpectedScore) -gt 0.05) {
        $failed.Add("benchmark SCORE $score, expected $ExpectedScore")
    }
} else {
    $failed.Add("benchmark printed no SCORE line")
}

Write-Host ""
if ($failed.Count -gt 0) {
    Write-Host "FAILED steps:"
    foreach ($f in $failed) { Write-Host "  - $f" }
    exit 1
}
Write-Host "All offline suites and the seed-0 benchmark passed."
exit 0
