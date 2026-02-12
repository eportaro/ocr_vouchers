@echo off
echo [INFO] Iniciando proceso de OCR / Extraccion con Docker...
docker-compose run --rm mail-ingestion python -m src.process_ocr
echo [INFO] Proceso finalizado.
pause
