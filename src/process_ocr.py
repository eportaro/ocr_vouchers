
import os
import time
import uuid
import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

from src import config, oracle_ops, gemini_client

def get_run_info():
    tz = ZoneInfo(config.TZ_IANA)
    now = datetime.now(tz)
    run_id = f"{now:%Y%m%d}-{uuid.uuid4().hex[:8]}"
    return run_id, now

def generate_merge_key(message_id, archivo, idx):
    raw = f"{message_id or ''}|{archivo}|{idx}"
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()

def process_single_item(item, run_id, run_ts):
    """
    Procesa un item (imagen) individual:
    1. Lee metadata del correo
    2. Envia a Gemini
    3. Prepara datos RAW y STRUCTURED
    4. Guarda en Oracle
    """
    msg_id = item["message_id"]
    att_id = item["attachment_id"]
    path   = item["stored_path"]
    name   = item["name"]
    
    # Validar path (Docker vs Local paths might differ if mapping changes)
    real_path = path
    if not os.path.exists(real_path):
        # 1. Fallback: Check External Lakehouse Mount (Docker Host Volume)
        # Si STORED_PATH apunta a /app/lakehouse_local (epimero) pero existe en /lakehouse/default (persistente)
        if config.LAKEHOUSE_MOUNT in real_path and config.EXTERNAL_LAKEHOUSE_MOUNT:
             alt_path = real_path.replace(config.LAKEHOUSE_MOUNT, config.EXTERNAL_LAKEHOUSE_MOUNT)
             if os.path.exists(alt_path):
                 config.log(f"[INFO] Archivo encontrado en fallback: {alt_path}")
                 real_path = alt_path

        # 2. Fallback: Intento heuristico si sigue sin existir
        if not os.path.exists(real_path):
             if not os.path.isabs(real_path):
                 real_path = os.path.join(config.LAKEHOUSE_MOUNT, "Files", "pruebas_adjuntos_test", real_path)
             
             # Check again
             if not os.path.exists(real_path):
                 config.log(f"[WARN] Archivo no encontrado en origen ni fallback: {path}")
                 return False

    # 1. Metadata Correo (para enriquecer)
    mail_meta = oracle_ops.get_mail_metadata(msg_id)
    
    # 1.1 Proactive Filtering
    # User requested to process ALL images regardless of size.
    # We will rely on Gemini to determine if it's a voucher or not.
    is_valid_file = True
    filter_reason = None
    
    # if f_size < 10 * 1024: (Removed per user request)
    pass
        
    payloads = []
    
    # 2. Gemini Analysis (Only if valid file)
    if is_valid_file:
        payloads = gemini_client.analyze_image(real_path)
        if not payloads:
            config.log(f"[INFO] Gemini no devolvio resultados para {name} (No es voucher)")
            # No retornamos False, seguimos para registrar que se proceso pero no es voucher
    
    # 3. Prepare Data
    
    # 3. Prepare Data
    
    # Analyze payloads to determine valid vouchers
    struct_entries = []
    has_any_valid_voucher = False
    
    if is_valid_file and payloads:
        for idx, p in enumerate(payloads, start=1):
            # Check validity per payload: Needs Monto AND (Fecha OR Hora)
            # Ignore if explicit error
            if "qa_error" in (p.get("qa_notas") or ""):
                is_valid_p = False
            else:
                is_valid_p = bool(p.get("monto") and (p.get("fecha_transaccion") or p.get("hora_transaccion")))
            
            p_es_voucher = 'S' if is_valid_p else 'N'
            if is_valid_p: has_any_valid_voucher = True

            # Merge Key logic
            m_key = generate_merge_key(msg_id, name, idx)
            
            entry = {
                "cod_operacion": p.get("cod_operacion"),
                "fecha_transaccion": p.get("fecha_transaccion"),
                "hora_transaccion": p.get("hora_transaccion"),
                "monto": p.get("monto"),
                "banco": p.get("banco"),
                "cuenta_destino": p.get("cuenta_destino"),
                "razon_social_destino": p.get("razon_social_destino"),
                "ind_legible": p.get("ind_legible"),
                "cuenta_desde": p.get("cuenta_desde"),
                
                # Enriquecimiento
                "remitente_correo": mail_meta.get("remitente"),
                "cc_correo": mail_meta.get("cc"),
                "asunto_correo": mail_meta.get("asunto"),
                "fecha_correo": mail_meta.get("fecha"),
                "hora_correo": mail_meta.get("hora"),
                
                # Tecnico
                "merge_key": m_key,
                "message_id": msg_id,
                "stored_path": path,
                "archivo": name,
                "voucher_index": idx,
                "es_voucher": p_es_voucher
            }
            struct_entries.append(entry)

    # Determine Image-Level ES_VOUCHER
    image_es_voucher = 'S' if has_any_valid_voucher else 'N'
    
    # RAW Data
    if payloads:
        primary = payloads[0]
        raw_text = primary.get("texto_ocr")
    else:
        primary = {}
        raw_text = filter_reason if filter_reason else "(No voucher detected by AI)"

    raw_entry = {
        "archivo": name,
        "archivo_base": os.path.splitext(name)[0],
        "source_path": path,
        "texto_ocr": raw_text,
        "qa_legible": 1 if primary.get("qa_legible") else 0,
        "qa_borroso_score": primary.get("qa_borroso_score"),
        "qa_completa": 1 if primary.get("qa_completa") else 0,
        "qa_notas": primary.get("qa_notas") or filter_reason,
        "run_id": run_id,
        "run_ts": run_ts,
        "run_date": run_ts,
        "es_voucher": image_es_voucher
    }
        
    # 4. Save to Oracle
    oracle_ops.save_ocr_results(raw_entry, struct_entries, {"message_id": msg_id, "attachment_id": att_id})
    
    # 5. Update Mail Metadata Counter
    # Actualizamos el conteo usando la funcion que consulta la tabla STRUCTURED
    if image_es_voucher == 'S':
        oracle_ops.update_mail_voucher_count(msg_id)
    
    return True

def run_ocr_process():
    config.log("Iniciando proceso OCR / Extraccion de Vouchers...")
    
    # Check tables
    # Oracle init_tables check verified Manifest/Metadata, verify new ones?
    # Assuming DDL run by user.
    
    # 1. Get Pending
    # "si el ultimo delta me trajo 10 adjuntos, solo se debe procesar esos 10"
    # Esto se cumple porque filtramos por (AI_STATUS IS NULL OR PENDING)
    pending = oracle_ops.get_images_for_ocr(limit=1000) # Batch size configurable
    config.log(f"Imagenes pendientes de OCR: {len(pending)}")
    
    if not pending:
        config.log("Nada pendiente. Fin.")
        return
        
    run_id, run_ts = get_run_info()
    processed_count = 0
    
    # 2. Process Parallel
    with ThreadPoolExecutor(max_workers=config.MAX_DOWNLOAD_WORKERS) as ex:
        futures = {ex.submit(process_single_item, item, run_id, run_ts): item for item in pending}
        
        for fut in as_completed(futures):
            item = futures[fut]
            try:
                ok = fut.result()
                if ok: processed_count += 1
            except Exception as e:
                config.log(f"Error procesando OCR para {item['name']}: {e}")

    oracle_ops.close_pool()
    config.log(f"Proceso OCR finalizado. Procesados: {processed_count}/{len(pending)}")

if __name__ == "__main__":
    run_ocr_process()
