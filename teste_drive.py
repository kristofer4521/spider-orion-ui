import os
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FOLDER_ID = "1GSWRe_AmZxwbGCn-bbwZ9sVrfW--EGgI"


def main():
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                "credentials.json", SCOPES
            )
            creds = flow.run_local_server(port=0)

        with open("token.json", "w", encoding="utf-8") as token:
            token.write(creds.to_json())

    service = build("drive", "v3", credentials=creds)
    folder = (
        service.files()
        .get(fileId=FOLDER_ID, fields="id, name")
        .execute()
    )
    print(f"Conexión OK con Google Drive. Carpeta: {folder.get('name')} ({folder.get('id')})")


if __name__ == "__main__":
    main()