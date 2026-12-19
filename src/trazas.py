"""Trazas: cada consulta queda navegable de punta a punta, en un JSON local y en Langfuse.

Jerarquía: sesión (una conversación) > traza (una consulta) > agente > nodo > generation (LLM) / tool / retriever.
- Local, siempre: `logs/trazas/<trace_id>.json`.
- Langfuse, si están LANGFUSE_PUBLIC_KEY y LANGFUSE_SECRET_KEY: el mismo árbol y el mismo trace_id.

La observación actual viaja en una ContextVar, que LangGraph propaga a los especialistas en
paralelo. Fuera de una traza, `observar` no registra nada.

El empleado figura con un seudónimo: las trazas salen a un servicio externo y las lee más gente que la base.
"""

import hashlib
import hmac
import json
import logging
import os
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Iterator

from src.config import LOGS_DIR

log = logging.getLogger("trazas")
TRAZAS_DIR = LOGS_DIR / "trazas"
_MARCAS = {"agent": "◆", "span": "·", "generation": "✦", "tool": "⚙", "chain": "·", "retriever": "⌕"}


def langfuse_activo() -> bool:
    """True si hay credenciales y TRAZAS no es "local"."""
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")) and os.getenv("TRAZAS") != "local"


def seudonimo(email: str) -> str:
    """Identificador estable de un empleado que no muestra su email.

    Es un HMAC: sin SEUDONIMO_CLAVE, quien conozca los emails puede recalcularlo.
    """
    clave = os.getenv("SEUDONIMO_CLAVE") or "nubbix-desk"
    return "emp_" + hmac.new(clave.encode(), email.strip().lower().encode(), hashlib.sha256).hexdigest()[:12]


def _langfuse():
    from langfuse import get_client

    return get_client()


@dataclass
class Observacion:
    """Un paso de la traza."""

    nombre: str
    tipo: str
    trace_id: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    padre_id: str | None = None
    inicio: float = field(default_factory=time.time)
    fin: float | None = None
    entrada: Any = None
    salida: Any = None
    metadata: dict = field(default_factory=dict)
    nivel: str = "DEFAULT"  # DEFAULT | WARNING | ERROR, los niveles de Langfuse
    estado: str | None = None
    modelo: str | None = None
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0.0

    def registrar_llm(self, r) -> None:
        """Guarda modelo, tokens, costo y qué herramientas pidió el modelo."""
        self.modelo, self.costo_usd = r.modelo, r.costo_usd
        self.tokens_entrada, self.tokens_salida = r.tokens_entrada, r.tokens_salida
        self.salida = {"texto": r.texto, "tool_calls": [{"nombre": t.nombre, "argumentos": t.argumentos}
                                                        for t in r.tool_calls]}

    def registrar_herramienta(self, r) -> None:
        """Guarda la observación que vio el modelo y lo que decidió el triage."""
        self.salida = r.contenido
        self.metadata.update(decision=r.decision, intentos=r.intentos, errores=r.errores)
        if r.decision:
            self.nivel = "ERROR" if r.error_duro else "WARNING"
            self.estado = r.errores[-1]


_actual: ContextVar[Observacion | None] = ContextVar("observacion_actual", default=None)
_abiertas: dict[str, list[Observacion]] = {}
_cerrojo = threading.Lock()


def _json(x: Any) -> Any:
    return json.loads(json.dumps(x, ensure_ascii=False, default=str))


@contextmanager
def _abrir(o: Observacion, espejo=None) -> Iterator[Observacion]:
    """Hace de `o` la observación actual y la cierra (también en Langfuse) pase lo que pase."""
    token = _actual.set(o)
    lf = espejo.__enter__() if espejo else None
    try:
        yield o
    except BaseException as e:
        if type(e).__name__ == "GraphInterrupt":
            o.nivel, o.estado = "WARNING", "pausa: esperando la confirmación del empleado"
        else:
            o.nivel, o.estado = "ERROR", f"{type(e).__name__}: {e}"
        raise
    finally:
        o.fin = time.time()
        if lf is not None:
            extra = {}
            if o.tipo == "generation":
                extra = {"model": o.modelo, "cost_details": {"total": o.costo_usd},
                         "usage_details": {"input": o.tokens_entrada, "output": o.tokens_salida}}
            try:
                lf.update(output=_json(o.salida), metadata=_json(o.metadata), level=o.nivel,
                          status_message=o.estado, **extra)
            finally:
                espejo.__exit__(None, None, None)
        _actual.reset(token)


@contextmanager
def traza(nombre: str, entrada: Any, sesion: str, usuario: str, etiquetas: list[str] | None = None,
          metadata: dict | None = None, version: str | None = None) -> Iterator[Observacion]:
    """Abre la traza de una consulta; todo lo observado adentro queda anidado.

    Args:
        nombre: nombre de la traza.
        entrada: la consulta.
        sesion: la conversación; todas sus consultas la comparten.
        usuario: seudónimo del empleado (ver `seudonimo`).
        etiquetas: para filtrar (por ejemplo "evals").
        metadata: datos extra, como el id del caso.
        version: versión del sistema, para comparar despliegues.
    """
    metadata = dict(metadata or {})
    raiz = Observacion(nombre, "agent", entrada=entrada,
                       metadata={**metadata, "sesion": sesion, "usuario": usuario, "etiquetas": etiquetas or [], "version": version})
    activo = langfuse_activo()
    espejo = _langfuse().start_as_current_observation(as_type="agent", name=nombre, input=_json(entrada)) if activo else None
    try:
        with _abrir(raiz, espejo):
            raiz.trace_id = (_langfuse().get_current_trace_id() if activo else None) or uuid.uuid4().hex
            with _cerrojo:
                _abiertas[raiz.trace_id] = [raiz]
            if activo:
                from langfuse import propagate_attributes

                with propagate_attributes(session_id=sesion, user_id=usuario, tags=etiquetas or [], trace_name=nombre, version=version,
                                          metadata={k: str(v)[:200] for k, v in metadata.items()}):
                    yield raiz
            else:
                yield raiz
    finally:
        _guardar(raiz)


@contextmanager
def observar(nombre: str, tipo: str = "span", entrada: Any = None, modelo: str | None = None) -> Iterator[Observacion]:
    """Abre una observación hija de la actual."""
    padre = _actual.get()
    if padre is None:
        yield Observacion(nombre, tipo)
        return
    o = Observacion(nombre, tipo, padre.trace_id, padre_id=padre.id, entrada=_json(entrada), modelo=modelo)
    with _cerrojo:
        _abiertas.setdefault(o.trace_id, []).append(o)
    espejo = _langfuse().start_as_current_observation(as_type=tipo, name=nombre, input=o.entrada) if langfuse_activo() else None
    with _abrir(o, espejo):
        yield o


def etiquetar(raiz: Observacion, *etiquetas: str) -> None:
    """Agrega a la traza etiquetas que recién se conocen al final: la ruta y el motivo de parada."""
    raiz.metadata["etiquetas"] = todas = [*raiz.metadata["etiquetas"], *etiquetas]
    if langfuse_activo():
        from langfuse import propagate_attributes

        with propagate_attributes(tags=todas):  # se escriben en la observación abierta, que es la raíz
            pass


def nodo(nombre: str, fn, tipo: str = "span"):
    """Envuelve un nodo del grafo: registra lo que cambió en el estado."""

    def envuelto(estado):
        with observar(nombre, tipo) as o:
            cambios = fn(estado)
            o.salida = {k: v for k, v in cambios.items() if k != "mensajes"}
            return cambios

    return envuelto


def puntuar(trace_id: str, nombre: str, valor: bool | float) -> None:
    """Agrega un score a una traza de Langfuse (sin credenciales no hace nada)."""
    if langfuse_activo():
        _langfuse().create_score(trace_id=trace_id, name=nombre, value=float(valor),
                                 data_type="BOOLEAN" if isinstance(valor, bool) else "NUMERIC")


def vaciar() -> None:
    """Manda lo pendiente a Langfuse antes de terminar el proceso."""
    if langfuse_activo():
        _langfuse().flush()


def _guardar(raiz: Observacion) -> None:
    """Escribe la traza local. Un error de disco se avisa, no rompe la consulta."""
    with _cerrojo:
        obs = _abiertas.pop(raiz.trace_id, [raiz])
    try:
        TRAZAS_DIR.mkdir(parents=True, exist_ok=True)
        (TRAZAS_DIR / f"{raiz.trace_id}.json").write_text(
            json.dumps([_json(vars(o)) for o in obs], ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:
        log.warning("no se pudo guardar la traza %s: %s", raiz.trace_id, e)


def leer(trace_id: str) -> list[dict]:
    """Las observaciones de una traza local; la primera es la raíz."""
    return json.loads((TRAZAS_DIR / f"{trace_id}.json").read_text(encoding="utf-8"))


def arbol(trace_id: str) -> str:
    """La traza local dibujada en texto: tiempos, herramientas, tokens y costo por paso."""
    obs = leer(trace_id)
    t0 = min(o["inicio"] for o in obs)
    hijos: dict[str | None, list[dict]] = {}
    for o in sorted(obs, key=lambda o: o["inicio"]):
        hijos.setdefault(o["padre_id"], []).append(o)
    lineas: list[str] = []

    def visitar(o: dict, nivel: int) -> None:
        detalle = ""
        if o["tipo"] == "generation":
            pedidas = ", ".join(t["nombre"] for t in (o["salida"] or {}).get("tool_calls", []))
            detalle = f"{o['tokens_entrada']}+{o['tokens_salida']} tok ${o['costo_usd']:.5f} → {pedidas or 'responde'}"
        elif o["tipo"] in ("tool", "retriever"):
            detalle = json.dumps(o["entrada"], ensure_ascii=False)[:90]
        marca = {"ERROR": " ✗", "WARNING": " ⚠"}.get(o["nivel"], "")
        titulo = f"{'  ' * nivel}{_MARCAS.get(o['tipo'], '·')} {o['nombre']}{marca}"
        lineas.append(f"{titulo:<40} {o['inicio'] - t0:6.2f}s +{(o['fin'] or o['inicio']) - o['inicio']:5.2f}s  {detalle}".rstrip())
        if o["estado"]:
            lineas.append(f"{'  ' * (nivel + 2)}{o['estado']}")
        for h in hijos.get(o["id"], []):
            visitar(h, nivel + 1)

    for o in hijos.get(None, []):
        visitar(o, 0)
    return "\n".join(lineas)
