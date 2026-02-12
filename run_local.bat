@echo off
REM Script para ejecutar la ingesta de correos LOCALMENTE (Windows)
REM Utiliza el entorno Python configurado en lugar de Docker.
REM Ideal si Docker Desktop no esta corriendo o da errores.

echo [INFO] Iniciando proceso de ingesta en modo LOCAL...
echo [INFO] Asegurate de haber instalado dependencias: pip install -r requirements.txt
echo.

python -m src.main

echo.
echo [INFO] Proceso local finalizado.
pause
