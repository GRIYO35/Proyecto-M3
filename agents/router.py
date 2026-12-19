"""Routing por intención: un clasificador multi-etiqueta cuya salida se valida como un contrato."""

from dataclasses import dataclass, field

from agents.dominios import DOMINIOS, OTROS
from src.llm import RespuestaLLM, _parsear
from src.prompts import cargar

_ESQUEMA = {"name": "ruteo", "strict": True, "schema": {
    "type": "object", "additionalProperties": False, "required": ["intenciones"], "properties": {
        "intenciones": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["dominio", "tarea"], "properties": {
                "dominio": {"type": "string", "enum": [*DOMINIOS, OTROS]},
                "tarea": {"type": "string"}}}}}}}


@dataclass
class Ruteo:
    """Intenciones ya validadas y lo que se descartó de la propuesta del modelo."""

    intenciones: list[dict]
    descartadas: list = field(default_factory=list)
    llm: RespuestaLLM | None = None


def validar_ruteo(propuesta: object) -> Ruteo:
    """Valida la salida del router antes de usarla.

    - Descarta dominios inexistentes e intenciones mal formadas.
    - Une las tareas de un dominio repetido.
    - Descarta "otros": si es lo único que hay, no queda ninguna intención y la consulta se
      responde como fuera de alcance (fallar cerrado).
    """
    propuestas = propuesta.get("intenciones") if isinstance(propuesta, dict) else None
    if not isinstance(propuestas, list):
        return Ruteo([], [propuesta])
    tareas: dict[str, str] = {}
    descartadas = []
    for p in propuestas:
        dominio, tarea = (p.get("dominio"), p.get("tarea")) if isinstance(p, dict) else (None, None)
        if not isinstance(dominio, str) or dominio not in DOMINIOS or not isinstance(tarea, str) or not tarea.strip():
            descartadas.append(p)
        else:
            tareas[dominio] = f"{tareas[dominio]} · {tarea}" if dominio in tareas else tarea
    return Ruteo([{"dominio": d, "tarea": t} for d, t in tareas.items()], descartadas)


def sistema_router() -> str:
    """System prompt del router, con la descripción de cada especialista."""
    especialistas = "\n".join(f"- {d.nombre}: {d.descripcion}" for d in DOMINIOS.values())
    return cargar("router")["sistema"].replace("{especialistas}", especialistas)


def rutear(llm, consulta: str) -> Ruteo:
    """Una llamada al modelo con salida estructurada, más la validación."""
    r = llm.completar([{"role": "system", "content": sistema_router()}, {"role": "user", "content": consulta}],
                      esquema=_ESQUEMA, max_tokens=400, nombre="router")
    ruteo = validar_ruteo(_parsear(r.texto))
    ruteo.llm = r
    return ruteo
