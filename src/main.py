import os
import shutil
import time
import requests
import pathlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote

from . import config, auth, graph_client, oracle_ops

def sync_from_onelake():
    """
    Carga el estado previo desde OneLake (solo delta link).
    Con Oracle, ya no necesitamos cargar tablas Delta.
    """
    src = config.EXTERNAL_LAKEHOUSE_MOUNT
    dst = config.LAKEHOUSE_MOUNT
    
    config.log(f"Cargando estado previo {src} -> {dst} ...")
    
    try:
        # Check if source exists
        if not os.path.exists(src):
             config.log("No se encontró origen OneLake, iniciando en limpio.")
             return

        # Solo copiar el archivo de control (delta link)
        rel_files = os.path.relpath(config.FILES_DIR, config.LAKEHOUSE_MOUNT)
        ext_target_files = os.path.join(src, rel_files)
        
        ext_delta_link = os.path.join(ext_target_files, "_control", "mail_delta_link.txt")
        int_delta_link = config.DELTA_FILE
        
        if os.path.exists(ext_delta_link):
            config.log("Encontrado link delta previo. Copiando archivo de control...")
            os.makedirs(os.path.dirname(int_delta_link), exist_ok=True)
            shutil.copy2(ext_delta_link, int_delta_link)
        else:
            config.log("No se encontró link delta previo. Se iniciará carga completa.")

        config.log("Carga de estado completada.")
        
    except Exception as e:
        config.log(f"Advertencia al cargar estado previo: {e}")

def sync_to_onelake():
    """
    Sincroniza archivos del lakehouse interno al OneLake externo.
    Solo sincroniza archivos (imágenes y control), NO tablas.
    """
    src = config.LAKEHOUSE_MOUNT
    dst = config.EXTERNAL_LAKEHOUSE_MOUNT
    
    config.log(f"Sincronizando archivos {src} -> {dst} ...")
    
    try:
        # Solo sincronizar la carpeta Files (no Tables)
        src_files = os.path.join(src, "Files")
        dst_files = os.path.join(dst, "Files")
        
        if not os.path.exists(src_files):
            config.log("No hay archivos para sincronizar.")
            return
        
        for root, dirs, files in os.walk(src_files):
            # Calculate relative path
            rel_path = os.path.relpath(root, src_files)
            dst_dir = os.path.join(dst_files, rel_path) if rel_path != '.' else dst_files
            
            # Create destination directory if it doesn't exist
            os.makedirs(dst_dir, exist_ok=True)
            
            # Copy files
            for file in files:
                try:
                    src_file = os.path.join(root, file)
                    dst_file = os.path.join(dst_dir, file)
                    
                    # SIEMPRE copiar/sobreescribir si es el archivo de control o si no existe
                    is_control = "_control" in src_file
                    if is_control or not os.path.exists(dst_file):
                        shutil.copy2(src_file, dst_file)
                        if is_control:
                             config.log(f"  [UPDATE] Control File actualizado: {os.path.relpath(dst_file, dst_files)}")
                        else:
                             config.log(f"  Copiado: {os.path.relpath(dst_file, dst_files)}")
                except Exception as e_file:
                    config.log(f"  [ERROR] Fallo al copiar {file}: {e_file}")
                    continue
        
        config.log("Sincronización de archivos completada.")
    except Exception as e:
        config.log(f"Error en sincronización: {e}")

def download_attachment_job(session, row):
    message_id    = row["message_id"]
    attachment_id = row["attachment_id"]
    name          = graph_client.safe_name(row["name"] or "adjunto")
    rcv_iso       = row["receiveddatetime"]  # Oracle devuelve en minúsculas
    retry_count   = int(row.get("retry_count") or 0)

    subdir = graph_client.day_subfolder_for(rcv_iso)
    out_path = os.path.join(subdir, name)
    
    # URL construction
    mid = quote(message_id, safe="")
    aid = quote(attachment_id, safe="")
    url = (f"https://graph.microsoft.com/v1.0/users/{config.MAILBOX_UPN}/messages/"
           f"{mid}/attachments/{aid}/$value")

    now_ts = graph_client.now_local_str()
    
    try:
        ok, file_hash = graph_client.http_stream_to_file(session, url, out_path)
        if ok:
            return {
                "message_id":   message_id,
                "attachment_id":attachment_id,
                "status":       "DOWNLOADED",
                "stored_path":  out_path,
                "file_hash":    file_hash,
                "retry_count":  retry_count,
                "last_error":   None,
                "fec_descarga": now_ts
            }
        else:
            return {
                "message_id":   message_id,
                "attachment_id":attachment_id,
                "status":       "RETRY",
                "stored_path":  None,
                "file_hash":    None,
                "retry_count":  retry_count + 1,
                "last_error":   "descarga fallida",
                "fec_descarga": None
            }
    except requests.HTTPError as e:
        code = getattr(e.response, "status_code", None)
        if code == 404:
            return {
                "message_id":   message_id,
                "attachment_id":attachment_id,
                "status":       "GONE",
                "stored_path":  None,
                "file_hash":    None,
                "retry_count":  retry_count,
                "last_error":   "404 Not Found",
                "fec_descarga": None
            }
        return {
            "message_id":   message_id,
            "attachment_id":attachment_id,
            "status":       "RETRY",
            "stored_path":  None,
            "file_hash":    None,
            "retry_count":  retry_count + 1,
            "last_error":   str(e),
            "fec_descarga": None
        }
    except Exception as e:
        return {
            "message_id":   message_id,
            "attachment_id":attachment_id,
            "status":       "RETRY",
            "stored_path":  None,
            "file_hash":    None,
            "retry_count":  retry_count + 1,
            "last_error":   str(e),
            "fec_descarga": None
        }

def main():
    start_time = time.time()
    config.log("Iniciando proceso de ingesta con Oracle...")
    
    # 0. Load State from OneLake (solo delta link)
    sync_from_onelake()

    # 1. Init Oracle (verificar tablas)
    oracle_ops.init_tables()

    # 2. Authenticate
    session = auth.get_session()

    # 3. Collect from Delta (Graph API)
    mail_rows, manifest_rows, pending_delta_link = graph_client.collect_from_delta(session)
    
    config.log(f"[DEBUG] Delta link recibido: {pending_delta_link[:50] if pending_delta_link else 'None'}...")
    
    # 4. Save Metadata to Oracle
    config.log(f"Guardando metadata: {len(mail_rows)} correos, {len(manifest_rows)} adjuntos.")
    oracle_ops.upsert_mail_metadata(mail_rows)
    oracle_ops.upsert_manifest_metadata(manifest_rows)

    # 4.1 Checkpoint Delta Link IMMEDIATELY
    # CRÍTICO: Siempre guardar el delta link si Microsoft lo devuelve,
    # incluso si no hay correos nuevos. De lo contrario, el token se vuelve "stale"
    # y el sistema no detectará correos que lleguen después.
    if pending_delta_link:
        config.log(f"[DEBUG] Guardando delta link en: {config.DELTA_FILE}")
        graph_client.save_delta_link(pending_delta_link)
        config.log("[DEBUG] Delta link guardado localmente")
        # Sincronizar el archivo de control de inmediato para no perder el avance
        sync_to_onelake() 
        config.log("Delta Link actualizado y sincronizado.")
    else:
        config.log("[WARN] No se recibió delta link de Microsoft Graph API")
    
    # 5. Process Downloads (from Oracle manifest table)
    # Volviendo a procesar TODO (sin limite)
    pending_rows = oracle_ops.get_pending_downloads()
    config.log(f"Procesando descargas pendientes: {len(pending_rows)}")
    
    results = []
    if pending_rows:
        with ThreadPoolExecutor(max_workers=config.MAX_DOWNLOAD_WORKERS) as ex:
            futures = [ex.submit(download_attachment_job, session, r) for r in pending_rows]
            for fut in as_completed(futures):
                results.append(fut.result())
    
    # 6. Update results in Oracle
    if results:
        config.log(f"Actualizando estado de {len(results)} descargas.")
        oracle_ops.update_download_results(results)

    # 7. Final Sync (archivos descargados)
    sync_to_onelake()

    # 9. Cerrar pool de Oracle
    oracle_ops.close_pool()

    elapsed = time.time() - start_time
    config.log(f"Proceso finalizado con éxito.")
    remaining = oracle_ops.count_pending_downloads()
    config.log(f"Resumen: {len(mail_rows)} correos nuevos. Procesados {len(results)} adjuntos.")
    if remaining > 0:
        config.log(f"PENDIENTE: Aún quedan {remaining} adjuntos por descargar. Ejecutar nuevamente.")
    
    config.log(f"Tiempo total: {elapsed:.2f} segundos.")

if __name__ == "__main__":
    main()
