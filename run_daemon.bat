@echo off
title BPO Oracle Automation Daemon (Ctrl+C to Stop)

:loop
cls
echo ========================================================
echo [INFO] Iniciando ciclo de ejecucion: %DATE% %TIME%
echo ========================================================

call run_full_cycle.bat

echo.
echo ========================================================
echo [INFO] Ciclo finalizado. Esperando 5 minutos...
echo ========================================================
timeout /t 300 >nul

goto loop
