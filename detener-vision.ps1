# Detiene los procesos de VISION iniciados con iniciar-vision.ps1 (libera también la cámara web).
param([switch]$Silencioso)
$PidFile = Join-Path $PSScriptRoot ".local\vision-procesos.json"
if (-not (Test-Path $PidFile)) {
    if (-not $Silencioso) { Write-Host "VISION no está en marcha." }
    exit 0
}
$procesos = Get-Content $PidFile -Raw | ConvertFrom-Json
foreach ($p in $procesos.PSObject.Properties) {
    $proc = Get-Process -Id $p.Value -ErrorAction SilentlyContinue
    if ($proc) {
        # taskkill /T también cierra los procesos hijos.
        taskkill /PID $p.Value /T /F | Out-Null
        if (-not $Silencioso) { Write-Host "Detenido: $($p.Name)" }
    }
}
Remove-Item $PidFile -Force
if (-not $Silencioso) { Write-Host "VISION se detuvo." }
