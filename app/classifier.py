"""Integração com a IA (Google Gemini) e validação da resposta."""
import json
import logging
import os
import re
from functools import lru_cache

import httpx
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app.config import GEMINI_MODEL, MAX_TENTATIVAS_IA
from app.prompts import SYSTEM_PROMPT, montar_mensagem_usuario
from app.schemas import Categoria, ClassificacaoIA, Prioridade, Sentimento

logger = logging.getLogger(__name__)


class ConfiguracaoErro(Exception):
    """Falta alguma configuração (ex.: chave da API)."""


class ClassificadorErro(Exception):
    """A IA falhou ou devolveu algo inválido mesmo após as tentativas."""


@lru_cache(maxsize=1)
def _cliente() -> genai.Client:
    chave = os.getenv("GEMINI_API_KEY")
    if not chave:
        raise ConfiguracaoErro("GEMINI_API_KEY não configurada.")
    return genai.Client(api_key=chave)


def extrair_json(texto: str) -> dict:
    """Extrai o objeto JSON do texto, mesmo se o modelo envolver em ```json ... ```."""
    texto = re.sub(r"```(?:json)?", "", texto).strip()
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fim == -1 or fim < inicio:
        raise ValueError("Nenhum objeto JSON encontrado na resposta da IA.")
    return json.loads(texto[inicio : fim + 1])


# Schema enviado ao Gemini: só tipos e valores permitidos. As demais regras (tamanho do
# resumo, faixa da confiança) são checadas depois pelo Pydantic, em ClassificacaoIA.
SCHEMA_RESPOSTA = {
    "type": "OBJECT",
    "properties": {
        "categoria": {"type": "STRING", "enum": [c.value for c in Categoria]},
        "prioridade": {"type": "STRING", "enum": [p.value for p in Prioridade]},
        "sentimento": {"type": "STRING", "enum": [s.value for s in Sentimento]},
        "resumo": {"type": "STRING"},
        "confianca": {"type": "NUMBER"},
    },
    "required": ["categoria", "prioridade", "sentimento", "resumo", "confianca"],
    "propertyOrdering": ["categoria", "prioridade", "sentimento", "resumo", "confianca"],
}


def _config_geracao() -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        # Pede ao Gemini que responda JSON seguindo o schema acima.
        response_mime_type="application/json",
        response_schema=SCHEMA_RESPOSTA,
        # Folga para o caso de o modelo gastar tokens "pensando" antes de responder.
        max_output_tokens=2048,
    )


def classificar_mensagem(mensagem: str) -> ClassificacaoIA:
    """Envia a mensagem para a IA e devolve a classificação já validada."""
    cliente = _cliente()
    ultimo_erro: Exception | None = None

    for tentativa in range(1, MAX_TENTATIVAS_IA + 1):
        try:
            resposta = cliente.models.generate_content(
                model=GEMINI_MODEL,
                contents=montar_mensagem_usuario(mensagem),
                config=_config_geracao(),
            )
        except (errors.APIError, httpx.HTTPError) as erro:
            logger.error("Erro na API da IA (tentativa %s): %s", tentativa, erro)
            ultimo_erro = erro
            continue

        # Mesmo com schema, validamos de novo: nunca confie cegamente na saída da IA.
        try:
            return ClassificacaoIA.model_validate(extrair_json(resposta.text or ""))
        except (ValueError, ValidationError) as erro:
            logger.warning("Resposta inválida da IA (tentativa %s): %s", tentativa, erro)
            ultimo_erro = erro

    raise ClassificadorErro(f"Não foi possível obter uma classificação válida: {ultimo_erro}")
