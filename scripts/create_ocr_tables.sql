-- =============================================================================
-- Script de Creación de Tablas para OCR y Estructuración de Vouchers
-- Esquema: DM_COMERCIAL
-- Autor: AntiGravity
-- Fecha: 2026-01-16
-- =============================================================================

-- 1. Tabla RAW: Almacena la respuesta cruda del OCR de Gemini
-- Equivalente a: bpo_ocr_raw
CREATE TABLE DM_COMERCIAL.BPO_OCR_RAW (
    ARCHIVO             VARCHAR2(255),    -- Nombre del archivo
    ARCHIVO_BASE        VARCHAR2(255),    -- Nombre base sin extension
    SOURCE_PATH         VARCHAR2(4000),   -- Ruta completa
    TEXTO_OCR           CLOB,             -- Texto completo detectado (puede ser largo)
    
    QA_LEGIBLE          NUMBER(1),        -- 1=True, 0=False
    QA_BORROSO_SCORE    NUMBER(10,5),     -- Score de borrosidad
    QA_COMPLETA         NUMBER(1),        -- 1=True, 0=False
    QA_NOTAS            VARCHAR2(4000),   -- Notas de QA
    
    RUN_ID              VARCHAR2(100),    -- ID de ejecucion
    RUN_TS              TIMESTAMP,        -- Timestamp de ejecucion
    RUN_DATE            DATE,             -- Fecha de ejecucion (para particionamiento logico)
    
    FEC_CREACION        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indices para RAW
CREATE INDEX DM_COMERCIAL.IDX_OCR_RAW_ARCHIVO ON DM_COMERCIAL.BPO_OCR_RAW(ARCHIVO);
CREATE INDEX DM_COMERCIAL.IDX_OCR_RAW_RUNDATE ON DM_COMERCIAL.BPO_OCR_RAW(RUN_DATE);


-- 2. Tabla STRUCTURED: Datos finales estructurados (unidades de negocio)
-- Equivalente a: bpo_vouchers_structured
CREATE TABLE DM_COMERCIAL.BPO_VOUCHERS_STRUCTURED (
    -- Campos de Negocio
    COD_OPERACION           VARCHAR2(100),
    FECHA_TRANSACCION       VARCHAR2(50),     -- String como viene del OCR (YYYY-MM-DD norm)
    HORA_TRANSACCION        VARCHAR2(50),
    MONTO                   VARCHAR2(50),     -- String inicialmente para evitar error de parseo
    BANCO                   VARCHAR2(100),
    CUENTA_DESTINO          VARCHAR2(100),
    RAZON_SOCIAL_DESTINO    VARCHAR2(255),
    IND_LEGIBLE             VARCHAR2(10),     -- 'SI'/'NO'
    CUENTA_DESDE            VARCHAR2(100),
    
    -- Campos de Correo (Join con Metadata)
    REMITENTE_CORREO        VARCHAR2(500),
    CC_CORREO               VARCHAR2(4000),
    ASUNTO_CORREO           VARCHAR2(4000),
    FECHA_CORREO            DATE,
    HORA_CORREO             VARCHAR2(20),
    
    -- Columnas Tecnicas / Trazabilidad
    MERGE_KEY               VARCHAR2(64),     -- Hash SHA256 para duplicados (PK Logica)
    MESSAGE_ID              VARCHAR2(255),
    STORED_PATH             VARCHAR2(4000),
    ARCHIVO                 VARCHAR2(255),
    VOUCHER_INDEX           NUMBER(5),        -- Indice si hay multiples vouchers en una imagen
    
    FEC_PROCESO             TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indices para STRUCTURED
CREATE UNIQUE INDEX DM_COMERCIAL.IDX_STRUCT_MERGEKEY ON DM_COMERCIAL.BPO_VOUCHERS_STRUCTURED(MERGE_KEY);
CREATE INDEX DM_COMERCIAL.IDX_STRUCT_FECHACORREO ON DM_COMERCIAL.BPO_VOUCHERS_STRUCTURED(FECHA_CORREO);
CREATE INDEX DM_COMERCIAL.IDX_STRUCT_MESSAGEID ON DM_COMERCIAL.BPO_VOUCHERS_STRUCTURED(MESSAGE_ID);


-- 3. Actualizacion a Tabla EXISTENTE (Manifest)
-- Para controlar el flujo incremental de AI
-- Ejecutar el ALTER solo si la columna no existe:
BEGIN
    EXECUTE IMMEDIATE 'ALTER TABLE DM_COMERCIAL.BPO_MAIL_ATTACHMENTS_MANIFEST ADD (AI_STATUS VARCHAR2(20) DEFAULT ''PENDING'', AI_PROCESSED_DATE TIMESTAMP)';
EXCEPTION
    WHEN OTHERS THEN
        IF SQLCODE != -1430 THEN RAISE; END IF; -- ORA-01430: column being added already exists in table
END;
/

-- Permisos iniciales (ajustar segun necesidad)
GRANT SELECT, INSERT, UPDATE, DELETE ON DM_COMERCIAL.BPO_OCR_RAW TO USR_POWERBI;
GRANT SELECT, INSERT, UPDATE, DELETE ON DM_COMERCIAL.BPO_VOUCHERS_STRUCTURED TO USR_POWERBI;
