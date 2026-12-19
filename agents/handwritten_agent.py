"""El loop ReAct escrito a mano, sin framework: razonar, actuar, observar.

Es el prototipo del que sale el grafo (`agents/grafo_agente.py`). Usa el mismo modelo, las mismas
herramientas y las mismas reglas, y sirve de referencia para comprobar que la migración no cambió
la trayectoria (`python -m evals.comparar migracion`).
"""

import time
from dataclasses import dataclass, field
from typing import Callable

from agents.herramientas import SENSIBLES, CajaDeHerramientas
from agents.mensajes import DERIVACION, RECHAZO, instruccion_cierre, observacion, quitar_citas_falsas
from src import trazas
from src.llm import LLMUnavailableError
from src.reglas import ERROR_DURO, MAX_PASOS, RESPUESTA, Reglas

FUSIBLE = 25  # techo físico del loop, por si una regla tuviera un bug


@dataclass
class ResultadoLoop:
    """Cómo terminó una ejecución y por dónde pasó."""

    respuesta: str = ""
    parada: str = ""
    pasos: int = 0
    costo_usd: float = 0.0
    herramientas: list[str] = field(default_factory=list)
    fuentes: list[str] = field(default_factory=list)


def correr_loop(consulta: str, llm, caja: CajaDeHerramientas, sistema: str, reglas: Reglas,
                confirmar: Callable[[str, dict], bool] = lambda _nombre, _args: False) -> ResultadoLoop:
    """Corre el agente hasta una respuesta o hasta que el código lo corte.

    Args:
        consulta: mensaje del empleado.
        llm: objeto con `.completar(mensajes, tools=...)`.
        caja: herramientas del agente.
        sistema: system prompt.
        reglas: stopping rules.
        confirmar: decide las acciones sensibles; por defecto las rechaza (fallar cerrado).
    """
    r = ResultadoLoop()
    mensajes = [{"role": "system", "content": sistema}, {"role": "user", "content": consulta}]
    firmas: list[str] = []
    inicio = time.monotonic()
    try:
        for _ in range(FUSIBLE):
            # 1. ¿Alguna stopping rule dice que paremos? Se evalúa antes de gastar.
            if motivo := reglas.evaluar(r.pasos, firmas, r.costo_usd, time.monotonic() - inicio):
                return _cerrar(r, llm, mensajes, motivo)

            # 2. Razonar: el modelo responde o propone herramientas.
            salida = llm.completar(mensajes, tools=caja.specs)
            r.pasos += 1
            r.costo_usd += salida.costo_usd
            mensajes.append(salida.mensaje)
            if not salida.tool_calls:
                r.respuesta, r.parada = quitar_citas_falsas(salida.texto, r.fuentes), RESPUESTA
                return r

            # 3. Actuar y observar: se ejecutan todas las llamadas del paso.
            hubo_error_duro = False
            for tc in salida.tool_calls:
                firmas.append(tc.firma)
                if tc.nombre in SENSIBLES and not confirmar(tc.nombre, caja.argumentos_finales(tc)):
                    mensajes.append(observacion(tc, RECHAZO))
                    continue
                resultado = caja.ejecutar(tc)
                r.herramientas.append(tc.nombre)
                r.fuentes += [f["id"] for f in resultado.contenido.get("fragmentos", [])]
                mensajes.append(observacion(tc, resultado.contenido))
                hubo_error_duro |= resultado.error_duro is not None

            # 4. Error duro: mensaje fijo, sin volver a consultar al modelo.
            if hubo_error_duro:
                r.respuesta, r.parada = DERIVACION, ERROR_DURO
                return r
        return _cerrar(r, llm, mensajes, MAX_PASOS)
    except LLMUnavailableError:
        r.respuesta, r.parada = DERIVACION, ERROR_DURO
        return r


def _cerrar(r: ResultadoLoop, llm, mensajes: list[dict], motivo: str) -> ResultadoLoop:
    """Una llamada más, sin herramientas, para responder con lo que se sabe."""
    with trazas.observar("cierre", "span", entrada=motivo):
        salida = llm.completar([*mensajes, instruccion_cierre(motivo)])
    r.pasos += 1
    r.costo_usd += salida.costo_usd
    r.respuesta, r.parada = quitar_citas_falsas(salida.texto, r.fuentes), motivo
    return r
