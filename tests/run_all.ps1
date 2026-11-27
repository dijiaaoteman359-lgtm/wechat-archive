$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = Join-Path $root '.venv-build\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }
$logDir = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$env:PYTHONPATH = $root
$env:QT_QPA_PLATFORM = 'offscreen'
Set-Location -LiteralPath $root

$tests = Get-ChildItem -LiteralPath $PSScriptRoot -Filter '_test_*.py' -File | Sort-Object Name
$failed = @()
$passed = 0
foreach ($test in $tests) {
    $log = Join-Path $logDir ($test.BaseName + '.log')
    Write-Host ("RUN  {0}" -f $test.Name)
    & $python $test.FullName *> $log
    if ($LASTEXITCODE -eq 0) {
        $passed++
        Write-Host (" OK  {0}" -f $test.Name)
    } else {
        $failed += $test.Name
        Write-Host ("FAIL {0} (exit {1})" -f $test.Name, $LASTEXITCODE)
    }
}

Write-Host ("`nTOTAL={0} PASS={1} FAIL={2}" -f $tests.Count, $passed, $failed.Count)
if ($failed.Count -gt 0) {
    Write-Host ("FAILED: {0}" -f ($failed -join ', '))
    exit 1
}
exit 0
