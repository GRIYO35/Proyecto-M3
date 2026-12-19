"""Nubbix Desk: corre una consulta de punta a punta, con su traza y las confirmaciones del empleado."""

import sqlite3
import uuid
from pathlib import Path
from typing import Callable

from langgraph.types import Command

from agents.dominios import OTROS
from agents.orquestador import construir_orquestador
from src import trazas
from src.config import Settings, get_settings
from src.reglas import ERROR_DURO, Reglas
from src.version import version_sistema

RECURSION_LIMIT = 50  # red de seguridad del framework; las que cortan de verdad son las stopping rules
MAX_CONSULTA = 2000
PENDIENTE = "confirmacion_pendiente"


def reglas_desde(cfg: Settings) -> Reglas:
    """Stopping rules según la configuración."""
    return Reglas(max_pasos=cfg.max_pasos_agente, max_costo_usd=cfg.max_costo_usd, max_segundos=cfg.max_segundos)


def abrir_checkpointer(ruta: Path):
    """Checkpointer en SQLite: una consulta pausada sobrevive al proceso."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    ruta.parent.mkdir(parents=True, exist_ok=True)
    return SqliteSaver(sqlite3.connect(ruta, check_same_thread=False))


class MesaDeAyuda:
    """El sistema armado para la sesión de un empleado."""

    def __init__(self, llm, conocimiento, mcp, checkpointer, cfg: Settings | None = None):
        cfg = cfg or get_settings()
        self.email = mcp.email
        self.usuario = trazas.seudonimo(mcp.email)
        self.version = version_sistema(getattr(llm, "modelo", "guionado"))
        self.grafo = construir_orquestador(llm, conocimiento, mcp, reglas_desde(cfg), cfg.max_pasos_consulta, checkpointer)

    def responder(self, consulta: str, decidir: Callable[[dict], str | None], etiquetas: list[str] | None = None,
                  metadata: dict | None = None, sesion: str | None = None) -> dict:
        """Responde una consulta.

        Args:
            consulta: texto del empleado.
            decidir: recibe la acción pendiente y devuelve "aprobar", "rechazar" o None (dejarla en pausa).
            etiquetas: etiquetas de la traza.
            metadata: datos extra de la traza.
            sesion: nombre de la conversación, para sumar su costo. Sin nombre, la consulta es su propia sesión.
                Sólo agrupa trazas: el sistema no recuerda las consultas anteriores.

        Returns:
            La salida de la consigna, más `thread_id` y, si quedó en pausa, `pending`.
        """
        consulta = (consulta or "").strip()
        if not consulta or len(consulta) > MAX_CONSULTA:
            raise ValueError(f"la consulta tiene que tener entre 1 y {MAX_CONSULTA} caracteres")
        # Un thread por consulta, atado al empleado: los resultados no se mezclan entre consultas.
        unico = uuid.uuid4().hex[:12]
        thread = f"{self.email}:{unico}"
        # El seudónimo adelante evita que dos empleados compartan una sesión por usar el mismo nombre.
        entrada = {"consulta": consulta, "sesion": f"{self.usuario}:{sesion or unico}", "resultados": [], "pasos": 0, "costo_usd": 0.0, "parada": None}
        return self._correr(entrada, consulta, thread, entrada["sesion"], decidir, etiquetas, metadata)

    def reanudar(self, thread: str, decision: str) -> dict:
        """Retoma una consulta en pausa con la decisión del empleado."""
        estado = self.grafo.get_state({"configurable": {"thread_id": thread}})
        if not thread.startswith(f"{self.email}:") or not estado.interrupts:
            raise ValueError("esa consulta no está pendiente para este empleado")
        reanudacion = Command(resume={i.id: decision for i in estado.interrupts})
        sesion = estado.values.get("sesion") or f"{self.usuario}:{thread.rsplit(':', 1)[-1]}"
        return self._correr(reanudacion, estado.values["consulta"], thread, sesion, lambda _: decision, ["reanudacion"], None)

    def _correr(self, entrada, consulta, thread, sesion, decidir, etiquetas, metadata) -> dict:
        config = {"configurable": {"thread_id": thread}, "recursion_limit": RECURSION_LIMIT}
        with trazas.traza("nubbix-desk", consulta, sesion, self.usuario, etiquetas, metadata, self.version) as t:
            s = self.grafo.invoke(entrada, config)
            pendientes = self.grafo.get_state(config).interrupts
            while pendientes:
                # Con especialistas en paralelo puede haber más de una pausa: cada una recibe su decisión.
                decisiones = {i.id: decidir(i.value) for i in pendientes}
                if None in decisiones.values():
                    break
                s = self.grafo.invoke(Command(resume=decisiones), config)
                pendientes = self.grafo.get_state(config).interrupts
            salida = self._salida(consulta, s, thread, t.trace_id, [i.value for i in pendientes])
            t.salida = {k: v for k, v in salida.items() if k != "thread_id"}  # el thread lleva el email
            trazas.etiquetar(t, *(f"ruta:{d}" for d in salida["route"]), f"parada:{salida['stop_reason']}")
            t.metadata |= {"ruta": salida["route"], "parada": salida["stop_reason"], "pasos": salida["steps"]}
        return salida

    @staticmethod
    def _salida(consulta: str, s: dict, thread: str, trace_id: str, pendientes: list[dict]) -> dict:
        resultados = s.get("resultados", [])
        salida = {
            "query": consulta,
            "route": [i["dominio"] for i in s.get("intenciones", [])] or ([] if s.get("parada") == ERROR_DURO else [OTROS]),
            "answer": s.get("respuesta", ""),
            "tools_used": [h for r in resultados for h in r["herramientas"]],
            "sources": sorted({f for r in resultados for f in r["fuentes"]}),
            "steps": s.get("pasos", 0),
            "stop_reason": PENDIENTE if pendientes else s.get("parada"),
            "cost_usd": round(s.get("costo_usd", 0.0), 6),
            "trace_id": trace_id,
            "thread_id": thread,
        }
        if pendientes:
            salida["pending"] = [a for p in pendientes for a in p["acciones"]]
            salida["answer"] = "Falta tu confirmación para crear el ticket. Todavía no se creó nada."
        return salida
