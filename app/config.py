"""Configurações lidas de variáveis de ambiente (.env)."""
import os

from dotenv import load_dotenv

load_dotenv()

# Modelo usado na classificação. Troque pelo .env se quiser outro (ver lista em ai.google.dev).
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_TENTATIVAS_IA = 2


def limiar_confianca() -> float:
    """Lido a cada chamada para facilitar testes e ajustes sem reiniciar."""
    try:
        return float(os.getenv("LIMIAR_CONFIANCA", "0.6"))
    except ValueError:
        return 0.6
