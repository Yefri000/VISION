# Registra los procesos de VISION como tareas que arrancan con Windows (servidor sin Docker).
# Ejecutar como administrador desde la carpeta raíz de VISION. Requiere backend\.venv y apps\web\dist.
param(
  [string]$Root = (Resolve-Path "$PSScriptRoot\..\..").Path,
  [int]$Port = 443
)
$py = "$Root\backend\.venv\Scripts"
$env = "$Root\backend\.env"
$tasks = @{
  "VISION API"            = "`"$py\uvicorn.exe`" vision.entrypoints.api:app --app-dir `"$Root\backend\src`" --env-file `"$env`" --host 0.0.0.0 --port $Port --ssl-certfile `"$Root\certs\vision-server.crt`" --ssl-keyfile `"$Root\certs\vision-server.key`""
  "VISION Vision"         = "`"$py\vision-worker.exe`""
  "VISION Mantenimiento"  = "`"$py\vision-maintenance.exe`""
}
foreach ($name in $tasks.Keys) {
  $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c $($tasks[$name])" -WorkingDirectory "$Root\backend"
  $trigger = New-ScheduledTaskTrigger -AtStartup
  $settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
  Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -User "SYSTEM" -RunLevel Highest -Force | Out-Null
  Write-Host "Registrada: $name"
}
Write-Host "En backend\.env define VISION_WEB_DIST=$Root\apps\web\dist y VISION_ALLOWED_ORIGINS=[`"https://<nombre-o-IP>`"]"
