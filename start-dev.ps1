param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$venvPy = Join-Path $root 'backend\.venv\Scripts\python.exe'

if (-not (Test-Path $venvPy)) {
    throw "Backend virtualenv not found at $venvPy. Run setup first."
}

Write-Host "Starting ChartSight Backend on http://127.0.0.1:$BackendPort ..." -ForegroundColor Cyan
$backendProc = Start-Process -FilePath $venvPy `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort", "--reload" `
    -WorkingDirectory (Join-Path $root 'backend') `
    -PassThru

Write-Host "Starting ChartSight Frontend on http://127.0.0.1:$FrontendPort ..." -ForegroundColor Green
$frontendProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev", "--", "--host", "127.0.0.1", "--port", "$FrontendPort" `
    -WorkingDirectory (Join-Path $root 'frontend') `
    -PassThru

Write-Host "`nChartSight is running! Open http://127.0.0.1:$FrontendPort in your browser." -ForegroundColor Yellow
Write-Host "Press Ctrl+C to stop both servers." -ForegroundColor Gray

try {
    Wait-Process -Id $backendProc.Id, $frontendProc.Id
} finally {
    if ($backendProc -and -not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue }
    if ($frontendProc -and -not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue }
}
