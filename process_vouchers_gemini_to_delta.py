import os, uuid, json, re, time, base64, hashlib
from datetime import datetime, date
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

import google.generativeai as genai
from deltalake import DeltaTable, write_deltalake
import pyarrow as pa
import pandas as pd

# ===================== CONFIG =======================

TZ = ZoneInfo("America/Lima")
TODAY = date.today()

LAKEHOUSE_ROOT = r"C:\Users\eportaro\OneLake - Microsoft\automatizacion_ia\bpo_project.Lakehouse"

INPUT_DIR = os.path.join(
    LAKEHOUSE_ROOT,
    "Files",
    "pruebas_adjuntos",
    f"{TODAY:%Y}",
    f"{TODAY:%m}",
    f"{TODAY:%d}"
)

RAW_TABLE_PATH = os.path.join(
    LAKEHOUSE_ROOT, "Tables", "bpo_ocr_raw_ext"
)

STRUCTURED_TABLE_PATH = os.path.join(
    LAKEHOUSE_ROOT, "Tables", "bpo_vouchers_structured_ext"
)

GEMINI_API_KEY = "AIzaSyBV8aPUdFp_luPBMWBerHugj3mrVKU0hAM"

MAX_CONCURRENCY = 6
DAILY_MAX_UNITS = 5000

EXT_IMG = (".jpg",".jpeg",".png",".bmp",".webp",".tif",".tiff")

# ===================== GEMINI =======================

genai.configure(api_key=GEMINI_API_KEY)

MODEL_FAST   = "gemini-2.5-flash"
MODEL_ROBUST = "gemini-2.5-pro"

PROMPT = """
Eres un servicio de análisis de vouchers bancarios.

Una imagen puede contener UNO o VARIOS vouchers.

Debes devolver SOLO JSON válido.

Reglas:

Si hay 1 voucher → devuelve un objeto JSON
Si hay varios → devuelve una LISTA de objetos

Cada objeto debe tener EXACTAMENTE estas claves:

"texto_ocr"
"qa_legible"
"qa_borroso_score"
"qa_completa"
"qa_notas"
"cod_operacion"
"fecha_transaccion"
"hora_transaccion"
"monto"
"banco"
"cuenta_destino"
"razon_social_destino"
"ind_legible"
"cuenta_desde"

No inventes valores que no estén visibles.
Fechas YYYY-MM-DD | Horas HH:MM | Montos 2 decimales.
"""

DEFAULT_PAYLOAD = {
    "texto_ocr":"",
    "qa_legible":False,
    "qa_borroso_score":0.0,
    "qa_completa":False,
    "qa_notas":"ok",
    "cod_operacion":"",
    "fecha_transaccion":"",
    "hora_transaccion":"",
    "monto":"",
    "banco":"",
    "cuenta_destino":"",
    "razon_social_destino":"",
    "ind_legible":"NO",
    "cuenta_desde":""
}


def detect_mime(path:str):
    ext = os.path.splitext(path)[1].lower()
    return {
        ".jpg":"image/jpeg",".jpeg":"image/jpeg",
        ".png":"image/png",".webp":"image/webp",
        ".bmp":"image/bmp",".tif":"image/tiff",".tiff":"image/tiff"
    }.get(ext,"application/octet-stream")


def parse_json_safe(txt:str):
    txt = (txt or "").strip().replace("```json","").replace("```","")
    try:
        return json.loads(txt)
    except:
        m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", txt)
        if m:
            try:
                return json.loads(m.group(0))
            except:
                return None
    return None


def normalize_money(v):
    s = str(v or "").replace(",",".")
    m = re.findall(r"\d+(?:\.\d{1,2})?", s)
    return f"{float(m[0]):.2f}" if m else ""


def normalize_payload(d:dict):
    out = dict(DEFAULT_PAYLOAD)
    out.update({k:d.get(k) for k in out})

    out["monto"] = normalize_money(out["monto"])

    cond = bool(out["monto"]) and (out["fecha_transaccion"] or out["hora_transaccion"])
    out["ind_legible"] = "SI" if cond else "NO"
    out["qa_legible"]  = (out["ind_legible"]=="SI")

    return out


def normalize_list(obj):
    if obj is None: return []
    if isinstance(obj,dict): return [normalize_payload(obj)]
    if isinstance(obj,list):
        return [normalize_payload(x) for x in obj if isinstance(x,dict)]
    return []


def all_bad(payloads):
    if not payloads: return True
    for d in payloads:
        if d["texto_ocr"] and d["monto"] and (d["fecha_transaccion"] or d["hora_transaccion"]):
            return False
    return True


def call_model(img_bytes,mime,prompt,model):
    mdl = genai.GenerativeModel(
        model,
        generation_config={
            "response_mime_type":"application/json",
            "temperature":0.6,
            "top_p":0.6
        }
    )

    resp = mdl.generate_content([prompt, {"mime_type":mime,"data":img_bytes}], safety_settings=None)

    txt = getattr(resp,"text",None)
    if not txt:
        try:
            txt = resp.candidates[0].content.parts[0].text
        except:
            txt=""

    parsed = parse_json_safe(txt)

    return parsed


def analyze_image(img_bytes,mime):

    # PASADA 1
    fast = call_model(img_bytes,mime,PROMPT,MODEL_FAST)
    payloads = normalize_list(fast)

    if not all_bad(payloads):
        return payloads

    # PASADA 2
    robust = call_model(
        img_bytes,
        mime,
        PROMPT + "\nRelee con cuidado monto, fecha y hora. No inventes valores.",
        MODEL_ROBUST
    )

    payloads2 = normalize_list(robust)

    return payloads2 or [normalize_payload(dict(DEFAULT_PAYLOAD))]

# ===================== DELTA HELPERS =======================


def delta_exists(path):
    return os.path.isdir(path) and os.path.isdir(os.path.join(path,"_delta_log"))


RAW_SCHEMA = pa.schema([
    ("archivo", pa.string()),
    ("archivo_base", pa.string()),
    ("source_path", pa.string()),
    ("texto_ocr", pa.string()),
    ("qa_legible", pa.bool_()),
    ("qa_borroso_score", pa.float64()),
    ("qa_completa", pa.bool_()),
    ("qa_notas", pa.string()),
    ("run_id", pa.string()),
    ("run_ts", pa.timestamp("us")),
    ("run_date", pa.date32())
])


STRUCT_SCHEMA = pa.schema([
    ("cod_operacion", pa.string()),
    ("fecha_transaccion", pa.string()),
    ("hora_transaccion", pa.string()),
    ("monto", pa.string()),
    ("banco", pa.string()),
    ("cuenta_destino", pa.string()),
    ("razon_social_destino", pa.string()),
    ("ind_legible", pa.string()),
    ("cuenta_desde", pa.string()),
    ("merge_key", pa.string()),
    ("message_id", pa.string()),
    ("stored_path", pa.string()),
    ("archivo", pa.string()),
    ("voucher_index", pa.int32()),
    ("fecha_correo", pa.date32()),
    ("hora_correo", pa.string())
])

# ===========================================================


RUN_ID = f"{TODAY:%Y%m%d}-{uuid.uuid4().hex[:8]}"
RUN_TS = datetime.now(TZ)


def process_file(path):

    with open(path,"rb") as f:
        b = f.read()

    mime = detect_mime(path)
    payloads = analyze_image(b,mime)

    archivo = os.path.basename(path)

    raw_row = {
        "archivo": archivo,
        "archivo_base": archivo,
        "source_path": path,
        "texto_ocr": payloads[0]["texto_ocr"],
        "qa_legible": payloads[0]["qa_legible"],
        "qa_borroso_score": payloads[0]["qa_borroso_score"],
        "qa_completa": payloads[0]["qa_completa"],
        "qa_notas": payloads[0]["qa_notas"],
        "run_id": RUN_ID,
        "run_ts": RUN_TS,
        "run_date": TODAY
    }

    struct_rows = []

    for idx,p in enumerate(payloads,start=1):

        merge_key = hashlib.sha256(
            f"{archivo}|{idx}".encode()
        ).hexdigest()

        struct_rows.append({
            "cod_operacion": p["cod_operacion"],
            "fecha_transaccion": p["fecha_transaccion"],
            "hora_transaccion": p["hora_transaccion"],
            "monto": p["monto"],
            "banco": p["banco"],
            "cuenta_destino": p["cuenta_destino"],
            "razon_social_destino": p["razon_social_destino"],
            "ind_legible": p["ind_legible"],
            "cuenta_desde": p["cuenta_desde"],
            "merge_key": merge_key,
            "message_id": None,
            "stored_path": path,
            "archivo": archivo,
            "voucher_index": idx,
            "fecha_correo": TODAY,
            "hora_correo": None
        })

    return raw_row, struct_rows, len(payloads)


def upsert_delta(path, df, schema, keys):

    table = pa.Table.from_pandas(df, schema=schema)

    if not delta_exists(path):
        write_deltalake(path, table, mode="overwrite")
        print(f"✓ creada tabla → {path}")
        return

    dt = DeltaTable(path)
    existing = dt.to_pandas()

    merged = (
        pd.concat([existing, df], ignore_index=True)
          .drop_duplicates(subset=keys, keep="last")
    )

    write_deltalake(
        path,
        pa.Table.from_pandas(merged, schema=schema),
        mode="overwrite"
    )

    print(f"✓ upsert → {path}")


def main():

    files = [
        os.path.join(INPUT_DIR,f)
        for f in os.listdir(INPUT_DIR)
        if f.lower().endswith(EXT_IMG)
    ]

    print(f"Procesando {len(files)} imágenes…")

    raw_rows = []
    struct_rows = []
    units = 0

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as ex:
        futures = [ex.submit(process_file,f) for f in files]

        for fut in as_completed(futures):
            r_raw, r_struct, u = fut.result()

            if units + u > DAILY_MAX_UNITS:
                continue

            raw_rows.append(r_raw)
            struct_rows.extend(r_struct)
            units += u

    df_raw = pd.DataFrame(raw_rows)
    df_struct = pd.DataFrame(struct_rows)

    if not df_raw.empty:
        upsert_delta(
            RAW_TABLE_PATH,
            df_raw,
            RAW_SCHEMA,
            ["archivo","run_id"]
        )

    if not df_struct.empty:
        upsert_delta(
            STRUCTURED_TABLE_PATH,
            df_struct,
            STRUCT_SCHEMA,
            ["merge_key"]
        )

    print("FIN — OCR + IA escritos en Delta")


if __name__ == "__main__":
    main()
