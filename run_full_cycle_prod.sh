#!/bin/bash
# run_full_cycle_prod.sh
# Ejecuta el ciclo completo usando la imagen cargada y configuración de PROD

# Cargar imagen si no existe (opcional, infra podria hacerlo manual)
# docker load -i bpo_oracle_image.tar

echo "[INFO] === FASE 1: INGESTA (Descarga de Correos) ==="
docker-compose -f docker-compose.prod.yml run --rm mail-ingestion

echo ""
echo "[INFO] === FASE 2: OCR / AI (Procesamiento con Gemini) ==="
docker-compose -f docker-compose.prod.yml run --rm mail-ingestion python -m src.process_ocr

echo ""
echo "[INFO] Ciclo completo finalizado."
