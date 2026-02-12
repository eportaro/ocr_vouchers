#!/bin/bash
# run_full_cycle.sh

echo "[INFO] === FASE 1: INGESTA (Descarga de Correos) ==="
# Usamos run --rm para evitar bloqueos, igual que en Windows
docker-compose run --rm mail-ingestion

echo ""
echo "[INFO] === FASE 2: OCR / AI (Procesamiento con Gemini) ==="
docker-compose run --rm mail-ingestion python -m src.process_ocr

echo ""
echo "[INFO] Ciclo completo finalizado."
