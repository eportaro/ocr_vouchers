@echo off
REM Script para ejecutar la ingesta de correos manualmente
REM Ejecuta el contenedor, muestra los logs y espera a que termines.

echo [INFO] Iniciando el proceso de ingesta de correos...
echo [INFO] Esto puede tomar mas tiempo la primera vez si necesita construir la imagen.

docker-compose up --build

echo.
echo [INFO] Proceso finalizado. Si vio 'Proceso finalizado con exito' arriba, todo salio bien.
echo [INFO] Presione cualquier tecla para salir...
pause >nul
