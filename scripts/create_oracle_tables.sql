-- ============================================================================
-- Script: create_oracle_tables.sql
-- Descripción: Crea las tablas necesarias para el sistema de ingesta de correos
-- Autor: Sistema de Ingesta BPO
-- Fecha: 2026-01-16
-- ============================================================================

-- IMPORTANTE: Este script debe ser ejecutado por un usuario con privilegios
-- CREATE TABLE, CREATE INDEX, CREATE SEQUENCE
-- El usuario USR_POWERBI solo tiene privilegios de INSERT/UPDATE/DELETE

-- ============================================================================
-- TABLA: BPO_MAIL_INBOX_METADATA
-- Descripción: Almacena metadatos de correos electrónicos recibidos
-- ============================================================================

CREATE TABLE BPO_MAIL_INBOX_METADATA (
    MESSAGE_ID VARCHAR2(255) NOT NULL,
    REMITENTE VARCHAR2(500),
    REMITENTE_NOMBRE VARCHAR2(500),
    CC VARCHAR2(4000),
    ASUNTO VARCHAR2(4000),
    FECHA DATE,
    HORA VARCHAR2(8),
    RECEIVED_DATETIME TIMESTAMP,
    ADJUNTOS_COUNT NUMBER(10),
    FEC_INGESTA TIMESTAMP DEFAULT SYSTIMESTAMP,
    CONSTRAINT PK_MAIL_INBOX PRIMARY KEY (MESSAGE_ID)
);

-- Comentarios de columnas
COMMENT ON TABLE BPO_MAIL_INBOX_METADATA IS 'Metadatos de correos electrónicos ingresados desde Outlook';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.MESSAGE_ID IS 'ID único del mensaje de Outlook (Graph API)';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.REMITENTE IS 'Dirección de email del remitente';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.REMITENTE_NOMBRE IS 'Nombre del remitente';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.CC IS 'Lista de destinatarios en copia (separados por ;)';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.ASUNTO IS 'Asunto del correo';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.FECHA IS 'Fecha de recepción (solo fecha)';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.HORA IS 'Hora de recepción (formato HH24:MI:SS)';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.RECEIVED_DATETIME IS 'Timestamp completo de recepción';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.ADJUNTOS_COUNT IS 'Cantidad total de adjuntos en el correo';
COMMENT ON COLUMN BPO_MAIL_INBOX_METADATA.FEC_INGESTA IS 'Timestamp de ingesta en el sistema';

-- Índices para optimización de consultas
CREATE INDEX IDX_MAIL_FECHA ON BPO_MAIL_INBOX_METADATA(FECHA);
CREATE INDEX IDX_MAIL_REMITENTE ON BPO_MAIL_INBOX_METADATA(REMITENTE);
CREATE INDEX IDX_MAIL_FEC_INGESTA ON BPO_MAIL_INBOX_METADATA(FEC_INGESTA);

-- ============================================================================
-- TABLA: BPO_MAIL_ATTACHMENTS_MANIFEST
-- Descripción: Manifiesto de adjuntos descargados con su estado y ubicación
-- ============================================================================

CREATE TABLE BPO_MAIL_ATTACHMENTS_MANIFEST (
    MESSAGE_ID VARCHAR2(255) NOT NULL,
    ATTACHMENT_ID VARCHAR2(255) NOT NULL,
    NAME VARCHAR2(1000),
    CONTENT_TYPE VARCHAR2(200),
    SIZE_BYTES NUMBER(20),
    STATUS VARCHAR2(20) DEFAULT 'PENDING',
    STORED_PATH VARCHAR2(4000),
    FILE_HASH VARCHAR2(64),
    RETRY_COUNT NUMBER(5) DEFAULT 0,
    LAST_ERROR VARCHAR2(4000),
    FEC_INGESTA TIMESTAMP DEFAULT SYSTIMESTAMP,
    FEC_DESCARGA TIMESTAMP,
    RECEIVED_DATETIME TIMESTAMP,
    CONSTRAINT PK_MANIFEST PRIMARY KEY (MESSAGE_ID, ATTACHMENT_ID),
    CONSTRAINT FK_MANIFEST_MAIL FOREIGN KEY (MESSAGE_ID) 
        REFERENCES BPO_MAIL_INBOX_METADATA(MESSAGE_ID) ON DELETE CASCADE,
    CONSTRAINT CHK_STATUS CHECK (STATUS IN ('PENDING', 'DOWNLOADED', 'GONE', 'RETRY'))
);

-- Comentarios de columnas
COMMENT ON TABLE BPO_MAIL_ATTACHMENTS_MANIFEST IS 'Manifiesto de adjuntos de correos con estado de descarga';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.MESSAGE_ID IS 'ID del mensaje padre (FK a BPO_MAIL_INBOX_METADATA)';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.ATTACHMENT_ID IS 'ID único del adjunto (Graph API)';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.NAME IS 'Nombre del archivo adjunto';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.CONTENT_TYPE IS 'MIME type del archivo';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.SIZE_BYTES IS 'Tamaño del archivo en bytes';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.STATUS IS 'Estado: PENDING, DOWNLOADED, GONE, RETRY';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.STORED_PATH IS 'Ruta relativa en Lakehouse donde se almacenó el archivo';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.FILE_HASH IS 'Hash SHA256 del archivo descargado';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.RETRY_COUNT IS 'Número de reintentos de descarga';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.LAST_ERROR IS 'Último error encontrado durante descarga';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.FEC_INGESTA IS 'Timestamp cuando se detectó el adjunto';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.FEC_DESCARGA IS 'Timestamp cuando se descargó exitosamente';
COMMENT ON COLUMN BPO_MAIL_ATTACHMENTS_MANIFEST.RECEIVED_DATETIME IS 'Timestamp de recepción del correo padre';

-- Índices para optimización de consultas
CREATE INDEX IDX_MANIFEST_STATUS ON BPO_MAIL_ATTACHMENTS_MANIFEST(STATUS);
CREATE INDEX IDX_MANIFEST_FEC_INGESTA ON BPO_MAIL_ATTACHMENTS_MANIFEST(FEC_INGESTA);
CREATE INDEX IDX_MANIFEST_MESSAGE_ID ON BPO_MAIL_ATTACHMENTS_MANIFEST(MESSAGE_ID);

-- ============================================================================
-- PERMISOS (Ejecutar como usuario con privilegios DBA)
-- ============================================================================

-- Otorgar permisos al usuario de aplicación
GRANT SELECT, INSERT, UPDATE, DELETE ON BPO_MAIL_INBOX_METADATA TO USR_POWERBI;
GRANT SELECT, INSERT, UPDATE, DELETE ON BPO_MAIL_ATTACHMENTS_MANIFEST TO USR_POWERBI;

-- ============================================================================
-- VERIFICACIÓN
-- ============================================================================

-- Verificar que las tablas se crearon correctamente
SELECT table_name, num_rows, last_analyzed 
FROM user_tables 
WHERE table_name IN ('BPO_MAIL_INBOX_METADATA', 'BPO_MAIL_ATTACHMENTS_MANIFEST');

-- Verificar índices
SELECT index_name, table_name, uniqueness 
FROM user_indexes 
WHERE table_name IN ('BPO_MAIL_INBOX_METADATA', 'BPO_MAIL_ATTACHMENTS_MANIFEST');

-- Verificar constraints
SELECT constraint_name, constraint_type, table_name, status 
FROM user_constraints 
WHERE table_name IN ('BPO_MAIL_INBOX_METADATA', 'BPO_MAIL_ATTACHMENTS_MANIFEST');

-- ============================================================================
-- NOTAS DE USO
-- ============================================================================

/*
INSTRUCCIONES PARA EJECUTAR ESTE SCRIPT:

1. Conectarse como usuario con privilegios CREATE TABLE:
   sqlplus admin/password@HTBBI

2. Ejecutar el script:
   @create_oracle_tables.sql

3. Verificar que las tablas se crearon:
   SELECT * FROM user_tables WHERE table_name LIKE 'BPO_MAIL%';

4. Verificar permisos de USR_POWERBI:
   SELECT * FROM user_tab_privs WHERE grantee = 'USR_POWERBI';

NOTAS IMPORTANTES:
- Las tablas usan VARCHAR2 en lugar de VARCHAR por mejores prácticas Oracle
- FECHA es tipo DATE (solo fecha), RECEIVED_DATETIME es TIMESTAMP (fecha + hora)
- La FK tiene ON DELETE CASCADE para mantener integridad referencial
- Los índices están optimizados para las consultas más comunes:
  * Búsqueda por fecha de correo
  * Búsqueda por remitente
  * Filtrado por status de adjuntos
  * Ordenamiento por fecha de ingesta
*/
