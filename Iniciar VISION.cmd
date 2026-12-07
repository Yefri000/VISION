@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar-vision.ps1"
if errorlevel 1 pause
