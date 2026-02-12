import os
import msal
import requests
import pandas as pd
from urllib.parse import quote
from datetime import datetime
from deltalake import DeltaTable, write_deltalake
import pyarrow as pa

# ========= CONFIG =========

from dotenv import load_dotenv

load_dotenv()

# ========= CONFIG =========

TENANT_ID = os.getenv("TENANT_ID")
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
MAILBOX_UPN   = os.getenv("MAILBOX_UPN")

LAKEHOUSE_ROOT = r"C:\Users\eportaro\OneLake - Microsoft\automatizacion_ia\bpo_project.Lakehouse"

TABLE_MAIL = os.path.join(
    LAKEHOUSE_ROOT, "Tables", "bpo_mail_inbox_metadata_ext"
)

TABLE_MANIFEST = os.path.join(
    LAKEHOUSE_ROOT, "Tables", "bpo_mail_attachments_manifest_ext"
)

ALLOWED_EXT = {"pdf","jpg","jpeg","png"}

# ==========================


MAIL_SCHEMA = pa.schema([
    ("message_id", pa.string()),
    ("remitente", pa.string()),
    ("remitente_nombre", pa.string()),
    ("cc", pa.string()),
    ("asunto", pa.string()),
    ("receivedDateTime", pa.string()),
    ("fec_ingesta", pa.string()),
])


MANIFEST_SCHEMA = pa.schema([
    ("message_id", pa.string()),
    ("attachment_id", pa.string()),
    ("name", pa.string()),
    ("contentType", pa.string()),
    ("size", pa.int64()),
    ("status", pa.string()),
    ("stored_path", pa.string()),
    ("file_hash", pa.string()),
    ("retry_count", pa.int64()),
    ("last_error", pa.string()),
    ("fec_ingesta", pa.string()),
    ("receivedDateTime", pa.string()),
])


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


def table_exists(path):
    return os.path.isdir(path) and \
           os.path.isfile(os.path.join(path, "_delta_log"))


def upsert_delta(df, path, keys, schema):

    # crear tabla inicial
    if not table_exists(path):
        table = pa.Table.from_pandas(df, schema=schema)
        write_deltalake(path, table, mode="overwrite")
        print(f"✓ Creada tabla Delta → {path}")
        return

    # merge simple en pandas
    dt = DeltaTable(path)
    existing = dt.to_pandas()

    merged = (
        pd.concat([existing, df], ignore_index=True)
          .drop_duplicates(subset=keys, keep="last")
    )

    table = pa.Table.from_pandas(merged, schema=schema)

    write_deltalake(path, table, mode="overwrite")
    print(f"✓ Upsert completado → {path}")


def main():

    print("Obteniendo token…")
    token = get_graph_token()

    headers = {"Authorization": f"Bearer {token}"}

    print("Leyendo últimos 20 mensajes…")

    url = (
        f"https://graph.microsoft.com/v1.0/users/{MAILBOX_UPN}"
        f"/mailFolders/Inbox/messages"
        f"?$top=20&$select=id,subject,from,ccRecipients,receivedDateTime,hasAttachments"
    )

    resp = requests.get(url, headers=headers)
    resp.raise_for_status()

    mail_rows = []
    manifest_rows = []

    for msg in resp.json().get("value", []):

        mid = msg["id"]
        received = msg["receivedDateTime"]

        remit = (msg.get("from", {}) or {}).get("emailAddress", {})
        remit_addr = remit.get("address")
        remit_name = remit.get("name")

        cc = "; ".join([
            c["emailAddress"]["address"]
            for c in (msg.get("ccRecipients") or [])
            if "emailAddress" in c
        ])

        mail_rows.append({
            "message_id": mid,
            "remitente": remit_addr,
            "remitente_nombre": remit_name,
            "cc": cc,
            "asunto": msg.get("subject"),
            "receivedDateTime": received,
            "fec_ingesta": datetime.utcnow().isoformat()
        })

        if not msg.get("hasAttachments"):
            continue

        att_url = f"https://graph.microsoft.com/v1.0/users/{MAILBOX_UPN}/messages/{quote(mid)}/attachments"
        att_resp = requests.get(att_url, headers=headers)
        att_resp.raise_for_status()

        for a in att_resp.json().get("value", []):

            if a.get("@odata.type") != "#microsoft.graph.fileAttachment":
                continue

            name = (a.get("name") or "").strip()

            ext = name.lower().split(".")[-1] if "." in name else ""
            if ext not in ALLOWED_EXT:
                continue

            manifest_rows.append({
                "message_id": mid,
                "attachment_id": a["id"],
                "name": name,
                "contentType": a.get("contentType"),
                "size": int(a.get("size") or 0),
                "status": "PENDING",
                "stored_path": None,
                "file_hash": None,
                "retry_count": 0,
                "last_error": None,
                "fec_ingesta": datetime.utcnow().isoformat(),
                "receivedDateTime": received
            })

    df_mail = pd.DataFrame(mail_rows)
    df_manifest = pd.DataFrame(manifest_rows)

    if not df_mail.empty:
        upsert_delta(df_mail, TABLE_MAIL, ["message_id"], MAIL_SCHEMA)

    if not df_manifest.empty:
        upsert_delta(
            df_manifest,
            TABLE_MANIFEST,
            ["message_id","attachment_id"],
            MANIFEST_SCHEMA
        )

    print("FIN — metadata y manifest escritos en Delta")


if __name__ == "__main__":
    main()
