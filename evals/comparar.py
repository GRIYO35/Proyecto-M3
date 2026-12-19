"""Informes sobre corridas ya guardadas del runner.

    python -m evals.comparar arquitecturas   # orquestador contra agente único
    python -m evals.comparar migracion       # loop a mano contra el mismo agente en LangGraph
    python -m evals.comparar sesiones        # de la conversación más cara al paso que la explica
"""

import argparse
import json
import sys
from collections import Counter, defaultdict

from evals.metricas import resumir
from evals.runner import RESULTADOS
from src import trazas


def _leer(arquitectura: str) -> dict:
    return json.loads((RESULTADOS / f"{arquitectura}.json").read_text(encoding="utf-8"))


def arquitecturas(orquestador: dict, unico: dict) -> str:
    """Éxito, pasos, costo y latencia, separando las consultas que cruzan dominios."""
    lineas = ["| grupo | arquitectura | éxito e2e | pasos prom | costo prom USD | costo por éxito USD | p50 s |",
              "|---|---|---|---|---|---|---|"]
    grupos = {"todas": lambda f: True, "un dominio o ninguno": lambda f: not f["tipo"].startswith("cruce"),
              "cruce": lambda f: f["tipo"].startswith("cruce")}
    for grupo, filtro in grupos.items():
        for nombre, rep in (("orquestador", orquestador), ("agente único", unico)):
            filas = [f for f in rep["casos"] if filtro(f)]
            r = resumir(filas)
            por_exito = f"{r['costo_por_exito_usd']:.5f}" if r["costo_por_exito_usd"] else "—"
            lineas.append(f"| {grupo} ({len(filas)}) | {nombre} | {r['exito']:.0%} | {r['pasos_prom']:.1f} | "
                          f"{r['costo_prom_usd']:.5f} | {por_exito} | {r['segundos_p50']:.1f} |")
    return "\n".join(lineas)


def migracion(loop: dict, grafo: dict) -> str:
    """Compara la trayectoria más frecuente de cada caso: herramientas en orden, pasos y motivo de parada."""
    def frecuentes(reporte: dict) -> dict[str, str]:
        vistas = defaultdict(Counter)
        for f in reporte["casos"]:
            vistas[f["id"]][f"{' → '.join(f['herramientas']) or 'sin herramientas'}, {f['pasos']} pasos, {f['parada']}"] += 1
        return {caso: c.most_common(1)[0][0] for caso, c in vistas.items()}

    a_mano, en_grafo = frecuentes(loop), frecuentes(grafo)
    distintos = [(i, t, en_grafo[i]) for i, t in a_mano.items() if t != en_grafo[i]]
    n = len(a_mano)
    return "\n".join([f"Misma trayectoria en {n - len(distintos)} de {n} casos."]
                     + [f"- {i}: loop {a} · grafo {b}" for i, a, b in distintos])


def sesiones(reporte: dict, cuantas: int = 5) -> str:
    """Las conversaciones más caras y, de la primera, el turno y el paso que concentran el costo."""
    lineas = ["| conversación | turnos | pasos | costo USD | segundos | resuelta |", "|---|---|---|---|---|---|"]
    lineas += [f"| {s['sesion']} | {s['turnos']} | {s['pasos']} | {s['costo_usd']:.5f} | {s['segundos']:.1f} | {'sí' if s['exito'] else 'no'} |"
               for s in reporte["sesiones"][:cuantas]]
    cara = reporte["sesiones"][0]
    turnos = sorted((f for f in reporte["casos"] if f["sesion"] == cara["sesion"]), key=lambda f: -f["costo_usd"])
    lineas.append(f"\nLa más cara es {cara['sesion']}. Sus turnos:")
    lineas += [f"- {f['id']}: USD {f['costo_usd']:.5f} ({f['costo_usd'] / cara['costo_usd']:.0%}), {f['pasos']} pasos, "
               f"ruta {' + '.join(f['ruta'])}, traza {f['trace_id']}" for f in turnos]
    try:
        llm = [o for o in trazas.leer(turnos[0]["trace_id"]) if o["tipo"] == "generation"]
    except FileNotFoundError:
        return "\n".join([*lineas, "\nLa traza de ese turno no está en logs/trazas/: se puede abrir en Langfuse."])
    paso = max(llm, key=lambda o: o["costo_usd"])
    lineas.append(f"\nPaso más caro de {turnos[0]['id']}: {paso['nombre']}, {paso['tokens_entrada']} tokens de entrada y "
                  f"{paso['tokens_salida']} de salida, USD {paso['costo_usd']:.5f}.\n\n{trazas.arbol(turnos[0]['trace_id'])}")
    return "\n".join(lineas)


def main() -> int:
    """CLI de comparación."""
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("que", choices=["arquitecturas", "migracion", "sesiones"])
    que = p.parse_args().que
    if que == "sesiones":
        print(sesiones(_leer("orquestador")))
    elif que == "arquitecturas":
        print(arquitecturas(_leer("orquestador"), _leer("unico")))
    else:
        print(migracion(_leer("loop"), _leer("unico")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
