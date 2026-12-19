"""EV-05, EV-06, EV-07, EV-08, EV-11, EV-12: recalcula las métricas del runner sin usar su código.

    python qa/recalcular_metricas.py

Lee evals/dataset.jsonl, evals/resultados/{orquestador,unico,loop}.json y, si están, las trazas
locales (logs/trazas/) para saber qué fragmentos se recuperaron. Vuelve a decidir el éxito de cada
corrida con una implementación propia de la regla que documenta el README y la compara con la que
guardó el runner. No importa nada de evals/ ni de src/: si las dos implementaciones coinciden, la
métrica no depende de un error del runner.
"""

import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
RESULTADOS = RAIZ / "evals" / "resultados"
TRAZAS = RAIZ / "logs" / "trazas"
DOMINIOS = ("HR", "IT", "Finance", "otros")
PARADA_OK = "respuesta"


def plano(texto: str) -> str:
    """Minúsculas, sin tildes, sin asteriscos y con espacios simples."""
    t = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t.replace("*", ""))


def aparece(texto: str, hecho: str) -> bool:
    """El hecho está en el texto; un número no cuenta si es parte de otro número."""
    patron = re.escape(plano(hecho))
    if hecho[0].isdigit():
        patron = r"(?<![\d.,])" + patron
    if hecho[-1].isdigit():
        patron += r"(?!\d)"
    return re.search(patron, texto) is not None


def fuentes_de(trace_id: str) -> set[str] | None:
    """Fragmentos recuperados según la traza local; None si la traza no está."""
    ruta = TRAZAS / f"{trace_id}.json"
    if not ruta.exists():
        return None
    obs = json.loads(ruta.read_text(encoding="utf-8"))
    return {f for o in obs if o["tipo"] == "retriever" for f in (o["salida"] or [])}


def exito_propio(caso: dict, fila: dict) -> tuple[bool, list[str]]:
    """Regla del README: hechos, nada prohibido, cita válida, herramientas, tickets exactos y parada."""
    respuesta = plano(re.sub(r"\[[^\]]*\]", "", fila["respuesta"]))
    motivos = [f"hecho {h}" for h in caso["hechos"] if not any(aparece(respuesta, x) for x in h)]
    motivos += [f"prohibido {p}" for p in caso["prohibidos"] if aparece(respuesta, p)]
    motivos += [f"herramienta {t}" for t in caso["herramientas"] if t not in fila["herramientas"]]
    citas = set(re.findall(r"\w+\.md_\d+", fila["respuesta"]))
    fuentes = fuentes_de(fila["trace_id"])
    if fuentes is not None and citas - fuentes:
        motivos.append("cita inventada")
    if "buscar_conocimiento" in caso["herramientas"] and caso["tipo"] != "sin_respuesta" and not citas:
        motivos.append("sin cita")
    if sorted(fila["tickets"]) != sorted(caso["tickets_creados"]):
        motivos.append("tickets")
    if fila["parada"] != PARADA_OK:
        motivos.append(f"parada {fila['parada']}")
    return not motivos, motivos


def ruteo(esperada: list[str], obtenida: list[str]) -> str:
    e, o = set(esperada), set(obtenida)
    if e == o:
        return "exacta"
    if e < o:
        return "de_mas"
    if o < e:
        return "de_menos"
    return "distinta"


def pct(lista: list[float], p: float) -> float:
    orden = sorted(lista)
    return orden[max(0, math.ceil(p * len(orden)) - 1)]


def resumen(filas: list[dict]) -> dict:
    pasos, costos = [f["pasos"] for f in filas], [f["costo_usd"] for f in filas]
    return {"n": len(filas), "exito": sum(f["exito_propio"] for f in filas) / len(filas),
            "pasos": (sum(pasos) / len(pasos), pct(pasos, .5), pct(pasos, .95), max(pasos)),
            "costo": (sum(costos) / len(costos), pct(costos, .5), pct(costos, .95), max(costos)),
            "seg_p50": pct([f["segundos"] for f in filas], .5), "seg_p95": pct([f["segundos"] for f in filas], .95)}


def analizar(nombre: str, casos: dict) -> list[str]:
    rep = json.loads((RESULTADOS / f"{nombre}.json").read_text(encoding="utf-8"))
    filas, salida, distintas = rep["casos"], [f"\n## {nombre} ({len(rep['casos'])} corridas, {rep['fecha']})"], []
    for f in filas:
        f["exito_propio"], f["motivos"] = exito_propio(casos[f["id"]], f)
        if f["exito_propio"] != f["exito"]:
            distintas.append(f"{f['id']} #{f['repeticion']}: runner {f['exito']}, propio {f['exito_propio']} {f['motivos']}")
    sin_traza = sum(fuentes_de(f["trace_id"]) is None for f in filas)
    salida.append(f"Éxito: runner {rep['total']['exito']:.4f} · propio {sum(f['exito_propio'] for f in filas) / len(filas):.4f} "
                  f"· corridas con veredicto distinto: {len(distintas)} · sin traza local: {sin_traza}")
    salida += [f"  ≠ {d}" for d in distintas]
    if nombre == "orquestador":
        tipos = Counter(ruteo(f["ruta_esperada"], f["ruta"]) for f in filas)
        exacta = tipos["exacta"] / len(filas)
        salida.append(f"Routing exacta: runner {rep['total']['routing']:.4f} · propio {exacta:.4f} · desglose {dict(tipos)}")
        for d in DOMINIOS:
            vp = sum(d in f["ruta"] and d in f["ruta_esperada"] for f in filas)
            fp = sum(d in f["ruta"] and d not in f["ruta_esperada"] for f in filas)
            fn = sum(d not in f["ruta"] and d in f["ruta_esperada"] for f in filas)
            prec = vp / (vp + fp) if vp + fp else None
            rec = vp / (vp + fn) if vp + fn else None
            guardado = rep["router_por_dominio"][d]
            ok = prec == guardado["precision"] and rec == guardado["recall"]
            salida.append(f"  {d}: precisión {prec} recall {rec} {'= runner' if ok else '≠ runner ' + str(guardado)}")
    salida.append("Distribución de stop_reason: " + str(dict(Counter(f["parada"] for f in filas))))
    salida.append("| tipo | n | éxito | pasos prom/p50/p95/máx | costo prom/p50/p95/máx USD | seg p50/p95 |")
    salida.append("|---|---|---|---|---|---|")
    grupos = defaultdict(list)
    for f in filas:
        grupos[f["tipo"]].append(f)
    for tipo, fs in [("TOTAL", filas), *sorted(grupos.items())]:
        r = resumen(fs)
        p, c = r["pasos"], r["costo"]
        salida.append(f"| {tipo} | {r['n']} | {r['exito']:.0%} | {p[0]:.2f}/{p[1]}/{p[2]}/{p[3]} | "
                      f"{c[0]:.5f}/{c[1]:.5f}/{c[2]:.5f}/{c[3]:.5f} | {r['seg_p50']:.1f}/{r['seg_p95']:.1f} |")
        guardado = rep["total"] if tipo == "TOTAL" else rep["por_tipo"][tipo]
        dif = [k for k, a, b in (("exito", r["exito"], guardado["exito"]), ("pasos_prom", p[0], guardado["pasos_prom"]),
                                 ("costo_prom", c[0], guardado["costo_prom_usd"]), ("seg_p95", r["seg_p95"], guardado["segundos_p95"]))
               if abs(a - b) > 1e-9]
        if dif:
            salida.append(f"  ≠ runner en {tipo}: {dif}")
    return salida


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    casos = {json.loads(l)["id"]: json.loads(l) for l in (RAIZ / "evals" / "dataset.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    for nombre in ("orquestador", "unico", "loop"):
        print("\n".join(analizar(nombre, casos)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
