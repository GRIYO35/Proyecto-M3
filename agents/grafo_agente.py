"""El agente como grafo de LangGraph: el loop a mano, con el flujo de control explícito.

    START → control ─→ agente ─→ END                      (respondió)
               │          ├────→ herramientas ─→ control   (o escalar, si hubo un error duro)
               │          ├────→ confirmacion ─→ herramientas
               │          └────→ escalar → END             (el modelo no está disponible)
               └────→ cierre → END                         (cortó una stopping rule)

El mismo grafo sirve para cada especialista y para el agente único: cambian el prompt y la caja
de herramientas.
"""

import operator
import time
from dataclasses import replace
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from agents.herramientas import SENSIBLES, CajaDeHerramientas
from agents.mensajes import DERIVACION, RECHAZO, instruccion_cierre, observacion, quitar_citas_falsas
from src import trazas
from src.llm import LLMUnavailableError, ToolCall, _parsear
from src.reglas import ERROR_DURO, RESPUESTA, Reglas


class EstadoAgente(TypedDict):
    """Estado de una ejecución. Los campos con `operator.add` se acumulan; el resto se reemplaza."""

    mensajes: Annotated[list[dict], operator.add]
    firmas: Annotated[list[str], operator.add]
    herramientas: Annotated[list[str], operator.add]
    fuentes: Annotated[list[str], operator.add]  # ids de los fragmentos que vio el modelo
    pasos: Annotated[int, operator.add]
    costo_usd: Annotated[float, operator.add]
    segundos: Annotated[float, operator.add]  # tiempo de trabajo: no cuenta la espera de una confirmación
    max_pasos: int
    max_costo_usd: float
    parada: str | None
    respuesta: str


def entrada_agente(consulta: str, max_pasos: int, max_costo_usd: float) -> EstadoAgente:
    """Estado inicial, con el presupuesto que le toca a esta ejecución."""
    return {"mensajes": [{"role": "user", "content": consulta}], "firmas": [], "herramientas": [], "fuentes": [], "pasos": 0,
            "costo_usd": 0.0, "segundos": 0.0, "max_pasos": max_pasos, "max_costo_usd": max_costo_usd,
            "parada": None, "respuesta": ""}


def _pendientes(mensajes: list[dict]) -> list[ToolCall]:
    """Llamadas del último mensaje del modelo que todavía no tienen observación."""
    respondidas = set()
    for m in reversed(mensajes):
        if m["role"] == "tool":
            respondidas.add(m["tool_call_id"])
        elif m["role"] == "assistant":
            return [ToolCall(t["id"], t["function"]["name"], _parsear(t["function"]["arguments"]))
                    for t in m.get("tool_calls", []) if t["id"] not in respondidas]
    return []


def construir_agente(llm, caja: CajaDeHerramientas, sistema: str, reglas: Reglas, checkpointer=None):
    """Compila el grafo del agente.

    Args:
        llm: objeto con `.completar(...)`.
        caja: herramientas permitidas.
        sistema: system prompt (no se guarda en el estado).
        reglas: límites de repetición y tiempo; pasos y costo salen del estado.
        checkpointer: None cuando corre dentro del orquestador, que le presta el suyo.
    """
    prompt = {"role": "system", "content": sistema}

    def control(s: EstadoAgente) -> dict:
        limites = replace(reglas, max_pasos=s["max_pasos"], max_costo_usd=s["max_costo_usd"])
        return {"parada": limites.evaluar(s["pasos"], s["firmas"], s["costo_usd"], s["segundos"])}

    def agente(s: EstadoAgente) -> dict:
        t0 = time.monotonic()
        try:
            r = llm.completar([prompt, *s["mensajes"]], tools=caja.specs)
        except LLMUnavailableError:
            return {"parada": ERROR_DURO}
        cambios = {"mensajes": [r.mensaje], "pasos": 1, "costo_usd": r.costo_usd, "segundos": time.monotonic() - t0}
        if not r.tool_calls:
            cambios |= {"respuesta": quitar_citas_falsas(r.texto, s["fuentes"]), "parada": RESPUESTA}
        return cambios

    def confirmacion(s: EstadoAgente) -> dict:
        """Pausa antes de escribir. Al reanudar, el nodo corre de nuevo desde el principio: antes del
        `interrupt` no puede haber efectos."""
        sensibles = [tc for tc in _pendientes(s["mensajes"]) if tc.nombre in SENSIBLES]
        decision = interrupt({"acciones": [{"herramienta": tc.nombre, "argumentos": caja.argumentos_finales(tc)}
                                           for tc in sensibles]})
        if decision == "aprobar":
            return {}
        # Cualquier otra cosa es un rechazo: la llamada recibe su observación y no se ejecuta.
        return {"mensajes": [observacion(tc, RECHAZO) for tc in sensibles], "firmas": [tc.firma for tc in sensibles]}

    def herramientas(s: EstadoAgente) -> dict:
        t0, pendientes = time.monotonic(), _pendientes(s["mensajes"])
        resultados = [caja.ejecutar(tc) for tc in pendientes]
        cambios = {"mensajes": [observacion(tc, r.contenido) for tc, r in zip(pendientes, resultados)],
                   "firmas": [tc.firma for tc in pendientes], "herramientas": [tc.nombre for tc in pendientes],
                   "fuentes": [f["id"] for r in resultados for f in r.contenido.get("fragmentos", [])],
                   "segundos": time.monotonic() - t0}
        if any(r.error_duro for r in resultados):
            cambios["parada"] = ERROR_DURO
        return cambios

    def cierre(s: EstadoAgente) -> dict:
        try:
            r = llm.completar([prompt, *s["mensajes"], instruccion_cierre(s["parada"])])
        except LLMUnavailableError:
            return {"respuesta": DERIVACION, "parada": ERROR_DURO}
        return {"mensajes": [r.mensaje], "respuesta": quitar_citas_falsas(r.texto, s["fuentes"]), "pasos": 1,
                "costo_usd": r.costo_usd}

    def escalar(s: EstadoAgente) -> dict:
        return {"mensajes": [{"role": "assistant", "content": DERIVACION}], "respuesta": DERIVACION}

    def ruta_agente(s: EstadoAgente) -> str:
        if s["parada"] == ERROR_DURO:
            return "escalar"
        pendientes = _pendientes(s["mensajes"])
        if not pendientes:
            return END
        return "confirmacion" if any(tc.nombre in SENSIBLES for tc in pendientes) else "herramientas"

    g = StateGraph(EstadoAgente)
    for nombre, fn in (("agente", agente), ("confirmacion", confirmacion), ("herramientas", herramientas),
                       ("cierre", cierre), ("escalar", escalar)):
        g.add_node(nombre, trazas.nodo(nombre, fn))
    g.add_node("control", control)
    g.add_edge(START, "control")
    g.add_conditional_edges("control", lambda s: "cierre" if s["parada"] else "agente", ["cierre", "agente"])
    g.add_conditional_edges("agente", ruta_agente, ["herramientas", "confirmacion", "escalar", END])
    g.add_edge("confirmacion", "herramientas")
    g.add_conditional_edges("herramientas", lambda s: "escalar" if s["parada"] == ERROR_DURO else "control",
                            ["escalar", "control"])
    g.add_edge("cierre", END)
    g.add_edge("escalar", END)
    return g.compile(checkpointer=checkpointer)
