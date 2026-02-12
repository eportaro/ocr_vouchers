import oracledb
import os
from typing import List, Dict, Optional
from . import config

# Global connection pool
_pool = None

def init_oracle_client():
    """
    Inicializa el cliente Oracle.
    En Windows (Thick Mode) requiere lib_dir.
    En Linux/Docker (Thin Mode) no hace falta inicializar si no se usa lib_dir.
    """
    try:
        if config.ORACLE_LIB_DIR:
            os.environ["TNS_ADMIN"] = config.ORACLE_TNS_ADMIN
            oracledb.init_oracle_client(lib_dir=config.ORACLE_LIB_DIR)
            config.log(f"Oracle Client (Thick) inicializado desde {config.ORACLE_LIB_DIR}")
        else:
            config.log("Iniciando Oracle en modo Thin (sin Instant Client externo)")
    except Exception as e:
        # Si ya está inicializado, ignorar el error
        if "already been initialized" not in str(e):
            raise

def get_connection_pool():
    """
    Crea o retorna el pool de conexiones Oracle existente.
    El pool mejora el performance reutilizando conexiones.
    """
    global _pool
    
    if _pool is None:
        init_oracle_client()
        
        config.log(f"Creando pool de conexiones a Oracle DSN: {config.ORACLE_DSN}")
        _pool = oracledb.create_pool(
            user=config.ORACLE_USER,
            password=config.ORACLE_PASSWORD,
            dsn=config.ORACLE_DSN,
            min=2,
            max=10,
            increment=1,
            getmode=oracledb.POOL_GETMODE_WAIT
        )
        config.log("Pool de conexiones Oracle creado exitosamente")
    
    return _pool

def get_connection():
    """
    Obtiene una conexión del pool.
    Usar con context manager: with get_connection() as conn:
    """
    pool = get_connection_pool()
    return pool.acquire()

def close_pool():
    """
    Cierra el pool de conexiones.
    Llamar al finalizar la aplicación.
    """
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
        config.log("Pool de conexiones Oracle cerrado")

def init_tables():
    """
    Verifica que las tablas existan en Oracle.
    NOTA: Este método NO crea las tablas, solo verifica.
    Las tablas deben ser creadas previamente con create_oracle_tables.sql
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        
        # Verificar tabla de correos (buscar en all_tables con owner DM_COMERCIAL)
        cursor.execute("""
            SELECT COUNT(*) FROM all_tables 
            WHERE owner = 'DM_COMERCIAL' AND table_name = 'BPO_MAIL_INBOX_METADATA'
        """)
        
        if cursor.fetchone()[0] == 0:
            raise RuntimeError(
                f"Tabla DM_COMERCIAL.BPO_MAIL_INBOX_METADATA no existe. "
                "Ejecutar scripts/create_oracle_tables.sql primero."
            )
        
        # Verificar tabla de adjuntos
        cursor.execute("""
            SELECT COUNT(*) FROM all_tables 
            WHERE owner = 'DM_COMERCIAL' AND table_name = 'BPO_MAIL_ATTACHMENTS_MANIFEST'
        """)
        
        if cursor.fetchone()[0] == 0:
            raise RuntimeError(
                f"Tabla DM_COMERCIAL.BPO_MAIL_ATTACHMENTS_MANIFEST no existe. "
                "Ejecutar scripts/create_oracle_tables.sql primero."
            )
        
        config.log("Tablas Oracle verificadas correctamente")

def upsert_mail_metadata(mail_rows: List[Dict]):
    """
    Inserta metadatos de correos en Oracle.
    Usa MERGE para evitar duplicados (upsert).
    
    Args:
        mail_rows: Lista de diccionarios con datos de correos
    """
    if not mail_rows:
        return
    
    config.log(f"Insertando {len(mail_rows)} correos en Oracle...")
    
    merge_sql = f"""
        MERGE INTO {config.ORACLE_TABLE_MAIL} t
        USING (
            SELECT 
                :1 as MESSAGE_ID,
                :2 as REMITENTE,
                :3 as REMITENTE_NOMBRE,
                :4 as CC,
                :5 as ASUNTO,
                TO_DATE(:6, 'YYYY-MM-DD') as FECHA,
                :7 as HORA,
                TO_TIMESTAMP(:8, 'YYYY-MM-DD"T"HH24:MI:SS.FF3"Z"') as RECEIVED_DATETIME,
                :9 as ADJUNTOS_COUNT,
                TO_TIMESTAMP(:10, 'YYYY-MM-DD HH24:MI:SS') as FEC_INGESTA
            FROM dual
        ) s
        ON (t.MESSAGE_ID = s.MESSAGE_ID)
        WHEN NOT MATCHED THEN
            INSERT (
                MESSAGE_ID, REMITENTE, REMITENTE_NOMBRE, CC, ASUNTO,
                FECHA, HORA, RECEIVED_DATETIME, ADJUNTOS_COUNT, FEC_INGESTA
            )
            VALUES (
                s.MESSAGE_ID, s.REMITENTE, s.REMITENTE_NOMBRE, s.CC, s.ASUNTO,
                s.FECHA, s.HORA, s.RECEIVED_DATETIME, s.ADJUNTOS_COUNT, s.FEC_INGESTA
            )
    """
    
    with get_connection() as conn:
        cursor = conn.cursor()
        
        inserted = 0
        for row in mail_rows:
            try:
                cursor.execute(merge_sql, [
                    row.get("message_id"),
                    row.get("remitente"),
                    row.get("remitente_nombre"),
                    row.get("cc"),
                    row.get("asunto"),
                    row.get("fecha"),
                    row.get("hora"),
                    row.get("receivedDateTime"),
                    row.get("adjuntos_count"),
                    row.get("fec_ingesta")
                ])
                inserted += cursor.rowcount
            except oracledb.DatabaseError as e:
                error, = e.args
                config.log(f"Error insertando correo {row.get('message_id')}: {error.message}")
                # Continuar con el siguiente registro
        
        conn.commit()
        config.log(f"Correos procesados: {inserted} insertados/actualizados de {len(mail_rows)}")

def upsert_manifest_metadata(manifest_rows: List[Dict]):
    """
    Inserta metadatos de adjuntos en Oracle.
    Usa MERGE para evitar duplicados (upsert).
    
    Args:
        manifest_rows: Lista de diccionarios con datos de adjuntos
    """
    if not manifest_rows:
        return
    
    config.log(f"Insertando {len(manifest_rows)} adjuntos en Oracle...")
    
    merge_sql = f"""
        MERGE INTO {config.ORACLE_TABLE_MANIFEST} t
        USING (
            SELECT 
                :1 as MESSAGE_ID,
                :2 as ATTACHMENT_ID,
                :3 as NAME,
                :4 as CONTENT_TYPE,
                :5 as SIZE_BYTES,
                :6 as STATUS,
                :7 as STORED_PATH,
                :8 as FILE_HASH,
                :9 as RETRY_COUNT,
                :10 as LAST_ERROR,
                TO_TIMESTAMP(:11, 'YYYY-MM-DD HH24:MI:SS') as FEC_INGESTA,
                CAST(NULL AS TIMESTAMP) as FEC_DESCARGA,
                TO_TIMESTAMP(:12, 'YYYY-MM-DD"T"HH24:MI:SS.FF3"Z"') as RECEIVED_DATETIME
            FROM dual
        ) s
        ON (t.MESSAGE_ID = s.MESSAGE_ID AND t.ATTACHMENT_ID = s.ATTACHMENT_ID)
        WHEN NOT MATCHED THEN
            INSERT (
                MESSAGE_ID, ATTACHMENT_ID, NAME, CONTENT_TYPE, SIZE_BYTES,
                STATUS, STORED_PATH, FILE_HASH, RETRY_COUNT, LAST_ERROR,
                FEC_INGESTA, FEC_DESCARGA, RECEIVED_DATETIME
            )
            VALUES (
                s.MESSAGE_ID, s.ATTACHMENT_ID, s.NAME, s.CONTENT_TYPE, s.SIZE_BYTES,
                s.STATUS, s.STORED_PATH, s.FILE_HASH, s.RETRY_COUNT, s.LAST_ERROR,
                s.FEC_INGESTA, s.FEC_DESCARGA, s.RECEIVED_DATETIME
            )
    """
    
    with get_connection() as conn:
        cursor = conn.cursor()
        
        inserted = 0
        batch_size = 50
        
        for idx, row in enumerate(manifest_rows, 1):
            try:
                cursor.execute(merge_sql, [
                    row.get("message_id"),
                    row.get("attachment_id"),
                    row.get("name"),
                    row.get("contentType"),
                    row.get("size"),
                    row.get("status"),
                    row.get("stored_path"),
                    row.get("file_hash"),
                    row.get("retry_count"),
                    row.get("last_error"),
                    row.get("fec_ingesta"),
                    row.get("receivedDateTime")
                ])
                inserted += cursor.rowcount
                
                # Commit intermedio cada batch_size registros
                if idx % batch_size == 0:
                    conn.commit()
                    config.log(f"  Progreso: {idx}/{len(manifest_rows)} adjuntos procesados...")
                    
            except oracledb.DatabaseError as e:
                error, = e.args
                config.log(f"Error insertando adjunto {row.get('attachment_id')}: {error.message}")
                # Continuar con el siguiente registro
        
        conn.commit()  # Commit final
        config.log(f"Adjuntos procesados: {inserted} insertados/actualizados de {len(manifest_rows)}")

def get_pending_downloads(limit: int = 100) -> List[Dict]:
    """
    Obtiene la lista de adjuntos pendientes de descarga.
    
    Args:
        limit: Número máximo de registros a retornar
        
    Returns:
        Lista de diccionarios con datos de adjuntos pendientes
    """
    query = f"""
        SELECT 
            MESSAGE_ID,
            ATTACHMENT_ID,
            NAME,
            CONTENT_TYPE,
            SIZE_BYTES as "size",
            STATUS,
            STORED_PATH,
            FILE_HASH,
            RETRY_COUNT,
            LAST_ERROR,
            TO_CHAR(FEC_INGESTA, 'YYYY-MM-DD HH24:MI:SS') as FEC_INGESTA,
            TO_CHAR(FEC_DESCARGA, 'YYYY-MM-DD HH24:MI:SS') as FEC_DESCARGA,
            TO_CHAR(RECEIVED_DATETIME, 'YYYY-MM-DD"T"HH24:MI:SS.FF3"Z"') as receivedDateTime
        FROM {config.ORACLE_TABLE_MANIFEST}
        WHERE STATUS = 'PENDING'
        ORDER BY FEC_INGESTA
        FETCH FIRST :1 ROWS ONLY
    """
    
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(query, [limit])
        except oracledb.DatabaseError as e:
            error, = e.args
            # Fallback para versiones antiguas de Oracle que no soportan FETCH FIRST
            if "SQL command not properly ended" in error.message or error.code == 933:
                 config.log("Fallback: Usando ROWNUM en lugar de FETCH FIRST")
                 query = query.replace("FETCH FIRST :1 ROWS ONLY", "")
                 query = f"SELECT * FROM ({query}) WHERE ROWNUM <= :1"
                 cursor.execute(query, [limit])
            else:
                config.log(f"CRITICAL ERROR executing query in get_pending_downloads:")
                config.log(f"Query: {query}")
                raise RuntimeError(f"Oracle Query Error: {error.message}")
            
        columns = [col[0].lower() for col in cursor.description]
        results = []
        
        for row in cursor:
            results.append(dict(zip(columns, row)))
        
        config.log(f"Adjuntos pendientes encontrados: {len(results)}")
        return results

def count_pending_downloads() -> int:
    """Cuenta cuántos adjuntos quedan pendientes en total."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM {config.ORACLE_TABLE_MANIFEST} WHERE STATUS = 'PENDING'")
        return cursor.fetchone()[0]

def update_download_results(results: List[Dict]):
    """
    Actualiza el estado de los adjuntos descargados.
    
    Args:
        results: Lista de diccionarios con resultados de descarga
    """
    if not results:
        return
    
    config.log(f"Actualizando estado de {len(results)} descargas en Oracle...")
    
    update_sql = f"""
        UPDATE {config.ORACLE_TABLE_MANIFEST}
        SET 
            STATUS = :1,
            STORED_PATH = :2,
            FILE_HASH = :3,
            RETRY_COUNT = :4,
            LAST_ERROR = :5,
            FEC_DESCARGA = TO_TIMESTAMP(:6, 'YYYY-MM-DD HH24:MI:SS')
        WHERE MESSAGE_ID = :7 AND ATTACHMENT_ID = :8
    """
    
    with get_connection() as conn:
        cursor = conn.cursor()
        
        updated = 0
        for result in results:
            try:
                cursor.execute(update_sql, [
                    result.get("status"),
                    result.get("stored_path"),
                    result.get("file_hash"),
                    result.get("retry_count"),
                    result.get("last_error"),
                    result.get("fec_descarga"),
                    result.get("message_id"),
                    result.get("attachment_id")
                ])
                updated += cursor.rowcount
            except oracledb.DatabaseError as e:
                error, = e.args
                config.log(f"Error actualizando adjunto {result.get('attachment_id')}: {error.message}")
                # Continuar con el siguiente registro
        
        conn.commit()
        config.log(f"✅ Actualización completada: {updated} registros actualizados de {len(results)}")


# --- OCR / Extraction Methods ---

def get_images_for_ocr(limit: int = 100) -> List[Dict]:
    """
    Obtiene imagenes DESCARGADAS que aun no han sido procesadas por AI.
    Criterio: STATUS = 'DOWNLOADED' AND (AI_STATUS IS NULL OR AI_STATUS = 'PENDING')
    """
    query = f"""
        SELECT 
            MESSAGE_ID,
            ATTACHMENT_ID,
            NAME,
            STORED_PATH,
            STATUS
        FROM {config.ORACLE_TABLE_MANIFEST}
        WHERE STATUS = 'DOWNLOADED'
          AND (AI_STATUS IS NULL OR AI_STATUS = 'PENDING')
        ORDER BY RECEIVED_DATETIME DESC
        FETCH FIRST :1 ROWS ONLY
    """
    
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(query, [limit])
        except oracledb.DatabaseError as e:
            # Fallback (old Oracle)
            if "SQL command not properly ended" in str(e) or e.args[0].code == 933:
                 query = query.replace("FETCH FIRST :1 ROWS ONLY", "")
                 query = f"SELECT * FROM ({query}) WHERE ROWNUM <= :1"
                 cursor.execute(query, [limit])
            else:
                raise
        
        columns = [col[0].lower() for col in cursor.description]
        results = []
        for row in cursor:
            results.append(dict(zip(columns, row)))
            
        return results

def save_ocr_results(raw_data: Dict, structured_data: List[Dict], manifest_key: Dict):
    """
    Guarda los resultados del OCR en RAW y STRUCTURED en una sola transaccion.
    Tambien actualiza el AI_STATUS en el MANIFEST.
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        # 1. Insert RAW
        # raw_data es un dict con los campos de BPO_OCR_RAW
        cols = [
            "ARCHIVO", "ARCHIVO_BASE", "SOURCE_PATH", 
            "QA_LEGIBLE", "QA_BORROSO_SCORE", "QA_COMPLETA", "QA_NOTAS",
            "RUN_ID", "RUN_TS", "RUN_DATE", "ES_VOUCHER",
            "TEXTO_OCR" # CLOB must be at the end to avoid ORA-24816
        ]
        # Asegurar orden
        vals = [raw_data.get(c.lower()) for c in cols]
        
        sql_raw = f"""
            INSERT INTO {config.ORACLE_TABLE_OCR_RAW} 
            ({', '.join(cols)}) 
            VALUES ({', '.join([':' + str(i+1) for i in range(len(cols))])})
        """
        cursor.execute(sql_raw, vals)
        
        # 2. Insert STRUCTURED (Loop)
        if structured_data:
            s_cols = [
                "COD_OPERACION", "FECHA_TRANSACCION", "HORA_TRANSACCION", "MONTO",
                "BANCO", "CUENTA_DESTINO", "RAZON_SOCIAL_DESTINO", "IND_LEGIBLE", "CUENTA_DESDE",
                "REMITENTE_CORREO", "CC_CORREO", "ASUNTO_CORREO", "FECHA_CORREO", "HORA_CORREO",
                "MERGE_KEY", "MESSAGE_ID", "STORED_PATH", "ARCHIVO", "VOUCHER_INDEX", "ES_VOUCHER"
            ]
            
            sql_struct = f"""
                INSERT INTO {config.ORACLE_TABLE_STRUCTURED}
                ({', '.join(s_cols)})
                VALUES ({', '.join([':' + str(i+1) for i in range(len(s_cols))])})
            """
            
            # Batch insert
            batch_vals = []
            for item in structured_data:
                batch_vals.append([item.get(c.lower()) for c in s_cols])
            
            if batch_vals:
                cursor.executemany(sql_struct, batch_vals)
        
        # 3. Update Manifest
        sql_update = f"""
            UPDATE {config.ORACLE_TABLE_MANIFEST}
            SET AI_STATUS = 'PROCESSED', AI_PROCESSED_DATE = CURRENT_TIMESTAMP
            WHERE MESSAGE_ID = :1 AND ATTACHMENT_ID = :2
        """
        cursor.execute(sql_update, [manifest_key['message_id'], manifest_key['attachment_id']])
        
        conn.commit()
        
    except Exception as e:
        conn.rollback()
        config.log(f"Error saving OCR results for {manifest_key}: {e}")
        # Marcar error en manifest?
        try:
             cursor.execute(f"UPDATE {config.ORACLE_TABLE_MANIFEST} SET AI_STATUS = 'ERROR' WHERE MESSAGE_ID=:1 AND ATTACHMENT_ID=:2",
                            [manifest_key['message_id'], manifest_key['attachment_id']])
             conn.commit()
        except:
            pass
        raise e
    finally:
        cursor.close()
        # Connection returns to pool via context manager in caller? 
        # No, here we got it manually from pool.
        conn.close()

def get_mail_metadata(message_id: str) -> Dict:
    """Helper para obtener info del correo (remitente, asunto) para enriquecer structured."""
    query = f"""
        SELECT REMITENTE, CC, ASUNTO, FECHA, HORA 
        FROM {config.ORACLE_TABLE_MAIL}
        WHERE MESSAGE_ID = :1
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, [message_id])
        row = cursor.fetchone()
        if row:
            columns = [col[0].lower() for col in cursor.description]
            result = dict(zip(columns, row))
            config.log(f"[DEBUG] Mail metadata encontrada para {message_id[:20]}...: remitente={result.get('remitente')}")
            return result
        else:
            config.log(f"[WARN] Mail metadata NO encontrada para message_id: {message_id[:50]}...")
        return {}

def update_mail_voucher_count(message_id: str):
    """
    Actualiza el conteo de vouchers reales en BPO_MAIL_INBOX_METADATA.
    Se basa en la cantidad de registros en BPO_VOUCHERS_STRUCTURED para este mensaje.
    """
    sql = f"""
        UPDATE {config.ORACLE_TABLE_MAIL} M
        SET VOUCHERS_REALES_COUNT = (
            SELECT COUNT(*) 
            FROM {config.ORACLE_TABLE_STRUCTURED} S 
            WHERE S.MESSAGE_ID = M.MESSAGE_ID
              AND S.ES_VOUCHER = 'S'
        )
        WHERE M.MESSAGE_ID = :1
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, [message_id])
            conn.commit()
            # config.log(f"Contador de vouchers actualizado para msg {message_id[:10]}")
        except Exception as e:
            config.log(f"Error actualizando voucher count: {e}") 

