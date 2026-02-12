import os
import msal
import requests
from urllib.parse import quote
from pathlib import Path
from datetime import datetime

# ========= CONFIG =========

from dotenv import load_dotenv

load_dotenv()

# ========= CONFIG =========

TENANT_ID = os.getenv("TENANT_ID")
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
MAILBOX_UPN   = os.getenv("MAILBOX_UPN")

# 📌 RUTA A TU LAKEHOUSE (confirmada)
LAKEHOUSE_ROOT = r"C:\Users\eportaro\OneLake - Microsoft\automatizacion_ia\bpo_project.Lakehouse\Files"

TARGET_FOLDER = "pruebas_adjuntos"

ALLOWED_EXT = {"pdf", "jpg", "jpeg", "png"}

# ==========================


def get_graph_token():
    app = msal.ConfidentialClientApplication(
        CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{TENANT_ID}",
        client_credential=CLIENT_SECRET
    )

    token = app.acquire_token_for_client(
        scopes=["https://graph.microsoft.com/.default"]
    )

    if "access_token" not in token:
        raise RuntimeError("No se pudo obtener token Graph")

    return token["access_token"]


def ensure_dir(path):
    Path(path).mkdir(parents=True, exist_ok=True)


def save_attachment(message_id, attachment_id, name, received_iso, token):

    dt = datetime.fromisoformat(received_iso.replace("Z", "+00:00"))
    subdir = os.path.join(
        LAKEHOUSE_ROOT,
        TARGET_FOLDER,
        f"{dt:%Y}",
        f"{dt:%m}",
        f"{dt:%d}"
    )

    ensure_dir(subdir)

    safe_name = name.replace("/", "_").replace("\\", "_")
    out_path = os.path.join(subdir, safe_name)

    url = (
        f"https://graph.microsoft.com/v1.0/users/{MAILBOX_UPN}/messages/"
        f"{quote(message_id)}/attachments/{quote(attachment_id)}/$value"
    )

    headers = {"Authorization": f"Bearer {token}"}

    with requests.get(url, headers=headers, stream=True) as r:
        r.raise_for_status()
        with open(out_path, "wb") as f:
            for chunk in r.iter_content(1024 * 1024):
                if chunk:
                    f.write(chunk)

    print(f"✓ Guardado → {out_path}")


def main():
    print("Obteniendo token…")
    token = get_graph_token()

    headers = {
        "Authorization": f"Bearer {token}",
        "Prefer": 'outlook.body-content-type="text"'
    }

    print("Obteniendo últimos 5 mensajes…")

    url = (
        f"https://graph.microsoft.com/v1.0/users/{MAILBOX_UPN}/mailFolders/Inbox/messages"
        f"?$top=5&$select=id,subject,receivedDateTime,hasAttachments"
    )

    resp = requests.get(url, headers=headers)
    resp.raise_for_status()

    for msg in resp.json().get("value", []):
        if not msg.get("hasAttachments"):
            continue

        mid = msg["id"]
        received = msg["receivedDateTime"]

        att_url = f"https://graph.microsoft.com/v1.0/users/{MAILBOX_UPN}/messages/{quote(mid)}/attachments"
        att_resp = requests.get(att_url, headers=headers)
        att_resp.raise_for_status()

        for a in att_resp.json().get("value", []):

            # ignorar adjuntos que no son archivos
            if a.get("@odata.type") != "#microsoft.graph.fileAttachment":
                continue

            name = a.get("name", "").strip()

            ext = name.lower().split(".")[-1] if "." in name else ""
            if ext not in ALLOWED_EXT:
                continue

            save_attachment(
                message_id=mid,
                attachment_id=a["id"],
                name=name,
                received_iso=received,
                token=token
            )

    print("FIN — adjuntos copiados a OneLake")


if __name__ == "__main__":
    main()
