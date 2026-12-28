import json
from pathlib import Path
import socket
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from cerebro_orion import SpiderOrionCore
from config_orion import BASE_DIR, HOST, PORT

app = FastAPI(title="Spider Orion Server")

ASSETS_DIR = BASE_DIR / "assets"
if ASSETS_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")

core: SpiderOrionCore | None = None
erro_inicializacao: str | None = None


def _get_core() -> SpiderOrionCore:
    global core, erro_inicializacao
    if core is None:
        try:
            core = SpiderOrionCore()
            erro_inicializacao = None
        except Exception as exc:
            erro_inicializacao = str(exc)
            raise
    return core


def _descobrir_ip_local() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


@app.on_event("startup")
async def on_startup():
    ip_local = _descobrir_ip_local()
    print("=" * 56)
    print("Spider Orion iniciado!")
    print(f"PC (local): http://localhost:{PORT}")
    print(f"Rede local: http://{ip_local}:{PORT}")
    print("=" * 56)
    try:
        _get_core()
    except Exception as exc:
        print(f"Aviso na inicialização do cérebro: {exc}")


@app.get("/")
async def index():
    index_path = BASE_DIR / "index.html"
    return FileResponse(str(index_path), media_type="text/html; charset=utf-8")


@app.get("/api/status")
async def api_status():
    try:
        c = _get_core()
        return {
            "ok": True,
            "total_pessoas": len(c.memoria.get("pessoas", {})),
            "rostos_pasta": c.rostos_name,
        }
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"ok": False, "erro": erro_inicializacao or str(exc)},
        )


@app.post("/api/chat")
async def api_chat(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}

    mensagem = (body.get("mensagem") or "").strip()
    foto_base64 = body.get("foto_base64")

    try:
        c = _get_core()
        resultado = c.processar_entrada(mensagem=mensagem, foto_base64=foto_base64)
        return {
            "ok": True,
            "conhecida": resultado["conhecida"],
            "resposta": resultado["resposta"],
        }
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"ok": False, "erro": str(exc)},
        )


if __name__ == "__main__":
    uvicorn.run("servidor_orion:app", host=HOST, port=PORT, reload=False)