import time
import os
import pathlib
import hashlib
import datetime
import requests
from urllib.parse import quote
from zoneinfo import ZoneInfo
from . import config

def _sleep_with_jitter(base, attempt, cap=60):
    delay = min(cap, base * (2 ** attempt))
    jitter = delay * 0.2
    time.sleep(delay - jitter + (jitter * 2 * os.urandom(1)[0] / 255.0))

def http_get_json_allow_410(session, url, timeout=30, max_retries=5):
    for attempt in range(max_retries + 1):
        r = session.get(url, timeout=timeout)
        if r.status_code == 410:   # delta token expirado
            return None
        if r.status_code == 429:
            ra = int(r.headers.get("Retry-After", "5")); time.sleep(ra); continue
        if 500 <= r.status_code < 600 and attempt < max_retries:
            _sleep_with_jitter(1, attempt); continue
        r.raise_for_status()
        return r.json()
    return None

def http_get_json_allow_404(session, url, timeout=30, max_retries=3):
    for attempt in range(max_retries + 1):
        r = session.get(url, timeout=timeout)
        if r.status_code == 404:
            return None
        if r.status_code == 429:
            ra = int(r.headers.get("Retry-After", "5")); time.sleep(ra); continue
        if 500 <= r.status_code < 600 and attempt < max_retries:
            _sleep_with_jitter(1, attempt); continue
        r.raise_for_status()
        return r.json()
    return None

def http_get_json(session, url, timeout=30, max_retries=5):
    for attempt in range(max_retries + 1):
        r = session.get(url, timeout=timeout)
        if r.status_code == 429:
            ra = int(r.headers.get("Retry-After", "5")); time.sleep(ra); continue
        if 500 <= r.status_code < 600 and attempt < max_retries:
            _sleep_with_jitter(1, attempt); continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"GET agotado: {url}")

def http_stream_to_file(session, url, out_path, timeout=60, max_retries=5):
    for attempt in range(max_retries + 1):
        with session.get(url, stream=True, timeout=timeout) as r:
            if r.status_code == 429:
                ra = int(r.headers.get("Retry-After", "5")); time.sleep(ra); continue
            if 500 <= r.status_code < 600 and attempt < max_retries:
                _sleep_with_jitter(1, attempt); continue
            r.raise_for_status()
            pathlib.Path(os.path.dirname(out_path)).mkdir(parents=True, exist_ok=True)
            sha = hashlib.sha256()
            with open(out_path, "wb") as f:
                for chunk in r.iter_content(config.CHUNK_MB * 1024 * 1024):
                    if chunk:
                        f.write(chunk); sha.update(chunk)
            return True, sha.hexdigest()
    return False, None

# --- Helpers ---
def now_local_str():
    return datetime.datetime.now(ZoneInfo(config.TZ_IANA)).strftime("%Y-%m-%d %H:%M:%S")

def day_subfolder_for(date_str_iso: str):
    if date_str_iso:
        s = date_str_iso.replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo(config.TZ_IANA))
        else:
            dt = dt.astimezone(ZoneInfo(config.TZ_IANA))
    else:
        dt = datetime.datetime.now(ZoneInfo(config.TZ_IANA))
    return f"{config.FILES_DIR}/{dt:%Y/%m/%d}"

def safe_name(name: str) -> str:
    # Remove/replace invalid Windows filename characters: \ / : * ? " < > |
    name = re.sub(r'[\\/:*?"<>|]+', "_", name)
    return name[:240]

import re
# --- Logic ---

def base_delta_url():
    return (
        f"https://graph.microsoft.com/v1.0/users/{config.MAILBOX_UPN}"
        f"/mailFolders/Inbox/messages/delta"
        f"?$select=id,hasAttachments,receivedDateTime,subject,from,ccRecipients"
    )

def ensure_dirs():
    pathlib.Path(config.FILES_DIR).mkdir(parents=True, exist_ok=True)
    pathlib.Path(config.CONTROL_DIR).mkdir(parents=True, exist_ok=True)

def load_delta_link():
    ensure_dirs()
    try:
        if os.path.isfile(config.DELTA_FILE):
            with open(config.DELTA_FILE, "r", encoding="utf-8") as f:
                v = f.read().strip()
                return v or None
        return None
    except FileNotFoundError:
        return None

def save_delta_link(delta_link: str):
    ensure_dirs()
    with open(config.DELTA_FILE, "w", encoding="utf-8") as f:
        f.write(delta_link)

def get_start_url_for_run(session):
    existing = load_delta_link()
    if existing:
        return existing
    base_url = base_delta_url()
    if config.PRIME_ONLY:
        page = http_get_json(session, base_url)
        while True:
            next_link  = page.get("@odata.nextLink")
            delta_link = page.get("@odata.deltaLink")
            if next_link: page = http_get_json(session, next_link)
            else:
                if delta_link: save_delta_link(delta_link)
                return None
    else:
        return base_url

def parse_iso_to_date_time(iso_str: str):
    if not iso_str: return None, None
    s = iso_str.replace("Z", "+00:00")
    dt = datetime.datetime.fromisoformat(s)
    if dt.tzinfo is None: dt = dt.replace(tzinfo=ZoneInfo(config.TZ_IANA))
    else: dt = dt.astimezone(ZoneInfo(config.TZ_IANA))
    return dt.date().isoformat(), dt.strftime("%H:%M:%S")

def extract_email_and_name(from_obj):
    if not from_obj: return None, None
    ea = from_obj.get("emailAddress") or {}
    return ea.get("address"), ea.get("name")

def cc_join(cc_list):
    if not cc_list: return ""
    addrs = []
    for c in cc_list:
        ea = c.get("emailAddress") or {}
        a = ea.get("address")
        if a: addrs.append(a)
    return "; ".join(addrs)

def list_attachments_and_manifest(session, message_id: str):
    rows, total = [], 0
    mid = quote(message_id, safe="")
    base_url = f"https://graph.microsoft.com/v1.0/users/{config.MAILBOX_UPN}/messages/{mid}/attachments"

    page = http_get_json_allow_404(session, base_url)
    if page is None:
        return rows, total

    while True:
        atts = page.get("value", []) or []
        total += len(atts)
        for a in atts:
            if a.get("@odata.type") != "#microsoft.graph.fileAttachment":
                continue
            name = (a.get("name") or "adjunto").strip()
            ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
            if ext not in config.ALLOWED_EXT:
                continue
            rows.append({
                "message_id":       message_id,
                "attachment_id":    a.get("id"),
                "name":             name,
                "contentType":      a.get("contentType"),
                "size":             int(a.get("size") or 0),
                "status":           "PENDING",
                "stored_path":      None,
                "file_hash":        None,
                "retry_count":      0,
                "last_error":       None,
                "fec_ingesta":      now_local_str(),
                "fec_descarga":     None,
                "receivedDateTime": None
            })
        next_link = page.get("@odata.nextLink")
        if next_link:
            page = http_get_json_allow_404(session, next_link)
            if page is None:
                break
        else:
            break
    return rows, total

def collect_from_delta(session):
    start_url = get_start_url_for_run(session)
    config.log(f"[DEBUG] Start URL obtenida: {start_url[:80] if start_url else 'None'}...")
    
    if start_url is None:
        config.log("[DEBUG] Start URL es None, retornando vacío")
        return [], [], None

    page = http_get_json_allow_410(session, start_url)
    config.log(f"[DEBUG] Respuesta de Graph API recibida: {page is not None}")
    
    if page is None:
        config.log("[WARN] Graph API devolvió None (posible error 410 - token expirado)")
        
        # CRÍTICO: Borrar delta link de AMBOS lugares (interno Y externo)
        # para evitar ciclo infinito de re-copiar token expirado
        try:
            # Borrar interno
            if os.path.isfile(config.DELTA_FILE):
                os.remove(config.DELTA_FILE)
                config.log("[INFO] Delta link interno borrado (expirado)")
            
            # Borrar externo también
            ext_delta_path = os.path.join(
                config.EXTERNAL_LAKEHOUSE_MOUNT,
                "Files",
                os.path.relpath(config.DELTA_FILE, os.path.join(config.LAKEHOUSE_MOUNT, "Files"))
            )
            if os.path.isfile(ext_delta_path):
                os.remove(ext_delta_path)
                config.log("[INFO] Delta link externo borrado (expirado)")
                
        except Exception as e:
            config.log(f"[WARN] Error borrando delta links: {e}")
        
        # Retornar vacío - la próxima ejecución hará full scan automáticamente
        return [], [], None

    mail_rows, manifest_rows, final_delta_link = [], [], None

    while True:
        vals = page.get("value", []) or []
        for m in vals:
            # Skip deleted messages (they only have id and @removed)
            if "@removed" in m:
                config.log(f"[DEBUG] Mensaje eliminado detectado, saltando: {m.get('id')[:20]}...")
                continue
            
            msg_id = m.get("id")
            config.log(f"[DEBUG] Mensaje keys: {list(m.keys())}")
            remitente, remitente_nombre = extract_email_and_name(m.get("from"))
            cc_str   = cc_join(m.get("ccRecipients"))
            asunto   = m.get("subject")
            rcv_iso  = m.get("receivedDateTime")
            fecha, hora = parse_iso_to_date_time(rcv_iso)

            mf_rows, total_att = list_attachments_and_manifest(session, msg_id)
            for r in mf_rows:
                if not r["receivedDateTime"]:
                    r["receivedDateTime"] = rcv_iso

            mail_rows.append({
                "message_id":       msg_id,
                "remitente":        remitente,
                "remitente_nombre": remitente_nombre,
                "cc":               cc_str,
                "asunto":           asunto,
                "fecha":            fecha,
                "hora":             hora,
                "receivedDateTime": rcv_iso,
                "adjuntos_count":   total_att,
                "fec_ingesta":      now_local_str()
            })
            manifest_rows.extend(mf_rows)

        next_link  = page.get("@odata.nextLink")
        delta_link = page.get("@odata.deltaLink")
        
        config.log(f"[DEBUG] Page tiene: {len(vals)} mensajes, nextLink: {bool(next_link)}, deltaLink: {bool(delta_link)}")

        if next_link:
            nxt = http_get_json_allow_410(session, next_link)
            if nxt is None:
                final_delta_link = None
                break
            page = nxt
        else:
            final_delta_link = delta_link
            config.log(f"[DEBUG] Final delta link extraído: {final_delta_link[:50] if final_delta_link else 'None'}...")
            break

    return mail_rows, manifest_rows, final_delta_link
