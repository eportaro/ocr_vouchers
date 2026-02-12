import msal
import requests
from requests.adapters import HTTPAdapter
from . import config

def get_session():
    if not config.CLIENT_SECRET:
        raise ValueError("CLIENT_SECRET no definido.")

    authority = f"https://login.microsoftonline.com/{config.TENANT_ID}"
    app = msal.ConfidentialClientApplication(
        config.CLIENT_ID, authority=authority, client_credential=config.CLIENT_SECRET
    )

    token = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" not in token:
        raise RuntimeError(f"Fallo de autenticación MSAL: {token}")

    access_token = token["access_token"]
    
    # Configure Session
    session = requests.Session()
    adapter = HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=0)
    session.mount("https://", adapter)
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Prefer": f'outlook.timezone="{config.TZ_WINDOWS}", odata.maxpagesize=50, IdType="ImmutableId"'
    }
    session.headers.update(headers)
    
    config.log("OK: autenticado y sesión HTTP lista.")
    return session
