import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
CREDENTIALS_PATH = BASE_DIR / "credentials.json"
TOKEN_PATH = BASE_DIR / "token.json"
MEMORY_PATH = BASE_DIR / "memoria_orion.json"

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.file"]
ROOT_FOLDER_NAME = "SpiderOrionMemory"
ROSTOS_FOLDER_NAME = "rostos"
ROSTOS_FOLDER_ID = "1u709k8vAzPIKHYEJBRpYcgKkAsqHeuVK"

GEMINI_MODEL = "gemini-3.5-flash-lite"


def load_env() -> None:
    if not ENV_PATH.exists():
        return
    for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def get_gemini_api_key() -> str:
    load_env()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY não encontrada. Verifique o arquivo .env."
        )
    return api_key