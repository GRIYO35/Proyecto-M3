"""Arma qa/REPORTE_QA_M3.md: encabezado (secciones 1-3) + detalle de todas las pruebas + cierre (5-7).

    python qa/armar_reporte.py      # escribe el reporte y muestra el conteo por estado y severidad

Cuando una prueba aparece en dos archivos (una versión sin costo BLOQUEADA y otra [REAL]),
queda la del archivo de pruebas reales.
"""

import re
import sys
from collections import Counter
from pathlib import Path

QA = Path(__file__).resolve().parent
ARCHIVOS = ["resultados_fase3_4.md", "resultados_fase5_6.md", "resultados_fase9_10.md",
            "resultados_fases_0_1_2_reales_11_12_13.md"]  # el último gana en los repetidos
FASES = {"RC": (0, "Reconocimiento"), "IN": (1, "Instalación desde cero"), "HG": (2, "Higiene y credenciales"),
         "HA": (3, "Agente a mano"), "LG": (4, "Grafo LangGraph"), "RT": (5, "Router y especialistas"),
         "MC": (6, "Server MCP"), "HL": (7, "Human-in-the-loop"), "LF": (8, "Trazabilidad en Langfuse"),
         "DS": (9, "Dataset de evaluación"), "EV": (10, "Runner de evals y métricas"),
         "OU": (11, "Formato de salida y CLI"), "RM": (12, "README y consistencia"), "XC": (13, "Extra credits")}


def bloques(texto: str):
    partes = re.split(r"(?m)^(?=### )", texto)
    for p in partes[1:]:
        p = re.split(r"(?m)^(?:## |---\s*$)", p)[0].rstrip() + "\n"
        m = re.match(r"### ([A-Z]{2})-(\d+|[A-Z]+)", p)
        if m:
            yield m.group(1), m.group(2), p


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    elegidos = {}
    for nombre in ARCHIVOS:
        for pre, num, b in bloques((QA / nombre).read_text(encoding="utf-8")):
            elegidos[(pre, num, b.splitlines()[0].split("—")[0].strip())] = b
    orden = sorted(elegidos, key=lambda k: (FASES[k[0]][0], int(k[1]) if k[1].isdigit() else 999, k[2]))
    salida, fase, estados, severidades = [], None, Counter(), Counter()
    for k in orden:
        if FASES[k[0]][0] != fase:
            fase = FASES[k[0]][0]
            salida.append(f"\n### Fase {fase} — {FASES[k[0]][1]}\n")
        b = elegidos[k]
        b = re.sub(r"(?m)^### ", "#### ", b, count=1)
        salida.append(b)
        est = re.search(r"\*\*Estado:\*\*\s*(PASA|FALLA|PARCIAL|N/A|BLOQUEADA)", b)
        est = est.group(1) if est else "?"
        estados[est] += 1
        if est in ("FALLA", "PARCIAL"):
            sev = re.search(r"Severidad[^:]*:\*\*\s*(🔴|🟠|🟡)", b) or re.search(r"(🔴|🟠|🟡)", b)
            severidades[sev.group(1) if sev else "?"] += 1
    reporte = ((QA / "encabezado_reporte.md").read_text(encoding="utf-8") + "".join(salida)
               + (QA / "cierre_reporte.md").read_text(encoding="utf-8"))
    (QA / "REPORTE_QA_M3.md").write_text(reporte, encoding="utf-8")
    print("bloques:", len(orden), dict(estados), "| severidad de FALLA+PARCIAL:", dict(severidades))
    for k in orden:
        b = elegidos[k]
        est = re.search(r"\*\*Estado:\*\*\s*(FALLA|PARCIAL)", b)
        if est:
            sev = re.search(r"Severidad[^:]*:\*\*\s*(🔴|🟠|🟡)", b) or re.search(r"(🔴|🟠|🟡)", b)
            print(f"  {sev.group(1) if sev else '?'} {est.group(1):8} {b.splitlines()[0][4:110]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
