"""Dobles de prueba de la QA del M3: un modelo falso y herramientas falsas, sin red ni claves.

El modelo falso tiene la misma interfaz que `src.llm.ClienteOpenAI.completar` y además deja registrado
qué recibió en cada llamada (mensajes y herramientas ofrecidas), para poder verificar qué vio el modelo.
"""

import itertools
import time
from dataclasses import dataclass, field

from src import trazas
from src.errores import ErrorDeEntrada, ErrorDePermisos, ErrorTransitorio
from src.llm import RespuestaLLM, ToolCall

_ids = itertools.count()


def texto(t: str) -> RespuestaLLM:
    """Respuesta final, sin herramientas."""
    return RespuestaLLM(t)


def herramienta(*llamadas: tuple[str, dict]) -> RespuestaLLM:
    """Respuesta que pide una o varias herramientas en el mismo paso: pares (nombre, argumentos)."""
    return RespuestaLLM("", [ToolCall(f"call_{next(_ids)}", n, a) for n, a in llamadas])


@dataclass
class Llamada:
    """Lo que recibió el modelo en una llamada."""

    mensajes: list[dict]
    tools: list[dict] | None
    esquema: dict | None


@dataclass
class ModeloFalso:
    """Cliente LLM guionado.

    Args:
        guion: lista de respuestas (se consumen en orden; la última se repite) o función
            `f(mensajes, tools, esquema) -> RespuestaLLM`.
        costo_usd: costo informado por cada llamada.
        tokens: (entrada, salida) informados por cada llamada.
        demora_s: espera real antes de responder, para la regla de tiempo.
        al_cerrar: qué responde cuando no se le ofrecen herramientas (la llamada de cierre).
    """

    guion: object
    costo_usd: float = 0.001
    tokens: tuple[int, int] = (100, 20)
    demora_s: float = 0.0
    al_cerrar: str | None = "cierre con lo que se sabe"
    modelo: str = "modelo-falso"
    llamadas: list[Llamada] = field(default_factory=list)

    def completar(self, mensajes, tools=None, esquema=None, max_tokens=700, nombre="llm"):
        self.llamadas.append(Llamada([dict(m) for m in mensajes], tools, esquema))
        with trazas.observar(nombre, "generation", entrada=mensajes, modelo=self.modelo) as o:
            if self.demora_s:
                time.sleep(self.demora_s)
            if not tools and not esquema and self.al_cerrar is not None:
                r = texto(self.al_cerrar)
            elif callable(self.guion):
                r = self.guion(mensajes, tools, esquema)
            else:
                i = min(len(self.llamadas) - 1, len(self.guion) - 1)
                r = self.guion[i]
                # Una ToolCall no se puede reusar con el mismo id: se clona con un id nuevo.
                r = RespuestaLLM(r.texto, [ToolCall(f"call_{next(_ids)}", t.nombre, t.argumentos) for t in r.tool_calls])
            r.costo_usd, (r.tokens_entrada, r.tokens_salida), r.modelo = self.costo_usd, self.tokens, self.modelo
            o.registrar_llm(r)
        return r

    @property
    def n(self) -> int:
        return len(self.llamadas)


def siempre(nombre: str, args: dict) -> ModeloFalso:
    """Modelo que pide siempre la misma herramienta con los mismos argumentos (fuerza un loop)."""
    return ModeloFalso([herramienta((nombre, args))])


def distinta_cada_vez(**kw) -> ModeloFalso:
    """Modelo que pide una búsqueda con argumentos distintos en cada paso (no dispara "repetida")."""
    n = itertools.count()
    return ModeloFalso(lambda m, tools, e: herramienta(("buscar_conocimiento", {"consulta": f"tema {next(n)}"})), **kw)


class ConocimientoGuionado:
    """`buscar(consulta, fuente)` con un comportamiento elegido.

    modo: "ok" | "vacio" | "transitorio" (falla `fallas` veces y después responde) | "entrada" |
          "permisos" | "desconocido" (KeyError con detalle interno).
    """

    def __init__(self, modo: str = "ok", fallas: int = 0):
        self.modo, self.fallas, self.pedidos = modo, fallas, []

    def buscar(self, consulta, fuente=None):
        self.pedidos.append((consulta, fuente))
        if self.modo == "transitorio" and len(self.pedidos) <= self.fallas:
            raise ErrorTransitorio("timeout de la base vectorial")
        if self.modo == "entrada":
            raise ErrorDeEntrada("consulta demasiado corta")
        if self.modo == "permisos":
            raise ErrorDePermisos("SELECT * FROM secretos; /srv/nubbix/db.sqlite")
        if self.modo == "desconocido":
            raise KeyError("columna_interna en /srv/nubbix/app.py línea 42")
        if self.modo == "vacio":
            return {"fragmentos": []}
        fuente = fuente or "hr_policies.md"
        return {"fragmentos": [{"id": f"{fuente}_{len(self.pedidos) - 1}", "texto": "14 días corridos"}]}
