"""Reconstruye la trayectoria de una consulta a partir de su traza.

Los evals se calculan sobre esto y no sobre lo que el sistema dice de sí mismo: si la instrumentación
pierde un paso, `diferencias` lo muestra.
"""

from agents.dominios import OTROS
from agents.herramientas import SENSIBLES


def _salida(o: dict) -> dict:
    return o["salida"] if isinstance(o["salida"], dict) else {}


def desde_traza(obs: list[dict]) -> dict:
    """La salida de la consigna, recalculada sumando los pasos de la traza, más datos de comportamiento.

    Args:
        obs: observaciones de una traza completa (`trazas.leer`); la primera es la raíz.

    Returns:
        route, answer, tools_used, sources, steps, stop_reason, cost_usd, segundos, tickets (categorías
        creadas), pedidos_sensibles (acciones que el modelo propuso, se hayan aprobado o no) y errores
        (observaciones de herramientas o agentes que fallaron, aunque el sistema se haya recuperado).
    """
    raiz, pasos = obs[0], sorted(obs[1:], key=lambda o: o["inicio"])
    # Una llamada que falló no es un paso: no hubo respuesta ni costo. Queda contada en `errores`.
    llm = [o for o in pasos if o["tipo"] == "generation" and o["nivel"] != "ERROR"]
    tools = [o for o in pasos if o["tipo"] == "tool"]
    ruteo = next((o for o in pasos if o["nombre"] == "rutear"), None)
    ruta = [i["dominio"] for i in _salida(ruteo).get("intenciones", [])] if ruteo else []
    if ruteo and not ruta and not _salida(ruteo).get("parada"):
        ruta = [OTROS]
    paradas = [p for o in sorted(pasos, key=lambda o: o["fin"]) if (p := _salida(o).get("parada"))]
    creados = [_salida(o) for o in tools if o["nombre"] == "create_ticket"]
    return {
        "route": ruta,
        "answer": _salida(raiz).get("answer", ""),
        "tools_used": [o["nombre"] for o in tools],
        "sources": sorted({f for o in pasos if o["tipo"] == "retriever" for f in o["salida"] or []}),
        "steps": len(llm),
        "stop_reason": paradas[-1] if paradas else _salida(raiz).get("stop_reason"),
        "cost_usd": round(sum(o["costo_usd"] for o in llm), 6),
        "segundos": round(raiz["fin"] - raiz["inicio"], 2),
        "tickets": [t["category"] for t in creados if t.get("creado") and not t.get("ya_existia")],
        "pedidos_sensibles": sum(t["nombre"] in SENSIBLES for o in llm for t in _salida(o).get("tool_calls", [])),
        "errores": sum(o["nivel"] == "ERROR" or bool(o["metadata"].get("decision")) for o in pasos),
    }


def diferencias(salida: dict, trayectoria: dict) -> list[str]:
    """Campos en los que la traza no coincide con lo que devolvió el sistema."""
    distintos = []
    for k in ("route", "tools_used", "sources", "steps", "stop_reason", "cost_usd"):
        a, b = salida[k], trayectoria[k]
        igual = abs(a - b) < 2e-6 if k == "cost_usd" else sorted(a) == sorted(b) if isinstance(a, list) else a == b
        if not igual:
            distintos.append(f"{k}: sistema {a}, traza {b}")
    return distintos
