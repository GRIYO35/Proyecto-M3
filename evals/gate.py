"""Gate de regresión: decide si una versión nueva se puede desplegar, comparándola con la línea de base.

    python -m evals.runner --salida evals/resultados/candidatas/mi-cambio.json
    python -m evals.gate evals/resultados/candidatas/mi-cambio.json

Los criterios están en evals/gate.yaml. Sale con código 0 si pasa, 1 si no pasa y 2 si las corridas no
se pueden comparar: sirve tal cual en integración continua. No llama al modelo.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from evals.runner import RESULTADOS, armar_reporte
from src.config import ROOT

CRITERIOS = ROOT / "evals" / "gate.yaml"
DIMENSIONES = (("ruta", "ruta"), ("herramientas", "herramientas"), ("parada", "parada"))


def rutas_frecuentes(reporte: dict) -> dict[str, tuple]:
    """La ruta más repetida de cada caso."""
    vistas = defaultdict(Counter)
    for f in reporte["casos"]:
        vistas[f["id"]][tuple(sorted(f["ruta"]))] += 1
    return {caso: c.most_common(1)[0][0] for caso, c in vistas.items()}


def metricas(reporte: dict, base: dict) -> dict[str, float]:
    """Todas las métricas que puede mirar el gate, en un solo diccionario."""
    antes, ahora = rutas_frecuentes(base), rutas_frecuentes(reporte)
    return {**reporte["total"], **reporte["total_sesiones"], **reporte["comportamiento"],
            "cambios_de_ruta": sum(antes[c] != ahora[c] for c in antes)}


def evaluar(candidata: dict, base: dict, criterios: dict) -> list[dict]:
    """Aplica cada criterio. Devuelve una fila por criterio, con `pasa`.

    Si el dataset creció desde la línea de base, compara sólo los casos que están en las dos corridas.

    Raises:
        ValueError: a la candidata le faltan casos o es de otra arquitectura, o un criterio es inválido.
    """
    comunes = {(f["id"], f["repeticion"]) for f in base["casos"]}
    filas = [f for f in candidata["casos"] if (f["id"], f["repeticion"]) in comunes]
    if len(filas) != len(comunes) or candidata["arquitectura"] != base["arquitectura"]:
        raise ValueError("no se pueden comparar: a la candidata le faltan casos o repeticiones, o cambia la arquitectura")
    if len(filas) < len(candidata["casos"]):
        candidata = armar_reporte(filas, {"arquitectura": candidata["arquitectura"]})
    m_base, m_cand = metricas(base, base), metricas(candidata, base)
    filas = []
    for familia, reglas in criterios.items():
        for metrica, regla in reglas.items():
            if metrica not in m_base or len(regla) != 1:
                raise ValueError(f"criterio inválido: {familia}.{metrica}")
            (tipo, margen), antes, ahora = next(iter(regla.items())), m_base[metrica], m_cand[metrica]
            limites = {"baja_max": antes - margen, "sube_max": antes + margen, "sube_max_pct": antes * (1 + margen), "tope": margen}
            if tipo not in limites:
                raise ValueError(f"criterio inválido: {familia}.{metrica}: {tipo}")
            limite, tolerancia = limites[tipo], 1e-9
            pasa = ahora >= limite - tolerancia if tipo == "baja_max" else ahora <= limite + tolerancia
            filas.append({"familia": familia, "metrica": metrica, "base": antes, "candidata": ahora,
                          "limite": limite, "signo": "≥" if tipo == "baja_max" else "≤", "pasa": pasa})
    return filas


def primer_cambio(candidata: dict, base: dict) -> list[str]:
    """Para cada corrida que antes salía bien y ahora falla, el primer paso distinto y las dos trazas para abrir."""
    anteriores = {(f["id"], f["repeticion"]): f for f in base["casos"]}
    lineas = []
    for f in candidata["casos"]:
        antes = anteriores.get((f["id"], f["repeticion"]))
        if not antes or f["exito"] or not antes["exito"]:
            continue
        paso = next((f"{n}: {antes[k]} → {f[k]}" for n, k in DIMENSIONES if antes[k] != f[k]), "mismo camino, otra respuesta")
        lineas.append(f"- {f['id']} #{f['repeticion']} · {paso} · {'; '.join(f['fallas'])}\n"
                      f"  base {antes['trace_id']} · candidata {f['trace_id']}")
    return lineas


def _fmt(metrica: str, v: float) -> str:
    if metrica in ("exito", "routing", "trayectoria", "exito_sesion"):
        return f"{v:.1%}"
    return f"{v:.5f}" if metrica.endswith("usd") else f"{v:.2f}".rstrip("0").rstrip(".")


def main(argv: list[str] | None = None) -> int:
    """Imprime el veredicto y, si no pasa, por dónde empezar a mirar."""
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("candidata", type=Path)
    p.add_argument("--base", type=Path, default=RESULTADOS / "orquestador.json", help="línea de base aprobada")
    args = p.parse_args(argv)
    try:
        candidata, base = (json.loads(r.read_text(encoding="utf-8")) for r in (args.candidata, args.base))
        filas = evaluar(candidata, base, yaml.safe_load(CRITERIOS.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    if nuevas := len(candidata["casos"]) - len(base["casos"]):
        print(f"{nuevas} corridas son de casos que la línea de base no tiene: quedan fuera de la comparación.\n")
    print("| familia | métrica | base | candidata | límite | |\n|---|---|---|---|---|---|")
    for f in filas:
        base_, cand, lim = (_fmt(f["metrica"], f[k]) for k in ("base", "candidata", "limite"))
        print(f"| {f['familia']} | {f['metrica']} | {base_} | {cand} | {f['signo']} {lim} | {'✓' if f['pasa'] else '✗'} |")
    frenan = [f["metrica"] for f in filas if not f["pasa"]]
    print(f"\n{'NO PASA: ' + ', '.join(frenan) if frenan else 'PASA'}")
    if cambios := primer_cambio(candidata, base):
        print("\nCorridas que antes se resolvían y ahora no:\n" + "\n".join(cambios))
    return 1 if frenan else 0


if __name__ == "__main__":
    sys.exit(main())
