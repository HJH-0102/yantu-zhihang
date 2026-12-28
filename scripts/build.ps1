param(
    [string]$Python = $env:YANTU_PYTHON,
    [switch]$Installer
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Python) { $Python = Join-Path $Root '.venv\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw 'Set -Python to the project virtual-environment interpreter.' }
Write-Host '[1/3] Building local FastAPI backend and initializing demo data'
$SeedData = Join-Path $Root 'apps\desktop\build\seed-data'
if (-not (Test-Path -LiteralPath (Join-Path $SeedData 'yantu.db'))) {
    & $Python (Join-Path $PSScriptRoot 'seed_demo.py') --data-dir $SeedData
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
Push-Location (Join-Path $Root 'apps\backend')
try { & $Python build_backend.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } } finally { Pop-Location }
Write-Host '[2/3] Running desktop production build'
& pnpm.cmd --dir (Join-Path $Root 'apps\desktop') run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$Target = if ($Installer) { 'pack:win' } else { 'pack:dir' }
Write-Host "[3/3] Running electron-builder target: $Target"
& pnpm.cmd --dir (Join-Path $Root 'apps\desktop') exec electron-builder --win $(if ($Installer) {'nsis'} else {'--dir'})
exit $LASTEXITCODE
