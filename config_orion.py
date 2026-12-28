import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

CREDENTIALS_PATH = BASE_DIR / os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
TOKEN_PATH = BASE_DIR / os.getenv("GOOGLE_TOKEN_FILE", "token.json")
MEMORY_PATH = BASE_DIR / os.getenv("ORION_MEMORY_FILE", "memoria_orion.json")

ROOT_FOLDER_NAME = os.getenv("ORION_DRIVE_ROOT", "SpiderOrion")
ROSTOS_FOLDER_NAME = os.getenv("ORION_DRIVE_ROSTOS_FOLDER", "rostos")
ROSTOS_FOLDER_ID = os.getenv(
    "ORION_DRIVE_ROSTOS_ID", "1u709k8vAzPIKHYEJBRpYcgKkAsqHeuVK"
)

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]

HOST = os.getenv("ORION_HOST", "0.0.0.0")
PORT = int(os.getenv("ORION_PORT", "8000"))


def get_gemini_api_key() -> str:
    key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not key:
        raise RuntimeError(
            "Chave da API do Gemini não encontrada. Defina GEMINI_API_KEY no arquivo .env."
        )
    return key