"""Cliente del modelo (OpenAI Chat Completions) con reintentos, costo y tool calling.

El grafo no usa los componentes de LangChain: recibe cualquier objeto con `.completar(...)`.
Los tests le pasan un modelo guionado.
"""

import json
import logging
import os
import random
import time
from dataclasses import dataclass, field

from src import trazas
from src.config import get_settings

log = logging.getLogger("llm")

# USD por millón de tokens (entrada, entrada cacheada, salida). Verificar en la página de precios de OpenAI.
PRECIOS = {
    "gpt-4.1-mini": (0.40, 0.10, 1.60),
    "gpt-4.1": (2.00, 0.50, 8.00),
}
MAX_ATTEMPTS = 4
TIMEOUT_S = 30


class LLMConfigError(RuntimeError):
    """Falta la clave o el modelo no tiene precio cargado."""


class LLMUnavailableError(RuntimeError):
    """El proveedor no respondió después de todos los reintentos, o rechazó el pedido."""


def backoff_wait(intento: int, retry_after: float | None) -> float:
    """Espera antes del próximo intento: la que pide el servidor, o exponencial con jitter."""
    return min(retry_after, 20.0) if retry_after else min(2**intento, 10) + random.uniform(0, 0.5)


@dataclass
class ToolCall:
    """Una llamada que propone el modelo. Todavía no se validó ni se ejecutó nada."""

    id: str
    nombre: str
    argumentos: dict | None  # None: el modelo mandó un JSON inválido

    @property
    def firma(self) -> str:
        """Identidad de la llamada: no distingue orden de campos, espacios ni mayúsculas."""
        def normalizar(v):
            return " ".join(v.lower().split()) if isinstance(v, str) else v

        args = {k: normalizar(v) for k, v in (self.argumentos or {}).items()}
        return f"{self.nombre}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"


@dataclass
class RespuestaLLM:
    """Respuesta del modelo con su consumo."""

    texto: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    modelo: str = ""
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0.0

    @property
    def mensaje(self) -> dict:
        """El mensaje `assistant` para agregar al historial."""
        m: dict = {"role": "assistant", "content": self.texto or None}
        if self.tool_calls:
            m["tool_calls"] = [
                {"id": t.id, "type": "function",
                 "function": {"name": t.nombre, "arguments": json.dumps(t.argumentos or {}, ensure_ascii=False)}}
                for t in self.tool_calls
            ]
        return m


def _parsear(crudo: str) -> dict | None:
    """Argumentos de una tool call; None si no son un objeto JSON."""
    try:
        valor = json.loads(crudo or "{}")
    except json.JSONDecodeError:
        return None
    return valor if isinstance(valor, dict) else None


def costo(modelo: str, entrada: int, cacheados: int, salida: int) -> float:
    """Costo en USD de una llamada."""
    p_entrada, p_cache, p_salida = PRECIOS[modelo]
    return ((entrada - cacheados) * p_entrada + cacheados * p_cache + salida * p_salida) / 1e6


class ClienteOpenAI:
    """Chat Completions con temperature=0 y reintentos acotados."""

    def __init__(self, modelo: str | None = None):
        self.modelo = modelo or get_settings().llm_model
        if not os.getenv("OPENAI_API_KEY"):
            raise LLMConfigError("Falta OPENAI_API_KEY en el .env")
        if self.modelo not in PRECIOS:
            raise LLMConfigError(f"Sin precio para {self.modelo!r}: agregalo en PRECIOS (src/llm.py); "
                                 "sin precio no hay presupuesto de costo")
        import openai

        self._oa = openai
        self._cliente = openai.OpenAI(max_retries=0, timeout=TIMEOUT_S)

    def completar(self, mensajes: list[dict], tools: list[dict] | None = None, esquema: dict | None = None,
                  max_tokens: int = 700, nombre: str = "llm") -> RespuestaLLM:
        """Una llamada al modelo.

        Args:
            mensajes: historial en formato OpenAI.
            tools: especificaciones de herramientas disponibles.
            esquema: si se pasa, fuerza una salida JSON con ese esquema (structured outputs).
            max_tokens: tope de la respuesta.
            nombre: cómo aparece la llamada en la traza.

        Raises:
            LLMUnavailableError: si se agotan los reintentos o la API rechaza el pedido.
        """
        pedido: dict = {"model": self.modelo, "messages": mensajes, "temperature": 0, "max_tokens": max_tokens}
        if tools:
            pedido["tools"] = tools
        if esquema:
            pedido["response_format"] = {"type": "json_schema", "json_schema": esquema}
        with trazas.observar(nombre, "generation", entrada=mensajes, modelo=self.modelo) as o:
            r = self._con_reintentos(pedido)
            m, uso = r.choices[0].message, r.usage
            cacheados = getattr(uso.prompt_tokens_details, "cached_tokens", 0) or 0
            respuesta = RespuestaLLM(
                texto=m.content or "",
                tool_calls=[ToolCall(t.id, t.function.name, _parsear(t.function.arguments)) for t in m.tool_calls or []],
                modelo=self.modelo, tokens_entrada=uso.prompt_tokens, tokens_salida=uso.completion_tokens,
                costo_usd=costo(self.modelo, uso.prompt_tokens, cacheados, uso.completion_tokens),
            )
            o.registrar_llm(respuesta)
        return respuesta

    def _con_reintentos(self, pedido: dict):
        """Reintenta red, 429 y 5xx; el resto de los errores de la API corta."""
        oa = self._oa
        for intento in range(MAX_ATTEMPTS):
            retry_after = None
            try:
                return self._cliente.chat.completions.create(**pedido)
            except oa.APIStatusError as e:
                if e.status_code != 429 and e.status_code < 500:
                    raise LLMUnavailableError(f"OpenAI rechazó el pedido ({e.status_code}): {e.message}") from e
                error = e
                try:
                    retry_after = float(e.response.headers.get("retry-after", ""))
                except ValueError:
                    pass
            except oa.APIConnectionError as e:  # incluye timeouts
                error = e
            if intento == MAX_ATTEMPTS - 1:
                raise LLMUnavailableError(f"OpenAI no respondió tras {MAX_ATTEMPTS} intentos: {error}") from error
            espera = backoff_wait(intento, retry_after)
            log.warning("intento %d/%d falló (%s); reintento en %.1f s", intento + 1, MAX_ATTEMPTS,
                        type(error).__name__, espera)
            time.sleep(espera)
        raise AssertionError("inalcanzable")
