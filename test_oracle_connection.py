# -*- coding: utf-8 -*-
"""
Script de prueba simplificado para verificar la conexión a Oracle.
Compatible con consola de Windows.
"""

import os
import sys
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()

# Configurar Oracle Client
ORACLE_TNS_ADMIN = r"C:\ClienteOracle12cx64\product\12.1.0\client_1\Network\Admin"
ORACLE_LIB_DIR = r"C:\ClienteOracle12cx64\product\12.1.0\client_1\BIN"

os.environ["TNS_ADMIN"] = ORACLE_TNS_ADMIN

try:
    import oracledb
    print("[OK] Modulo oracledb importado correctamente")
except ImportError as e:
    print(f"[ERROR] Error importando oracledb: {e}")
    print("  Ejecutar: pip install oracledb")
    sys.exit(1)

# Inicializar Oracle Client
try:
    oracledb.init_oracle_client(lib_dir=ORACLE_LIB_DIR)
    print(f"[OK] Oracle Client inicializado desde: {ORACLE_LIB_DIR}")
except Exception as e:
    if "already been initialized" in str(e):
        print("[OK] Oracle Client ya estaba inicializado")
    else:
        print(f"[ERROR] Error inicializando Oracle Client: {e}")
        sys.exit(1)

# Obtener credenciales
ORACLE_USER = os.getenv("ORACLE_USER", "USR_POWERBI")
ORACLE_PASSWORD = os.getenv("ORACLE_PASSWORD")
ORACLE_DSN = os.getenv("ORACLE_DSN", "HTBBI")

if not ORACLE_PASSWORD:
    print("[ERROR] ORACLE_PASSWORD no esta definido en .env")
    sys.exit(1)

print(f"\nIntentando conectar a Oracle:")
print(f"  Usuario: {ORACLE_USER}")
print(f"  DSN: {ORACLE_DSN}")
print(f"  TNS_ADMIN: {ORACLE_TNS_ADMIN}")

# Intentar conexión
try:
    conn = oracledb.connect(
        user=ORACLE_USER,
        password=ORACLE_PASSWORD,
        dsn=ORACLE_DSN
    )
    print("[OK] Conexion exitosa a Oracle!")
    
    # Verificar tablas
    cursor = conn.cursor()
    
    print("\nVerificando tablas:")
    
    # Verificar tabla de correos
    cursor.execute("""
        SELECT COUNT(*) FROM all_tables 
        WHERE owner = 'DM_COMERCIAL' AND table_name = 'BPO_MAIL_INBOX_METADATA'
    """)
    count = cursor.fetchone()[0]
    if count > 0:
        print("  [OK] Tabla DM_COMERCIAL.BPO_MAIL_INBOX_METADATA existe")
        
        # Contar registros
        cursor.execute("SELECT COUNT(*) FROM DM_COMERCIAL.BPO_MAIL_INBOX_METADATA")
        rows = cursor.fetchone()[0]
        print(f"    Registros: {rows}")
    else:
        print("  [ERROR] Tabla DM_COMERCIAL.BPO_MAIL_INBOX_METADATA NO existe")
        print("    Ejecutar: sqlplus admin/password@HTBBI @scripts/create_oracle_tables.sql")
    
    # Verificar tabla de adjuntos
    cursor.execute("""
        SELECT COUNT(*) FROM all_tables 
        WHERE owner = 'DM_COMERCIAL' AND table_name = 'BPO_MAIL_ATTACHMENTS_MANIFEST'
    """)
    count = cursor.fetchone()[0]
    if count > 0:
        print("  [OK] Tabla DM_COMERCIAL.BPO_MAIL_ATTACHMENTS_MANIFEST existe")
        
        # Contar registros
        cursor.execute("SELECT COUNT(*) FROM DM_COMERCIAL.BPO_MAIL_ATTACHMENTS_MANIFEST")
        rows = cursor.fetchone()[0]
        print(f"    Registros: {rows}")
    else:
        print("  [ERROR] Tabla DM_COMERCIAL.BPO_MAIL_ATTACHMENTS_MANIFEST NO existe")
        print("    Ejecutar: sqlplus admin/password@HTBBI @scripts/create_oracle_tables.sql")
    
    # Verificar permisos
    print("\nVerificando permisos:")
    cursor.execute("""
        SELECT table_name, privilege 
        FROM user_tab_privs 
        WHERE table_name IN ('BPO_MAIL_INBOX_METADATA', 'BPO_MAIL_ATTACHMENTS_MANIFEST')
        ORDER BY table_name, privilege
    """)
    
    perms = cursor.fetchall()
    if perms:
        for table, priv in perms:
            print(f"  [OK] {table}: {priv}")
    else:
        print("  [INFO] No se encontraron permisos explicitos (normal si eres el owner)")
    
    # Cerrar conexión
    cursor.close()
    conn.close()
    
    print("\n" + "="*60)
    print("RESULTADO: Conexion Oracle OK - Sistema listo para usar")
    print("="*60)
    
except oracledb.DatabaseError as e:
    error, = e.args
    print(f"\n[ERROR] Error de base de datos Oracle:")
    print(f"  Codigo: {error.code}")
    print(f"  Mensaje: {error.message}")
    
    if error.code == 1017:
        print("\n  Solucion: Verificar usuario/password en .env")
    elif error.code == 12154:
        print("\n  Solucion: Verificar que HTBBI existe en tnsnames.ora")
        print(f"  Ubicacion: {ORACLE_TNS_ADMIN}\\tnsnames.ora")
    
    sys.exit(1)
    
except Exception as e:
    print(f"\n[ERROR] Error inesperado: {e}")
    sys.exit(1)
