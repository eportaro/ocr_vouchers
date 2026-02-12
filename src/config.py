import os
from dotenv import load_dotenv

# Load .env from project root
load_dotenv()

# --- Zona horaria ---
TZ_IANA = "America/Lima"
TZ_WINDOWS = "SA Pacific Standard Time"

# --- Credentials ---
TENANT_ID = os.getenv("TENANT_ID")
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")

# --- Mailbox ---
MAILBOX_UPN = os.getenv("MAILBOX_UPN")

# --- Lakehouse Paths ---
# In Docker, this is mapped to /lakehouse/default
# Switching to internal path for logic verification due to Docker/OneLake mount issues
LAKEHOUSE_MOUNT = "/app/lakehouse_local"
EXTERNAL_LAKEHOUSE_MOUNT = "/lakehouse/default"

# Files: Where attachments go
# User requested "pruebas_adjuntos" as the target folder (plus _test)
FILES_DIR = f"{LAKEHOUSE_MOUNT}/Files/pruebas_adjuntos_test"

# Control: Where delta link goes (usually inside the files dir or specialized control dir)
CONTROL_DIR = f"{FILES_DIR}/_control"
DELTA_FILE = f"{CONTROL_DIR}/mail_delta_link.txt"

# Tables: Where Delta Tables go
# Standard Lakehouse structure: Tables/TableName
TABLE_MAIL_PATH = f"{LAKEHOUSE_MOUNT}/Tables/bpo_mail_inbox_metadata_test"
TABLE_MANIFEST_PATH = f"{LAKEHOUSE_MOUNT}/Tables/bpo_mail_attachments_manifest_test"

# --- Settings ---
ALLOWED_EXT = {"jpg", "jpeg", "png"}
PRIME_ONLY = os.getenv("PRIME_ONLY", "True").lower() == "true"
MAX_DOWNLOAD_WORKERS = 8
CHUNK_MB = 4
VERBOSE = True  # Enable for local debugging

# --- Oracle Configuration ---
ORACLE_USER = os.getenv("ORACLE_USER", "USR_POWERBI")
ORACLE_PASSWORD = os.getenv("ORACLE_PASSWORD")
ORACLE_DSN = os.getenv("ORACLE_DSN", "HTBBI")

# Oracle Client Configuration (Auto-detect OS)
if os.name == 'nt':  # Windows
    ORACLE_LIB_DIR = r"C:\ClienteOracle12cx64\product\12.1.0\client_1\BIN"
    ORACLE_TNS_ADMIN = r"C:\ClienteOracle12cx64\product\12.1.0\client_1\Network\Admin"
    # In Windows, we use the DSN from .env (usually the TNS alias "HTBBI")
else:  # Linux / Docker
    # In Linux (Docker), we use Thin Mode which doesn't need lib_dir
    ORACLE_LIB_DIR = None
    ORACLE_TNS_ADMIN = None
    
    # CRITICAL: In Docker we don't have tnsnames.ora, so we MUST use Easy Connect string
    # Format: host:port/service_name
    # Extracted from tnsnames.ora: HOST=htbbi.hermes.com.pe, PORT=1521, SERVICE_NAME=HTBBI
    ORACLE_DSN = "htbbi.hermes.com.pe:1521/HTBBI"

# Oracle Table Names (con schema owner)
# Oracle Table Names (con schema owner)
ORACLE_TABLE_MAIL = "DM_COMERCIAL.BPO_MAIL_INBOX_METADATA"
ORACLE_TABLE_MANIFEST = "DM_COMERCIAL.BPO_MAIL_ATTACHMENTS_MANIFEST"
ORACLE_TABLE_OCR_RAW = "DM_COMERCIAL.BPO_OCR_RAW"
ORACLE_TABLE_STRUCTURED = "DM_COMERCIAL.BPO_VOUCHERS_STRUCTURED"

# --- Gemini Configuration ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL_FAST = "gemini-2.0-flash"  # As requested/updated in snippet
GEMINI_MODEL_ROBUST = "gemini-2.0-flash" # Fallback/Alternative

def log(msg: str):
    if VERBOSE:
        print(f"[LOG] {msg}")
