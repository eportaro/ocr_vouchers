@echo off
echo [INFO] === FASE 1: INGESTA (Descarga de Correos) ===
rem Ejecuta ingesta y espera a que termine (exit code del container)
docker-compose run --rm mail-ingestion

echo.
echo [INFO] === FASE 2: OCR / AI (Procesamiento con Gemini) ===
rem Ejecuta el script de OCR en un contenedor efimero
docker-compose run --rm mail-ingestion python -m src.process_ocr

echo.
echo [INFO] Ciclo completo finalizado.
rem Validacion finalizada
