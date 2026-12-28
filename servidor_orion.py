from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket

from cerebro_orion import SpiderOrionCore
from config_orion import BASE_DIR

ORION = SpiderOrionCore()


def descobrir_ip_local() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"


class OrionHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def _enviar_json(self, status_code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/api/status":
            pessoa = ORION.memoria["pessoas"]["pessoa_0"]
            self._enviar_json(200, {"ok": True, "pessoa_0": pessoa})
            return
        super().do_GET()

    def do_POST(self) -> None:
        if self.path != "/api/chat":
            self._enviar_json(404, {"ok": False, "erro": "Rota não encontrada."})
            return

        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            corpo = self.rfile.read(tamanho).decode("utf-8")
            dados = json.loads(corpo or "{}")
            mensagem = (dados.get("mensagem") or "").strip()
            if not mensagem:
                self._enviar_json(400, {"ok": False, "erro": "Envie uma mensagem."})
                return

            resultado = ORION.conversar(mensagem=mensagem, pessoa_id="pessoa_0")
            self._enviar_json(
                200,
                {
                    "ok": True,
                    "resposta": resultado["resposta"],
                    "pessoa_0": resultado["pessoa"],
                },
            )
        except Exception as exc:
            self._enviar_json(500, {"ok": False, "erro": str(exc)})


def main() -> None:
    porta = 8000
    ip_local = descobrir_ip_local()
    servidor = ThreadingHTTPServer(("0.0.0.0", porta), OrionHandler)
    print("Spider Orion online!")
    print(f"No PC:      http://localhost:{porta}")
    print(f"No celular: http://{ip_local}:{porta}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()