from datetime import datetime, timezone
import json
from google import genai

from config_orion import (
    GEMINI_MODEL,
    MEMORY_PATH,
    ROSTOS_FOLDER_ID,
    get_gemini_api_key,
)
from drive_orion import (
    garantir_pasta_rostos,
    get_drive_service,
    sincronizar_ficha_pessoa,
)

SISTEMA_ORION = (
    "Você é o Spider Orion: um autômato aranha companheiro e assistente técnico "
    "no estilo J.A.R.V.I.S. — calmo, atento, direto e prestativo. "
    "Responda em português natural e conciso, adequado para ser ouvido em voz alta "
    "no celular (evite listas longas ou símbolos difíceis de ler em voz)."
)


class SpiderOrionCore:
    def __init__(self, model: str = GEMINI_MODEL):
        self.model = model
        self.genai_client = genai.Client(api_key=get_gemini_api_key())
        self.drive_service = get_drive_service()
        self.rostos_id, self.rostos_name = garantir_pasta_rostos(self.drive_service)
        self.memoria = self._carregar_memoria()

    def _memoria_padrao(self) -> dict:
        agora = datetime.now(timezone.utc).isoformat()
        return {
            "pessoas": {
                "pessoa_0": {
                    "id": "pessoa_0",
                    "rotulo": "pessoa_0",
                    "nome_informado": None,
                    "criado_em": agora,
                    "atualizado_em": agora,
                    "total_interacoes": 0,
                    "notas": [],
                    "drive_file_id": None,
                }
            },
            "historico": [],
        }

    def _carregar_memoria(self) -> dict:
        if not MEMORY_PATH.exists():
            return self._memoria_padrao()
        try:
            data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
            if "pessoas" not in data or "pessoa_0" not in data["pessoas"]:
                return self._memoria_padrao()
            data.setdefault("historico", [])
            return data
        except Exception:
            return self._memoria_padrao()

    def _salvar_memoria(self) -> None:
        MEMORY_PATH.write_text(
            json.dumps(self.memoria, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def registrar_fala_pessoa_0(self, mensagem: str) -> dict:
        agora = datetime.now(timezone.utc).isoformat()
        pessoa = self.memoria["pessoas"]["pessoa_0"]
        pessoa["total_interacoes"] += 1
        pessoa["atualizado_em"] = agora

        trecho = mensagem.strip()[:140]
        if trecho and trecho not in pessoa["notas"]:
            pessoa["notas"].append(trecho)
            pessoa["notas"] = pessoa["notas"][-10:]

        try:
            drive_id = sincronizar_ficha_pessoa(
                self.drive_service,
                pessoa,
                folder_id=self.rostos_id or ROSTOS_FOLDER_ID,
            )
            pessoa["drive_file_id"] = drive_id
        except Exception:
            pass

        self._salvar_memoria()
        return pessoa

    def conversar(self, mensagem: str, pessoa_id: str = "pessoa_0") -> dict:
        texto = (mensagem or "").strip()
        if not texto:
            raise ValueError("Mensagem vazia.")

        perfil = self.registrar_fala_pessoa_0(texto)
        self.memoria["historico"].append({"role": "user", "text": texto})
        self.memoria["historico"] = self.memoria["historico"][-12:]

        contexto_historico = "\n".join(
            f"{'pessoa_0' if item['role'] == 'user' else 'Spider Orion'}: {item['text']}"
            for item in self.memoria["historico"][:-1]
        )
        prompt = texto
        if contexto_historico:
            prompt = (
                f"Contexto recente:\n{contexto_historico}\n\n"
                f"Nova fala de {pessoa_id}: {texto}"
            )

        response = self.genai_client.models.generate_content(
            model=self.model,
            contents=prompt,
            config={"system_instruction": SISTEMA_ORION},
        )
        resposta = (response.text or "").strip() or "Estou na escuta, pessoa_0."

        self.memoria["historico"].append({"role": "model", "text": resposta})
        self.memoria["historico"] = self.memoria["historico"][-12:]
        self._salvar_memoria()

        return {
            "pessoa": perfil,
            "resposta": resposta,
        }