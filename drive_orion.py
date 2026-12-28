import json
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaInMemoryUpload

from config_orion import (
    CREDENTIALS_PATH,
    DRIVE_SCOPES,
    ROSTOS_FOLDER_ID,
    ROSTOS_FOLDER_NAME,
    ROOT_FOLDER_NAME,
    TOKEN_PATH,
)


def get_drive_service():
    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), DRIVE_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_PATH.exists():
                raise FileNotFoundError(
                    f"Arquivo {CREDENTIALS_PATH.name} não encontrado em {CREDENTIALS_PATH.parent}."
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_PATH), DRIVE_SCOPES
            )
            creds = flow.run_local_server(port=0)

        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    return build("drive", "v3", credentials=creds)


def get_or_create_folder(service, name: str, parent_id: str | None = None) -> tuple[str, str]:
    query = (
        f"name = '{name}' and mimeType = 'application/vnd.google-apps.folder' "
        "and trashed = false"
    )
    if parent_id:
        query += f" and '{parent_id}' in parents"

    results = (
        service.files()
        .list(q=query, spaces="drive", fields="files(id, name)")
        .execute()
    )
    files = results.get("files", [])
    if files:
        return files[0]["id"], files[0]["name"]

    metadata = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        metadata["parents"] = [parent_id]

    folder = service.files().create(body=metadata, fields="id, name").execute()
    return folder["id"], folder["name"]


def garantir_pasta_rostos(service) -> tuple[str, str]:
    root_id, _ = get_or_create_folder(service, ROOT_FOLDER_NAME)
    rostos_id, rostos_name = get_or_create_folder(
        service, ROSTOS_FOLDER_NAME, parent_id=root_id
    )
    return rostos_id, rostos_name


def listar_arquivos_rostos(service, folder_id: str = ROSTOS_FOLDER_ID) -> list[dict]:
    query = f"'{folder_id}' in parents and trashed = false"
    results = (
        service.files()
        .list(q=query, spaces="drive", fields="files(id, name, mimeType)")
        .execute()
    )
    return results.get("files", [])


def _upsert_json_no_drive(service, filename: str, payload_obj: dict, folder_id: str) -> str:
    query = f"name = '{filename}' and '{folder_id}' in parents and trashed = false"
    existing = (
        service.files()
        .list(q=query, spaces="drive", fields="files(id, name)")
        .execute()
        .get("files", [])
    )

    payload = json.dumps(payload_obj, ensure_ascii=False, indent=2).encode("utf-8")
    media = MediaInMemoryUpload(payload, mimetype="application/json", resumable=False)

    if existing:
        file_id = existing[0]["id"]
        service.files().update(fileId=file_id, media_body=media).execute()
        return file_id

    metadata = {"name": filename, "parents": [folder_id]}
    created = (
        service.files()
        .create(body=metadata, media_body=media, fields="id")
        .execute()
    )
    return created["id"]


def sincronizar_ficha_pessoa(
    service, perfil: dict, folder_id: str = ROSTOS_FOLDER_ID
) -> str:
    return _upsert_json_no_drive(service, f"{perfil['id']}.json", perfil, folder_id)


def salvar_foto_pessoa_drive(
    service,
    pessoa_id: str,
    foto_bytes: bytes,
    mime_type: str = "image/jpeg",
    extensao: str = "jpg",
    folder_id: str = ROSTOS_FOLDER_ID,
) -> str:
    filename = f"{pessoa_id}.{extensao}"
    query = f"name = '{filename}' and '{folder_id}' in parents and trashed = false"
    existing = (
        service.files()
        .list(q=query, spaces="drive", fields="files(id, name)")
        .execute()
        .get("files", [])
    )

    media = MediaInMemoryUpload(foto_bytes, mimetype=mime_type, resumable=False)
    if existing:
        file_id = existing[0]["id"]
        service.files().update(fileId=file_id, media_body=media).execute()
        return file_id

    metadata = {"name": filename, "parents": [folder_id]}
    created = (
        service.files()
        .create(body=metadata, media_body=media, fields="id")
        .execute()
    )
    return created["id"]


def apagar_arquivo_drive(service, file_id: str | None) -> None:
    if not file_id:
        return
    try:
        service.files().delete(fileId=file_id).execute()
    except Exception:
        pass