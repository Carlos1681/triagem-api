"""Testa o classificador com o cliente REAL do SDK, mas com um transporte HTTP falso.

Assim verificamos a requisição que seria enviada ao Gemini sem usar internet nem chave.
"""
import json

import httpx
import pytest
from google import genai
from google.genai import types

from app import classifier
from app.classifier import ClassificadorErro, ConfiguracaoErro

VALIDO = {
    "categoria": "reclamacao",
    "prioridade": "alta",
    "sentimento": "negativo",
    "resumo": "Cobrança duplicada.",
    "confianca": 0.95,
}


def _resposta_gemini(texto: str) -> httpx.Response:
    corpo = {"candidates": [{"content": {"role": "model", "parts": [{"text": texto}]}, "finishReason": "STOP"}]}
    return httpx.Response(200, json=corpo)


def _usar_cliente_falso(monkeypatch, handler) -> None:
    cliente = genai.Client(
        api_key="chave-falsa",
        http_options=types.HttpOptions(httpx_client=httpx.Client(transport=httpx.MockTransport(handler))),
    )
    monkeypatch.setattr(classifier, "_cliente", lambda: cliente)


def test_sucesso_e_requisicao_enviada(monkeypatch):
    enviados = []

    def handler(request):
        enviados.append(json.loads(request.content))
        return _resposta_gemini(json.dumps(VALIDO))

    _usar_cliente_falso(monkeypatch, handler)
    resultado = classifier.classificar_mensagem("Fui cobrado duas vezes!")

    assert resultado.categoria.value == "reclamacao"
    assert len(enviados) == 1
    corpo = enviados[0]
    config = corpo["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseSchema"]["properties"]["categoria"]["enum"][0] == "duvida"
    assert "systemInstruction" in corpo
    texto_usuario = corpo["contents"][0]["parts"][0]["text"]
    assert texto_usuario.startswith("<mensagem_cliente>")


def test_tenta_de_novo_quando_json_invalido(monkeypatch):
    respostas = iter(["isso não é json", json.dumps(VALIDO)])
    _usar_cliente_falso(monkeypatch, lambda request: _resposta_gemini(next(respostas)))
    assert classifier.classificar_mensagem("teste").prioridade.value == "alta"


def test_falha_quando_resposta_sempre_invalida(monkeypatch):
    invalido = {**VALIDO, "confianca": 85}  # fora da faixa 0..1
    _usar_cliente_falso(monkeypatch, lambda request: _resposta_gemini(json.dumps(invalido)))
    with pytest.raises(ClassificadorErro):
        classifier.classificar_mensagem("teste")


def test_erro_http_da_api_vira_classificador_erro(monkeypatch):
    erro = {"error": {"code": 500, "message": "falha interna", "status": "INTERNAL"}}
    _usar_cliente_falso(monkeypatch, lambda request: httpx.Response(500, json=erro))
    with pytest.raises(ClassificadorErro):
        classifier.classificar_mensagem("teste")


def test_sem_chave_levanta_configuracao_erro(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    classifier._cliente.cache_clear()
    with pytest.raises(ConfiguracaoErro):
        classifier.classificar_mensagem("teste")
