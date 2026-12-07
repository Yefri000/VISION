# Inicia VISION en esta PC: API + interfaz (http://localhost:8000), servicio de visión y mantenimiento.
# Uso: doble clic en "Iniciar VISION.cmd", o en PowerShell:  .\iniciar-vision.ps1
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Py = Join-Path $Root "backend\.venv\Scripts"
$Web = Join-Path $Root "apps\web"
$Logs = Join-Path $Root "backend\logs"
$PidFile = Join-Path $Root ".local\vision-procesos.json"
New-Item -ItemType Directory -Force $Logs, (Join-Path $Root ".local") | Out-Null

# 1. PostgreSQL (servicio de Windows instalado con winget).
$pg = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $pg) { throw "No se encontró el servicio de PostgreSQL." }
if ($pg.Status -ne "Running") {
    Write-Host "Iniciando PostgreSQL..."
    Start-Service $pg.Name
}

# 2. Si ya está en marcha, solo abre el navegador.
if (Test-Path $PidFile) {
    $old = Get-Content $PidFile -Raw | ConvertFrom-Json
    $vivos = @($old.PSObject.Properties | Where-Object { Get-Process -Id $_.Value -ErrorAction SilentlyContinue })
    if ($vivos.Count -eq 3) {
        Write-Host "VISION ya está en marcha."
        Start-Process "http://localhost:8000"
        exit 0
    }
    & (Join-Path $Root "detener-vision.ps1") -Silencioso
}

# 3. Interfaz compilada (solo si falta o hay cambios en el código).
$dist = Join-Path $Web "dist\index.html"
$src = Get-ChildItem (Join-Path $Web "src") -Recurse -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not (Test-Path $dist) -or $src.LastWriteTime -gt (Get-Item $dist).LastWriteTime) {
    Write-Host "Compilando la interfaz..."
    Push-Location $Web
    try {
        cmd /c "npx vite build >nul 2>&1"
        if ($LASTEXITCODE -ne 0) { throw "No se pudo compilar la interfaz (npx vite build)." }
    } finally { Pop-Location }
}

# 4. Base de datos al día.
Push-Location (Join-Path $Root "backend")
try {
    # Vía cmd: PowerShell 5.1 trata como error lo que estos programas escriben en stderr.
    cmd /c "`"$Py\alembic.exe`" upgrade head >nul 2>&1"
    if ($LASTEXITCODE -ne 0) { throw "No se pudo actualizar la base de datos (alembic upgrade head)." }
    cmd /c "`"$Py\vision.exe`" seed >nul 2>&1"
    if ($LASTEXITCODE -ne 0) { throw "No se pudo sincronizar el catálogo (vision seed)." }
} finally { Pop-Location }

# 5. Procesos en segundo plano (sin ventanas).
$env:VISION_WEB_DIST = Join-Path $Web "dist"
$env:VISION_ALLOWED_ORIGINS = '["http://localhost:8000","http://127.0.0.1:8000"]'
$backend = Join-Path $Root "backend"
function Start-Vision($nombre, $exe, $argumentos) {
    $opts = @{
        FilePath = $exe; WorkingDirectory = $backend; WindowStyle = "Hidden"; PassThru = $true
        RedirectStandardOutput = (Join-Path $Logs "$nombre.log"); RedirectStandardError = (Join-Path $Logs "$nombre.err.log")
    }
    if ($argumentos) { $opts.ArgumentList = $argumentos }
    $p = Start-Process @opts
    return $p.Id
}
$procesos = [ordered]@{
    api           = Start-Vision "api" "$Py\uvicorn.exe" "vision.entrypoints.api:app --app-dir src --env-file .env --host 127.0.0.1 --port 8000"
    vision        = Start-Vision "vision" "$Py\vision-worker.exe" ""
    mantenimiento = Start-Vision "mantenimiento" "$Py\vision-maintenance.exe" ""
}
$procesos | ConvertTo-Json | Set-Content -Encoding utf8 $PidFile

# 6. Espera a que responda y abre el navegador.
Write-Host "Iniciando VISION..."
for ($i = 0; $i -lt 40; $i++) {
    try {
        if ((Invoke-WebRequest "http://127.0.0.1:8000/api/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) {
            Write-Host "VISION está en marcha: http://localhost:8000"
            Start-Process "http://localhost:8000"
            exit 0
        }
    } catch { Start-Sleep -Milliseconds 500 }
}
Write-Host "La API no respondió. Revisa $Logs\api.err.log"
exit 1
