#!/bin/bash
# run_daemon.sh

echo "BPO Oracle Automation Daemon (Ctrl+C to Stop)"

while true; do
    clear
    echo "========================================================"
    echo "[INFO] Iniciando ciclo de ejecucion: $(date)"
    echo "========================================================"

    ./run_full_cycle.sh

    echo ""
    echo "========================================================"
    echo "[INFO] Ciclo finalizado. Esperando 5 minutos..."
    echo "========================================================"
    sleep 300
done
