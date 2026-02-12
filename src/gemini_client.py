
import os
import time
import json
import re
import google.generativeai as genai
from typing import Dict, List, Optional, Any
from . import config

# Initialize Gemini
if config.GEMINI_API_KEY:
    genai.configure(api_key=config.GEMINI_API_KEY)

DEFAULT_PAYLOAD = {
    "texto_ocr":"", "qa_legible":False, "qa_borroso_score":0.0, "qa_completa":False, "qa_notas":"ok",
    "cod_operacion":"", "fecha_transaccion":"", "hora_transaccion":"", "monto":"",
    "banco":"", "cuenta_destino":"", "razon_social_destino":"", "ind_legible":"NO", "cuenta_desde":""
}

ANALYZE_PROMPT = (
  "Eres un servicio de análisis de vouchers bancarios. A partir de UNA imagen puede haber UNO o VARIOS vouchers.\n"
  "Debes devolver SOLO JSON, sin texto adicional.\n"
  "Reglas de salida:\n"
  "1) Si solo hay UN voucher en la imagen, devuelve un ÚNICO OBJETO JSON con las claves EXACTAS:\n"
  "{"
  "\"texto_ocr\": string,"
  "\"qa_legible\": bool, \"qa_borroso_score\": number, \"qa_completa\": bool, \"qa_notas\": string,"
  "\"cod_operacion\": string, \"fecha_transaccion\": string, \"hora_transaccion\": string,"
  "\"monto\": string, \"banco\": string, \"cuenta_destino\": string,"
  "\"razon_social_destino\": string, \"ind_legible\": string, \"cuenta_desde\": string"
  "}.\n"
  "2) Si hay VARIOS vouchers en la misma imagen, devuelve una LISTA de objetos JSON, donde CADA objeto tiene exactamente esas MISMAS claves.\n"
  "- 'texto_ocr': transcripción literal de lo que lees en ese voucher.\n"
  "- Fechas en YYYY-MM-DD; horas en HH:MM(:SS). Montos con 2 decimales, sin 'S/' ni comas de miles.\n"
  "- 'ind_legible' = 'SI' solo si hay 'monto' y (fecha u hora); si no, 'NO'.\n"
  "- Si no encuentras un campo en un voucher, usa cadena vacía o valores por defecto (false/1.0).\n"
  "No incluyas nada fuera del JSON o lista de JSON."
)

def _parse_json_safely(txt: str) -> Optional[Any]:
    """Devuelve dict o list (si el texto es JSON); None si falla."""
    t = (txt or "").strip().replace("```json","").replace("```","")
    try:
        return json.loads(t)
    except Exception:
        pass
    # Intenta extraer el primer objeto/array JSON con regex
    m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", t)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            return None
    return None

def _ensure_keys(d: dict) -> dict:
    """Rellena llaves faltantes con defaults y normaliza tipos base."""
    out = dict(DEFAULT_PAYLOAD)
    out.update({k: v for k, v in (d or {}).items() if k in out})
    
    # Normalizaciones
    out["qa_legible"]  = bool(out.get("qa_legible"))
    out["qa_completa"] = bool(out.get("qa_completa"))
    try:
        out["qa_borroso_score"] = float(out.get("qa_borroso_score") or 0.0)
    except Exception:
        out["qa_borroso_score"] = 0.0
        
    for k in ["texto_ocr","cod_operacion","fecha_transaccion","hora_transaccion","monto","banco",
              "cuenta_destino","razon_social_destino","ind_legible","cuenta_desde","qa_notas"]:
        val = out.get(k)
        if val is None:
            out[k] = ""
        else:
            out[k] = str(val)
            
    return out

def _normalize_money(s):
    s = (str(s or "")).strip().replace(",", ".")
    m = re.findall(r"\d+(?:\.\d{1,2})?", s)
    try:
        return f"{float(m[0]):.2f}" if m else ""
    except Exception:
        return ""

def _normalize_payload(d: dict) -> dict:
    d = _ensure_keys(d)
    d["monto"] = _normalize_money(d.get("monto"))
    
    ind = (d.get("ind_legible") or "").upper()
    if ind not in ("SI","NO"):
        cond_monto = bool(d.get("monto"))
        cond_fh    = bool(d.get("fecha_transaccion") or d.get("hora_transaccion"))
        d["ind_legible"] = "SI" if (cond_monto and cond_fh) else "NO"
        
    d["qa_legible"] = True if d["ind_legible"] == "SI" else False
    if "qa_notas" not in d: d["qa_notas"] = "ok"
    
    return d

def _normalize_payload_list(obj) -> List[dict]:
    if obj is None: return []
    if isinstance(obj, dict): return [_normalize_payload(obj)]
    if isinstance(obj, list):
        out = []
        for x in obj:
            if isinstance(x, dict):
                out.append(_normalize_payload(x))
        return out
    return []

def _call_gemini_internal(img_bytes: bytes, mime: str, prompt: str, model_name: str, retries: int = 2) -> Any:
    """Invoca a Gemini y retorna el objeto parseado (dict o list) o dict de error."""
    
    # Configuración de generación
    gen_config = {
        "response_mime_type": "application/json",
        "temperature": 0.8,
        "top_p": 0.6,
        "candidate_count": 1
    }
    
    model = genai.GenerativeModel(model_name=model_name, generation_config=gen_config)
    
    last_err = None
    sleep_base = 3
    
    for i in range(retries + 1):
        try:
            # Generate content
            # Data parts: prompt + image blob
            response = model.generate_content(
                [prompt, {"mime_type": mime, "data": img_bytes}]
            )
            
            txt = getattr(response, "text", None)
            if not txt:
                # Try parts
                try:
                    txt = response.candidates[0].content.parts[0].text
                except:
                    txt = ""
            
            txt = (txt or "").strip()
            if not txt:
                raise ValueError("empty_text_response")
                
            parsed = _parse_json_safely(txt)
            if parsed is None:
                raise ValueError("json_parse_error")
                
            return parsed
            
        except Exception as e:
            last_err = str(e)
            config.log(f"Gemini Retry {i}/{retries}: {last_err}")
            wait = sleep_base * (i + 1)
            if "429" in last_err:
                wait = max(wait * 2, 5)
            time.sleep(wait)
            
    return {"__error__": last_err or "unknown"}

def analyze_image(img_path: str) -> List[dict]:
    """
    Analiza una imagen local y retorna una lista de payloads normalizados (vouchers).
    """
    if not os.path.exists(img_path):
        return []

    # Detect MIME
    ext = os.path.splitext(img_path)[1].lower()
    mime_map = {
        ".jpg":"image/jpeg", ".jpeg":"image/jpeg", ".png":"image/png", 
        ".webp":"image/webp", ".bmp":"image/bmp", ".tif":"image/tiff",
        ".pdf": "application/pdf"
    }
    mime = mime_map.get(ext, "application/octet-stream")
    
    if mime == "application/octet-stream":
        config.log(f"[WARN] MIME no detectado para {os.path.basename(img_path)} (ext: {ext}). Usando octet-stream.")
    else:
        # Debug solo si es necesario, muy ruidoso
        pass
    
    try:
        with open(img_path, "rb") as f:
            img_bytes = f.read()
    except Exception as e:
        config.log(f"Error reading file {img_path}: {e}")
        return []

    # 1. Pasada Rápida
    data = _call_gemini_internal(
        img_bytes, mime, ANALYZE_PROMPT, 
        model_name=config.GEMINI_MODEL_FAST, 
        retries=2
    )
    
    def has_error(d): return isinstance(d, dict) and "__error__" in d
    
    if not data or has_error(data):
        payloads = []
    else:
        payloads = _normalize_payload_list(data)
        
    # Check if results are good enough
    def is_good(p_list):
        if not p_list: return False
        # Notebook logic: 'ind_legible' = 'SI' only if 'monto' and (fecha or hora)
        # We consider it "good" (no need for robust retry) if at least one voucher meets this
        for d in p_list:
            if d.get("texto_ocr") and d.get("monto") and (d.get("fecha_transaccion") or d.get("hora_transaccion")):
                return True
        return False
        
    if is_good(payloads):
        return payloads
        
    # 2. Pasada Robusta (Retry si la rápida falló o no encontró nada claro)
    config.log("Pasada rápida insuficiente, intentando modelo robusto...")
    prompt2 = ANALYZE_PROMPT + "\nRelee cuidadosamente el monto, fecha y hora. Devuelve JSON válido."
    
    data2 = _call_gemini_internal(
        img_bytes, mime, prompt2, 
        model_name=config.GEMINI_MODEL_ROBUST, 
        retries=2
    )

    if not data2 or has_error(data2):
        # Falló todo
        err_msg = data2.get("__error__") if has_error(data2) else "unknown"
        fail = dict(DEFAULT_PAYLOAD)
        fail["qa_notas"] = f"qa_error:{err_msg}"
        return [_normalize_payload(fail)]
        
    payloads2 = _normalize_payload_list(data2)
    
    # Filter out empty/garbage payloads if we have multiple
    if len(payloads2) > 1:
        filtered = [p for p in payloads2 if p.get("texto_ocr") or p.get("monto")]
        if filtered:
            payloads2 = filtered
        else:
            # Si ninguno tiene info útil, devolvemos solo uno vacio para no generar ruido
            payloads2 = [_normalize_payload(dict(DEFAULT_PAYLOAD))]
            
    return payloads2
