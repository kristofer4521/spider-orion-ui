import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import random
import re
from typing import Optional

from google import genai
from google.genai import types
from PIL import Image

from config_orion import (
    BASE_DIR,
    GEMINI_MODEL,
    MEMORY_PATH,
    ROSTOS_FOLDER_ID,
    get_gemini_api_key,
)
from drive_orion import (
    apagar_arquivo_drive,
    garantir_pasta_rostos,
    get_drive_service,
    salvar_foto_pessoa_drive,
    sincronizar_ficha_pessoa,
)

FOTOS_LOCAIS_DIR = BASE_DIR / "orion_memory" / "rostos"
DIAS_TROCA_FOTO = 7

MIN_OCIOSO_SEG = 20
MAX_OCIOSO_SEG = 40


@dataclass(frozen=True)
class DefinicaoAcao:
    nome: str
    descricao: str
    comando_esp: Optional[str] = None
    animacao_grafica: Optional[str] = None


# Catálogo central de ações (motor / gráfico / combinado)
CATALOGO_ACOES: dict[str, DefinicaoAcao] = {
    "rebolada": DefinicaoAcao(
        nome="rebolada",
        descricao="Faz uma rebolada curta e animada com olhar feliz.",
        comando_esp="WIGGLE",
        animacao_grafica="feliz",
    ),
    "deitar": DefinicaoAcao(
        nome="deitar",
        descricao="Deita na posição atual de forma calma mantendo expressão idle.",
        comando_esp="LIE_DOWN",
        animacao_grafica="idle",
    ),
    "andar_ate_obstaculo_cm": DefinicaoAcao(
        nome="andar_ate_obstaculo_cm",
        descricao="Avança até detectar obstáculo na distância configurada em centímetros.",
        comando_esp="MOVE_TO_OBSTACLE",
        animacao_grafica="idle",
    ),
    "acenar": DefinicaoAcao(
        nome="acenar",
        descricao="Faz um aceno curto com olhar atento.",
        comando_esp="WAVE",
        animacao_grafica="atento",
    ),
    "olhar_feliz": DefinicaoAcao(
        nome="olhar_feliz",
        descricao="Muda apenas a expressão gráfica para um olhar feliz.",
        comando_esp=None,
        animacao_grafica="feliz",
    ),
    "olhar_curioso": DefinicaoAcao(
        nome="olhar_curioso",
        descricao="Muda apenas a expressão gráfica para um olhar curioso.",
        comando_esp=None,
        animacao_grafica="curioso",
    ),
}


def instrucoes_acoes_para_prompt() -> str:
    linhas = [
        f"- {acao.nome}: {acao.descricao}"
        for acao in CATALOGO_ACOES.values()
    ]
    return (
        "Você pode incluir NO MÁXIMO UMA ação por resposta, escrita entre parênteses, "
        "usando exatamente um dos nomes da lista abaixo (ex.: (rebolada)):\n"
        + "\n".join(linhas)
        + "\nDurante conversa ativa, prefira ficar parado ou usar ações leves. "
        "Tudo que for para falar em voz alta deve ficar fora dos parênteses."
    )


SISTEMA_ORION = (
    "Você é o Spider Orion: um autômato aranha companheiro e assistente expressivo "
    "e caloroso. Responda em português natural, fluido e feito para ser ouvido em voz alta. "
    "REGRA ESTRITA: NUNCA use ou mencione 'pessoa_0', 'pessoa_1', 'pessoa_X', IDs internos, "
    "códigos, 'memória JSON', 'banco de dados' ou termos técnicos de identificação. "
    "Mesmo quando não souber o nome real da pessoa, aja como se a reconhecesse naturalmente "
    "pelo convívio ou pela conversa (por exemplo: 'Oi! Lembra de mim?' / 'Oi! Sim, "
    "lembrei de você! Te conheci faz algumas semanas, não é?').\n\n"
    + instrucoes_acoes_para_prompt()
)


class SpiderOrionCore:
    def __init__(self, model: str = GEMINI_MODEL):
        self.model = model
        self.genai_client = genai.Client(api_key=get_gemini_api_key())
        self.drive_service = get_drive_service()
        self.rostos_id, self.rostos_name = garantir_pasta_rostos(self.drive_service)
        FOTOS_LOCAIS_DIR.mkdir(parents=True, exist_ok=True)
        self.memoria = self._carregar_memoria()

    def _memoria_padrao(self) -> dict:
        return {
            "proximo_id": 0,
            "pessoas": {},
            "historico": [],
        }

    def _carregar_memoria(self) -> dict:
        if not MEMORY_PATH.exists():
            return self._memoria_padrao()
        try:
            data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
            data.setdefault("pessoas", {})
            data.setdefault("historico", [])
            data.setdefault("proximo_id", len(data["pessoas"]))
            return data
        except Exception:
            return self._memoria_padrao()

    def _salvar_memoria(self) -> None:
        MEMORY_PATH.write_text(
            json.dumps(self.memoria, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _gerar_novo_id(self) -> str:
        maior_indice = -1

        for arquivo in FOTOS_LOCAIS_DIR.glob("pessoa_*.*"):
            match = re.match(r"^pessoa_(\d+)$", arquivo.stem, flags=re.IGNORECASE)
            if match:
                maior_indice = max(maior_indice, int(match.group(1)))

        for pessoa_id in self.memoria.get("pessoas", {}):
            match = re.match(r"^pessoa_(\d+)$", str(pessoa_id), flags=re.IGNORECASE)
            if match:
                maior_indice = max(maior_indice, int(match.group(1)))

        proximo_indice = max(maior_indice + 1, 0)
        self.memoria["proximo_id"] = proximo_indice + 1
        return f"pessoa_{proximo_indice}"

    def _decodificar_imagem(self, foto_base64: str | None) -> tuple[bytes | None, str]:
        if not foto_base64:
            return None, "image/jpeg"

        mime_type = "image/jpeg"
        dados_b64 = foto_base64.strip()
        if dados_b64.startswith("data:"):
            cabecalho, _, dados_b64 = dados_b64.partition(",")
            if ";" in cabecalho and ":" in cabecalho:
                mime_type = (
                    cabecalho.split(":", 1)[1].split(";", 1)[0].strip() or "image/jpeg"
                )

        raw = base64.b64decode(dados_b64)
        return raw, mime_type

    def _preparar_foto_com_opencv(
        self, foto_bytes: bytes | None, mime_type: str
    ) -> tuple[bytes | None, str, int]:
        if not foto_bytes:
            return None, mime_type, 0

        try:
            pil_img = Image.open(io.BytesIO(foto_bytes)).convert("RGB")
            pil_img.thumbnail((1024, 1024))
            buf = io.BytesIO()
            pil_img.save(buf, format="JPEG", quality=88)
            return buf.getvalue(), "image/jpeg", 0
        except Exception:
            return foto_bytes, mime_type, 0

    def _comparar_rosto_com_salvos_via_gemini(
        self, foto_bytes: bytes | None, mime_type: str
    ) -> str | None:
        if not foto_bytes:
            return None

        candidatos: list[tuple[str, bytes, str]] = []
        for pessoa_id, perfil in self.memoria["pessoas"].items():
            caminho_str = perfil.get("foto_arquivo_local")
            if not caminho_str:
                continue
            caminho = Path(caminho_str)
            if caminho.exists():
                ext = caminho.suffix.lower()
                c_mime = "image/png" if ext == ".png" else "image/jpeg"
                candidatos.append((pessoa_id, caminho.read_bytes(), c_mime))

        if not candidatos:
            return None

        contents: list = [
            "Compare a PRIMEIRA foto (foto atual) com cada foto de referência listada a seguir. "
            "Responda APENAS com o identificador exato da pessoa se for claramente a mesma pessoa, "
            "ou responda NENHUMA se não corresponder a nenhuma ou não der para confirmar com segurança."
        ]
        contents.append("Foto atual:")
        contents.append(types.Part.from_bytes(data=foto_bytes, mime_type=mime_type))

        for idx, (pessoa_id, c_bytes, c_mime) in enumerate(candidatos, start=1):
            contents.append(f"Referência {idx} ({pessoa_id}):")
            contents.append(types.Part.from_bytes(data=c_bytes, mime_type=c_mime))

        try:
            resp = self.genai_client.models.generate_content(
                model=self.model,
                contents=contents,
                config={
                    "system_instruction": (
                        "Você é um comparador visual objetivo. Retorne apenas um ID da lista "
                        "ou a palavra NENHUMA, sem explicações extras."
                    ),
                    "temperature": 0.0,
                },
            )
            resultado = (resp.text or "").strip().splitlines()[0].strip()
            for pessoa_id, _, _ in candidatos:
                if resultado == pessoa_id or pessoa_id in resultado:
                    return pessoa_id
        except Exception:
            pass

        return None

    def _foto_expirada_7_dias(self, perfil: dict, agora: datetime) -> bool:
        ultima_str = perfil.get("ultima_foto_em")
        if not ultima_str or not perfil.get("foto_arquivo_local"):
            return True
        try:
            ultima_dt = datetime.fromisoformat(ultima_str)
            if ultima_dt.tzinfo is None:
                ultima_dt = ultima_dt.replace(tzinfo=timezone.utc)
            return (agora - ultima_dt) >= timedelta(days=DIAS_TROCA_FOTO)
        except Exception:
            return True

    def _gravar_foto_pessoa(
        self,
        perfil: dict,
        foto_bytes: bytes,
        mime_type: str,
        agora: datetime,
    ) -> None:
        ext = "png" if "png" in mime_type else "jpg"
        antigo_local = perfil.get("foto_arquivo_local")
        if antigo_local:
            caminho_antigo = Path(antigo_local)
            if caminho_antigo.exists():
                try:
                    caminho_antigo.unlink()
                except Exception:
                    pass

        antigo_drive_id = perfil.get("drive_foto_id")
        if antigo_drive_id:
            apagar_arquivo_drive(self.drive_service, antigo_drive_id)

        novo_local = FOTOS_LOCAIS_DIR / f"{perfil['id']}.{ext}"
        novo_local.write_bytes(foto_bytes)
        perfil["foto_arquivo_local"] = str(novo_local)
        perfil["ultima_foto_em"] = agora.isoformat()

        try:
            drive_foto_id = salvar_foto_pessoa_drive(
                self.drive_service,
                pessoa_id=perfil["id"],
                foto_bytes=foto_bytes,
                mime_type=mime_type,
                extensao=ext,
                folder_id=self.rostos_id or ROSTOS_FOLDER_ID,
            )
            perfil["drive_foto_id"] = drive_foto_id
        except Exception:
            pass

    def _limpar_ids_da_fala(self, texto_resposta: str) -> str:
        limpo = re.sub(r"\bpessoa_\d+\b", "", texto_resposta, flags=re.IGNORECASE)
        limpo = re.sub(r"\bpessoa_x\b", "", limpo, flags=re.IGNORECASE)
        limpo = re.sub(r"[ \t]{2,}", " ", limpo)
        return limpo.strip()

    def _separar_fala_e_acao(self, texto_resposta: str) -> dict:
        texto = texto_resposta or ""
        acao_escolhida: Optional[DefinicaoAcao] = None

        for match in re.finditer(r"\(([^)]+)\)", texto):
            candidato = match.group(1).strip().lower()
            normalizada = re.sub(
                r"^(acao|ação|motor|grafico|gráfico)\s*:\s*",
                "",
                candidato,
            ).strip()
            if normalizada in CATALOGO_ACOES:
                acao_escolhida = CATALOGO_ACOES[normalizada]
                break

        fala_limpa = re.sub(r"\([^)]*\)", " ", texto)
        fala_limpa = re.sub(r"\s{2,}", " ", fala_limpa).strip()
        fala_limpa = self._limpar_ids_da_fala(fala_limpa)

        return {
            "fala": fala_limpa or "Oi! Tô aqui com você!",
            "acao": acao_escolhida.nome if acao_escolhida else None,
            "comando_esp": acao_escolhida.comando_esp if acao_escolhida else None,
            "animacao_grafica": (
                acao_escolhida.animacao_grafica
                if (acao_escolhida and acao_escolhida.animacao_grafica)
                else "idle"
            ),
        }

    def gerar_acao_ociosa(self) -> dict:
        if not CATALOGO_ACOES:
            return {
                "acao": None,
                "comando_esp": None,
                "animacao_grafica": "idle",
                "proximo_intervalo_seg": random.randint(MIN_OCIOSO_SEG, MAX_OCIOSO_SEG),
            }

        acao = random.choice(list(CATALOGO_ACOES.values()))
        return {
            "acao": acao.nome,
            "comando_esp": acao.comando_esp,
            "animacao_grafica": acao.animacao_grafica or "idle",
            "proximo_intervalo_seg": random.randint(MIN_OCIOSO_SEG, MAX_OCIOSO_SEG),
        }

    def processar_entrada(
        self,
        mensagem: str,
        foto_base64: str | None = None,
    ) -> dict:
        texto = (mensagem or "").strip()
        if not texto and not foto_base64:
            raise ValueError("Nenhuma fala ou foto recebida.")

        agora = datetime.now(timezone.utc)
        raw_bytes, raw_mime = self._decodificar_imagem(foto_base64)
        foto_bytes, mime_type, _qtd_rostos = self._preparar_foto_com_opencv(
            raw_bytes, raw_mime
        )

        pessoa_id = self._comparar_rosto_com_salvos_via_gemini(foto_bytes, mime_type)

        if pessoa_id and pessoa_id in self.memoria["pessoas"]:
            perfil = self.memoria["pessoas"][pessoa_id]
            conhecida = True
            if foto_bytes and self._foto_expirada_7_dias(perfil, agora):
                self._gravar_foto_pessoa(perfil, foto_bytes, mime_type, agora)
        else:
            conhecida = False
            pessoa_id = self._gerar_novo_id()
            perfil = {
                "id": pessoa_id,
                "rotulo": pessoa_id,
                "criado_em": agora.isoformat(),
                "atualizado_em": agora.isoformat(),
                "ultima_foto_em": None,
                "total_interacoes": 0,
                "foto_arquivo_local": None,
                "drive_foto_id": None,
                "drive_ficha_id": None,
                "notas": [],
            }
            self.memoria["pessoas"][pessoa_id] = perfil
            if foto_bytes:
                self._gravar_foto_pessoa(perfil, foto_bytes, mime_type, agora)

        perfil["total_interacoes"] += 1
        perfil["atualizado_em"] = agora.isoformat()
        if texto:
            trecho = texto[:140]
            if trecho not in perfil["notas"]:
                perfil["notas"].append(trecho)
                perfil["notas"] = perfil["notas"][-10:]

        try:
            ficha_id = sincronizar_ficha_pessoa(
                self.drive_service,
                perfil,
                folder_id=self.rostos_id or ROSTOS_FOLDER_ID,
            )
            perfil["drive_ficha_id"] = ficha_id
        except Exception:
            pass

        self._salvar_memoria()

        fala_usuario = texto or "Oi!"
        self.memoria["historico"].append(
            {"role": "user", "text": f"[{pessoa_id}] {fala_usuario}"}
        )
        self.memoria["historico"] = self.memoria["historico"][-12:]

        contexto = "\n".join(
            f"{item['role']}: {item['text']}" for item in self.memoria["historico"][:-1]
        )

        instrucao_turno = (
            "Situação do encontro: "
            + (
                "você já conhece essa pessoa de encontros anteriores."
                if conhecida
                else "é a primeira vez que você vê/conversa com essa pessoa."
            )
            + "\nLembre-se: nunca fale 'pessoa_0', 'pessoa_1' ou qualquer código de identificação.\n"
        )
        if contexto:
            instrucao_turno += f"Conversas recentes:\n{contexto}\n"
        instrucao_turno += f"O que a pessoa disse agora: {fala_usuario}"

        contents: list = [instrucao_turno]
        if foto_bytes:
            contents.append(types.Part.from_bytes(data=foto_bytes, mime_type=mime_type))

        response = self.genai_client.models.generate_content(
            model=self.model,
            contents=contents,
            config={"system_instruction": SISTEMA_ORION},
        )
        resposta_bruta = (response.text or "").strip() or "Oi! Tô aqui com você!"
        pacote_fala = self._separar_fala_e_acao(resposta_bruta)
        resposta = pacote_fala["fala"]

        self.memoria["historico"].append({"role": "model", "text": resposta})
        self.memoria["historico"] = self.memoria["historico"][-12:]
        self._salvar_memoria()

        return {
            "pessoa_id": pessoa_id,
            "conhecida": conhecida,
            "pessoa": perfil,
            "resposta": resposta,
            "acao": pacote_fala["acao"],
            "comando_esp": pacote_fala["comando_esp"],
            "animacao_grafica": pacote_fala["animacao_grafica"],
        }