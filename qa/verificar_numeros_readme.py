"""EV-17: cada número del README contra los resultados guardados en evals/resultados/.

    python qa/verificar_numeros_readme.py

Regenera las tablas con el código del runner y busca cada afirmación numérica del texto. Imprime
OK o DIFERENCIA por afirmación y termina con código 1 si alguna no coincide.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from evals.comparar import arquitecturas  # noqa: E402
from evals.runner import tabla  # noqa: E402

R = RAIZ / "evals" / "resultados"
README = (RAIZ / "README.md").read_text(encoding="utf-8")
resultados: list[tuple[bool, str]] = []


def leer(ruta: str) -> dict:
    return json.loads((R / ruta).read_text(encoding="utf-8"))


def chequear(ok: bool, que: str) -> None:
    resultados.append((ok, que))


def en_readme(texto: str) -> bool:
    return texto in README


def tabla_en_readme(generada: str, nombre: str) -> None:
    faltan = [l for l in generada.splitlines() if l not in README]
    chequear(not faltan, f"tabla {nombre}" + (f": filas que no coinciden {faltan}" if faltan else ""))


def pct(x: float) -> str:
    return f"{x:.0%}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    o, u, lo = leer("orquestador.json"), leer("unico.json"), leer("loop.json")
    tabla_en_readme(tabla(o), "Evaluación (orquestador por grupo)")
    tabla_en_readme(arquitecturas(o, u), "¿Se justifica el grafo?")

    to, tu = o["total"], u["total"]
    chequear(pct(to["routing"]) == "98%" and pct(to["exito"]) == "92%" and f"{to['pasos_prom']:.1f}" == "3.2"
             and f"{to['costo_prom_usd']:.4f}" == "0.0014", "encabezado: routing 98%, éxito 92%, 3,2 pasos, USD 0,0014")
    chequear(pct(tu["exito"]) == "81%", "encabezado: agente único 81%")
    chequear(abs(tu["costo_prom_usd"] / to["costo_prom_usd"] - 2 / 3) < 0.04, "encabezado: el único cuesta un tercio menos")
    chequear(pct(to["trayectoria"]) == "90%", "trayectoria correcta 90%")
    chequear(round(o["router_por_dominio"]["Finance"]["recall"] * 100) == 93
             and all(o["router_por_dominio"][d][k] == 1.0 for d in ("HR", "IT", "otros") for k in ("precision", "recall"))
             and o["router_por_dominio"]["Finance"]["precision"] == 1.0, "precisión/recall 100% salvo recall Finance 93%")
    chequear(round((to["costo_prom_usd"] / tu["costo_prom_usd"] - 1) * 100) == 50 and en_readme("Cuesta 50% más"), "el orquestador cuesta 50% más")
    chequear(f"{to['segundos_p50'] - tu['segundos_p50']:.1f}" == "1.3" and en_readme("tarda 1,3 segundos más"), "tarda 1,3 segundos más (p50)")
    cruce = lambda r: sum(f["exito"] for f in r["casos"] if len(f["ruta_esperada"]) > 1)
    chequear(cruce(o) == 13 and cruce(u) == 15 and en_readme("13 de 18 contra 15 de 18"), f"cruces: 13 de 18 contra 15 de 18 ({cruce(o)}, {cruce(u)})")


    casos = [json.loads(l) for l in (RAIZ / "evals" / "dataset.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    part = Counter(c["particion"] for c in casos)
    chequear(part["dev"] == 31 and part["holdout"] == 17 and en_readme("31 casos `dev`"), "31 dev y 17 holdout")
    chequear(len(casos) == 48 and en_readme("48 casos"), "48 casos")
    conv = [json.loads(l) for l in (RAIZ / "evals" / "conversaciones.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    largos = {len(c["turnos"]) for c in conv}
    chequear(len(conv) == 17 and min(largos) == 2 and max(largos) == 4, "17 conversaciones de 2 a 4 turnos")

    for nombre, rep in (("orquestador", o), ("agente único", u)):
        z = rep["total_sesiones"]
        fila = f"| {nombre} | {z['exito_sesion']:.0%} | {z['costo_sesion_prom_usd']:.5f} | {z['costo_sesion_p95_usd']:.5f} | {z['costo_sesion_max_usd']:.5f} |"
        chequear(en_readme(fila), f"tabla costo por sesión, fila {nombre}: {fila}")
    base_hoy = leer("historial/etiquetas_marcos_prompts_anteriores/orquestador.json")
    bu = leer("historial/etiquetas_marcos_prompts_anteriores/unico.json")
    chequear(f"{base_hoy['total']['exito']:.1%}" == "87.5%" and f"{bu['total']['exito']:.1%}" == "86.1%"
             and en_readme("87,5% y el agente único 86,1%"), "mismos prompts: 87,5% contra 86,1%")
    chequear(en_readme("92% contra 81%"), "prompts nuevos: 92% contra 81%")
    vo40 = leer("historial/base_40_casos/orquestador.json")
    chequear(pct(vo40["total"]["exito"]) == "95%", "base de 40 casos sigue guardada")
    cara = o["sesiones"][0]
    turnos = sorted((f for f in o["casos"] if f["sesion"] == cara["sesion"]), key=lambda f: -f["costo_usd"])
    chequear(cara["sesion"] == "CV-02-1" and f"{cara['costo_usd']:.4f}" == "0.0063" and turnos[0]["id"] == "CR-03"
             and round(turnos[0]["costo_usd"] / cara["costo_usd"] * 100) == 47, "sesión más cara CV-02-1, USD 0,0063, CR-03 con 47%")

    chequear(f"{to['costo_max_usd']:.4f}" == "0.0033", "stopping rules: máximo observado 0,0033")
    max_por_especialista = max((f["pasos"] - (2 if len(f["ruta"]) > 1 else 1)) / max(1, len([d for d in f["ruta"] if d != "otros"]))
                               for f in o["casos"] if f["ruta"] != ["otros"])
    chequear(max_por_especialista == 3, f"stopping rules: máximo observado por especialista 3 (calculado {max_por_especialista})")
    paradas = Counter(f["parada"] for rep in (o, u, lo) for f in rep["casos"])
    po = Counter(f["parada"] for f in o["casos"]); pu = Counter(f["parada"] for f in u["casos"])
    chequear(set(po) == {"respuesta"} and pu["llamada_repetida"] == 1 and len(o["casos"]) == 144, f"orquestador sin reglas disparadas; único 1 llamada repetida ({dict(paradas)})")

    antes = leer("historial/problemas_antes_orquestador.json")
    chequear(pct(antes["total"]["exito"]) == "46%" and antes["comportamiento"]["pedidos_de_mas"] == 10, "punto ciego antes: 46% y 10 de 24")
    chequear(o["comportamiento"]["pedidos_de_mas"] == 3 and pct(o["por_tipo"]["problema"]["exito"]) == "92%", "punto ciego, versión actual: 92% y 3 de 24")
    v6 = leer("historial/dev_prompts_v6.json")
    chequear(pct(v6["por_tipo"]["problema"]["exito"]) == "47%", "corregir sólo el especialista: dev problemas 47%")
    v7 = leer("historial/dev_prompts_v7.json")
    chequear(pct(v7["por_tipo"]["problema"]["exito"]) == "100%", "con el router: dev problemas 100%")
    cr01_v7 = sum(not f["exito"] for f in v7["casos"] if f["id"] == "CR-01")
    cr01_o = sum(not f["exito"] for f in o["casos"] if f["id"] == "CR-01")
    chequear(cr01_o == 2 and en_readme("CR-01 (robo de la notebook) se resolvió 1 de 3 veces"), "CR-01: 1 de 3")

    tabla_prompts = {"v1": (92, 77), "v2": (100, 85), "v3": (100, 92), "v4": (100, 88), "v5": (99, 96), "v6": (100, 87), "v7": (100, 99)}
    for v, (rt, ex) in tabla_prompts.items():
        h = leer(f"historial/dev_prompts_{v}.json")["total"]
        chequear(round(h.get("routing", -1) * 100) == rt and round(h["exito"] * 100) == ex,
                 f"historial de prompts {v}: {rt}%/{ex}% (archivo: {h.get('routing', 0):.0%}/{h['exito']:.0%})")

    def frecuente(rep):
        vistas = {}
        for f in rep["casos"]:
            vistas.setdefault(f["id"], Counter())[(tuple(f["herramientas"]), f["pasos"], f["parada"])] += 1
        return {k: c.most_common(1)[0][0] for k, c in vistas.items()}
    a, b = frecuente(lo), frecuente(u)
    distintos = [k for k in a if a[k] != b[k]]
    chequear(sorted(distintos) == ["AC-01", "AC-05", "PR-07"] and en_readme("45 de 48"), f"migración: 45 de 48 ({distintos})")

    base_c = "historial/base_40_casos/"
    filas_gate = {"línea de base": "orquestador", "control: el mismo sistema": "candidatas/control", "TOP_K=6": "candidatas/top_k_6",
                  "TOP_K=1": "candidatas/top_k_1", "prompt proactivo": "candidatas/proactivo"}
    for etiqueta, ruta in filas_gate.items():
        r = leer(base_c + ruta + ".json")
        t, z = r["total"], r["total_sesiones"]
        fila = f"| {etiqueta} | {t['exito']:.1%} | {t['routing']:.1%} | {z['exito_sesion']:.1%} | {z['costo_sesion_prom_usd']:.5f} | {t['segundos_p95']:.1f} |"
        chequear(fila in README, f"tabla del gate, fila {etiqueta}")

    sys.path.insert(0, str(RAIZ))
    from evals.gate import armar_reporte  # noqa: E402
    v5 = leer("historial/router_v5/orquestador.json")
    comunes = armar_reporte([f for f in v5["casos"] if f["tipo"] != "problema"], {"arquitectura": "orquestador"})
    t, z = comunes["total"], comunes["total_sesiones"]
    fila = f"| {t['exito']:.1%} | {t['routing']:.1%} | {z['exito_sesion']:.1%} | {z['costo_sesion_prom_usd']:.5f} | {t['segundos_p95']:.1f} | pasa |"
    chequear(fila in README, "tabla del gate, fila router 5 (40 casos comunes)")
    v6 = leer("historial/router_v6_segunda_corrida/orquestador.json")
    tv5, sv5 = v5["total"], v5["total_sesiones"]
    linea = (f"éxito {tv5['exito']:.1%} → 98.6%, éxito por sesión {sv5['exito_sesion']:.1%} → 96.1%, "
             f"mismo costo, p95 {tv5['segundos_p95']:.1f} → 7.7 s").replace(".", ",")
    chequear(linea in README, f"router 6 contra router 5: {linea}")

    from evals.gate import evaluar, CRITERIOS
    import yaml
    for r in evaluar(o, base_hoy, yaml.safe_load(open(CRITERIOS, encoding="utf-8"))):
        b, c = r["base"], r["candidata"]
        fmt = (lambda v: f"{v:.1%}") if r["familia"] == "calidad" else (lambda v: f"{v:.5f}") if "usd" in r["metrica"] else (lambda v: f"{v:.2f}" if r["metrica"] == "pasos_prom" else f"{v:.1f}" if "segundos" in r["metrica"] else f"{v:g}")
        celdas = f"| {fmt(b)} | {fmt(c)} |"
        chequear(celdas in README and ("✓" if r["pasa"] else "✗") in README, f"gate versión actual, {r['metrica']}: {celdas} {'pasa' if r['pasa'] else 'no pasa'}")
    chequear("40 llamadas por sesión" in README and "MAX_LLAMADAS_SESION = 40" in (RAIZ / "mcp_server" / "server.py").read_text(encoding="utf-8"),
             "server MCP: 40 llamadas por sesión")

    for ok, que in resultados:
        print(("OK         " if ok else "DIFERENCIA ") + que)
    print(f"\n{sum(ok for ok, _ in resultados)} de {len(resultados)} afirmaciones coinciden")
    return 0 if all(ok for ok, _ in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
