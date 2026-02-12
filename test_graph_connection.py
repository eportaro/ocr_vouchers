import msal
import requests

# ====== COMPLETAR ESTOS DATOS ======
import os
from dotenv import load_dotenv

load_dotenv()

# ====== COMPLETAR ESTOS DATOS ======
TENANT_ID = os.getenv("TENANT_ID")
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")

MAILBOX_UPN = os.getenv("MAILBOX_UPN")
# ===================================

AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}"
SCOPE = ["https://graph.microsoft.com/.default"]

def get_token():
    app = msal.ConfidentialClientApplication(
        CLIENT_ID,
        authority=AUTHORITY,
        client_credential=CLIENT_SECRET
    )

    token = app.acquire_token_for_client(scopes=SCOPE)

    if "access_token" not in token:
        raise RuntimeError(f"Error al obtener token: {token}")

    return token["access_token"]


def test_mail_connectivity(access_token):
    url = (
        f"https://graph.microsoft.com/v1.0/users/"
        f"{MAILBOX_UPN}/mailFolders/Inbox/messages?$top=5"
    )

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Prefer": 'outlook.body-content-type="text"'
    }

    resp = requests.get(url, headers=headers)

    if resp.status_code != 200:
        raise RuntimeError(f"Error HTTP {resp.status_code}: {resp.text}")

    data = resp.json()
    messages = data.get("value", [])

    print("✓ Conexión OK con Microsoft Graph")
    print(f"✓ Buzón accesible: {MAILBOX_UPN}")
    print(f"✓ Mensajes obtenidos: {len(messages)}\n")

    for m in messages:
        print("-----")
        print("ID:", m.get("id"))
        print("Asunto:", m.get("subject"))
        print("Remitente:", m.get("from", {}).get("emailAddress", {}).get("address"))
        print("Fecha:", m.get("receivedDateTime"))


if __name__ == "__main__":
    print("Obteniendo token…")
    token = get_token()

    print("Probando acceso al buzón…")
    test_mail_connectivity(token)

    print("\nOK — conexión validada.")
