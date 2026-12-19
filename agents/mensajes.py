"""Mensajes y textos fijos que comparten el loop a mano y los grafos."""

import json
import logging
import re

from src.llm import ToolCall
from src.prompts import cargar

log = logging.getLogger("mensajes")
_CITA = re.compile(r"[\w-]+\.md_\d+")

DERIVACION = ("No pude resolver esta consulta por un problema del sistema. "
              "Contactá a una persona de la mesa de ayuda para que la siga.")
FUERA_DE_ALCANCE = ("Sólo puedo ayudarte con consultas de Nubbix sobre HR, IT y Finance, y con los tickets de la mesa "
                    "de ayuda. ¿Tenés alguna consulta de esas áreas?")
RECHAZO = {"rechazado": True, "detalle": "El empleado no confirmó la creación. No se creó ningún ticket."}


def observacion(tc: ToolCall, contenido: dict) -> dict:
    """Mensaje `tool`: toda llamada recibe el suyo, aunque haya fallado."""
    return {"role": "tool", "tool_call_id": tc.id, "content": json.dumps(contenido, ensure_ascii=False)}


def quitar_citas_falsas(texto: str, fuentes: list[str]) -> str:
    """Saca de la respuesta las citas a fragmentos que el agente no recuperó."""
    falsas = set(_CITA.findall(texto)) - set(fuentes)
    if not falsas:
        return texto
    log.warning("citas inventadas, se quitan: %s", ", ".join(sorted(falsas)))

    def limpiar(m: re.Match) -> str:
        if not _CITA.search(m[0]):
            return m[0]
        buenas = [c for c in _CITA.findall(m[0]) if c not in falsas]
        return f"[{', '.join(buenas)}]" if buenas else ""

    return re.sub(r" +([.,;])", r"\1", re.sub(r"\[[^\]]*\]", limpiar, texto)).strip()


def reponer_citas(texto: str, partes: list[str]) -> str:
    """Agrega al final las citas de los especialistas que la síntesis perdió."""
    perdidas = [c for c in dict.fromkeys(_CITA.findall(" ".join(partes))) if c not in _CITA.findall(texto)]
    return f"{texto} [{', '.join(perdidas)}]" if perdidas else texto


def instruccion_cierre(motivo: str) -> dict:
    """Pide la respuesta final con lo que se sabe, después de que cortó una stopping rule."""
    return {"role": "system", "content": cargar("cierre")["sistema"].format(motivo=motivo.replace("_", " "))}
