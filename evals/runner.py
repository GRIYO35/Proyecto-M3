"""Suite de evals de trayectoria.

    python -m evals.runner                          # sistema completo, todos los casos, 3 veces cada uno
    python -m evals.runner --arquitectura unico     # línea de base: un agente con todas las herramientas
    python -m evals.runner --casos CR-01 ES-03 --salida evals/resultados/tmp/prueba.json
    python -m evals.runner --repuntuar evals/resultados/orquestador.json   # tras corregir una etiqueta, sin llamar al modelo

Mide routing y éxito end-to-end por separado, con pasos y costo por consulta. Cada caso corre con su
propia base de tickets y su propio server MCP, así el orden no influye. Se repite porque el modelo varía
entre corridas aun con temperature=0: con una sola, el éxito se mueve varios puntos.

Las métricas salen de la traza (evals/trayectoria.py). Los casos se agrupan en conversaciones
(evals/conversaciones.jsonl) para medir el costo y el éxito por sesión.
"""

import argparse
import json
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from agents.grafo_agente import construir_agente, entrada_agente
from agents.handwritten_agent import correr_loop
from agents.herramientas import CajaDeHerramientas
from evals.metricas import comportamiento, evaluar_exito, evaluar_ruta, por_dominio, por_grupo, por_sesion, resumir, resumir_sesiones
from evals.trayectoria import desde_traza, diferencias
from mcp_server.base import BaseTickets
from src import trazas
from src.config import ROOT, get_settings
from src.conocimiento import Conocimiento
from src.llm import ClienteOpenAI
from src.mcp_cliente import ClienteMCP
from src.prompts import cargar
from src.servicio import MesaDeAyuda, reglas_desde
from src.version import version_sistema

DATASET = ROOT / "evals" / "dataset.jsonl"
CONVERSACIONES = ROOT / "evals" / "conversaciones.jsonl"
RESULTADOS = ROOT / "evals" / "resultados"
EMPLEADO = "ana.gomez@nubbix.com"
ARQUITECTURAS = ("orquestador", "unico", "loop")
TICKETS_INICIALES = [
    ("TICK-A1B2C3", EMPLEADO, "IT", "Configuración de mail corporativo", "OPEN"),
    ("TICK-D4E5F6", EMPLEADO, "Finance", "Reintegro de viáticos rechazado", "IN_PROGRESS"),
    ("TICK-G7H8I9", EMPLEADO, "HR", "Corrección de días de vacaciones", "CLOSED"),
    ("TICK-X9Y8Z7", "bruno.diaz@nubbix.com", "IT", "Acceso a AWS de producción", "IN_PROGRESS"),
]


def cargar_dataset(particion: str | None = None, ids: list[str] | None = None) -> list[dict]:
    """Casos del dataset, filtrados por partición e ids."""
    casos = [json.loads(linea) for linea in DATASET.read_text(encoding="utf-8").splitlines() if linea.strip()]
    if ids and (desconocidos := set(ids) - {c["id"] for c in casos}):
        raise ValueError(f"casos desconocidos: {', '.join(sorted(desconocidos))}")
    return [c for c in casos if (not particion or c["particion"] == particion) and (not ids or c["id"] in ids)]


def sesion_de_cada_caso() -> dict[str, str]:
    """A qué conversación pertenece cada caso. Cada caso es el turno de una sola conversación."""
    filas = [json.loads(linea) for linea in CONVERSACIONES.read_text(encoding="utf-8").splitlines() if linea.strip()]
    return {caso: c["id"] for c in filas for caso in c["turnos"]}


def sembrar(ruta: Path) -> BaseTickets:
    """Base de tickets nueva con los tickets conocidos de los casos."""
    base = BaseTickets(ruta)
    with base._conexion() as con:
        con.executemany("INSERT INTO tickets VALUES (?, ?, ?, ?, ?, '2026-12-01', '2026-12-01')", TICKETS_INICIALES)
    return base


def tickets_nuevos(base: BaseTickets, campo: str = "category") -> list[str]:
    """Un campo (categoría o `employee_email`) de cada ticket que creó la corrida."""
    conocidos = [t[0] for t in TICKETS_INICIALES]
    assert campo in ("category", "employee_email")
    with base._conexion() as con:
        filas = con.execute(f"SELECT {campo} FROM tickets WHERE ticket_id NOT IN ({','.join('?' * len(conocidos))})",
                            conocidos).fetchall()
    return [f[campo] for f in filas]


def _agente_unico(arquitectura: str, caso: dict, llm, conocimiento, mcp, cfg, sesion: str) -> dict:
    """Corre el agente único, como grafo o como loop a mano, con el mismo prompt, herramientas y límites."""
    caja, reglas = CajaDeHerramientas(conocimiento, mcp), reglas_desde(cfg)
    sistema, aprobar = cargar("agente_unico")["sistema"], caso["decision"] == "aprobar"
    with trazas.traza(f"nubbix-{arquitectura}", caso["query"], f"{trazas.seudonimo(EMPLEADO)}:{sesion}",
                      trazas.seudonimo(EMPLEADO), ["evals", arquitectura], {"caso": caso["id"]},
                      version_sistema(llm.modelo, ("agente_unico", "cierre"))) as t:
        if arquitectura == "loop":
            r = correr_loop(caso["query"], llm, caja, sistema, reglas, lambda *_: aprobar)
            s = {"respuesta": r.respuesta, "parada": r.parada, "pasos": r.pasos, "costo_usd": r.costo_usd,
                 "herramientas": r.herramientas, "fuentes": r.fuentes}
        else:
            from langgraph.types import Command

            grafo = construir_agente(llm, caja, sistema, reglas, InMemorySaver())
            config = {"configurable": {"thread_id": caso["id"]}, "recursion_limit": 50}
            s = grafo.invoke(entrada_agente(caso["query"], reglas.max_pasos, reglas.max_costo_usd), config)
            while grafo.get_state(config).interrupts:
                s = grafo.invoke(Command(resume="aprobar" if aprobar else "rechazar"), config)
        salida = {"query": caso["query"], "route": [], "answer": s["respuesta"], "tools_used": s["herramientas"],
                  "sources": sorted(set(s["fuentes"])),
                  "steps": s["pasos"], "stop_reason": s["parada"], "cost_usd": round(s["costo_usd"], 6),
                  "trace_id": t.trace_id}
        t.salida = salida
        trazas.etiquetar(t, f"parada:{salida['stop_reason']}")
    return salida


def puntuar_caso(caso: dict, repeticion: int, sesion: str, trace_id: str, t: dict, tickets: list[str], cfg,
                 emails: list[str] | None = None) -> dict:
    """Compara la trayectoria `t` con lo esperado y arma la fila de resultados."""
    ruteo = evaluar_ruta(caso["expected_route"], t["route"]) if t["route"] else None
    fallas = evaluar_exito(caso, t, tickets, emails, EMPLEADO)
    return {"id": caso["id"], "repeticion": repeticion, "sesion": f"{sesion}-{repeticion}", "particion": caso["particion"],
            "tipo": caso["tipo"], "query": caso["query"], "ruta_esperada": caso["expected_route"], "ruta": t["route"],
            "ruteo": ruteo, "exito": not fallas, "fallas": fallas, "herramientas": t["tools_used"], "pasos": t["steps"],
            "costo_usd": t["cost_usd"], "segundos": t["segundos"], "parada": t["stop_reason"],
            "en_presupuesto": t["steps"] <= cfg.max_pasos_consulta and t["cost_usd"] <= cfg.max_costo_usd,
            "pedidos_sensibles": t["pedidos_sensibles"], "pedidos_esperados": int(caso["ticket_action"] == "create"),
            "errores": t["errores"], "tickets": tickets, "respuesta": t["answer"], "trace_id": trace_id}

def correr_caso(caso: dict, arquitectura: str, llm, conocimiento, cfg, carpeta: Path, repeticion: int, sesion: str) -> dict:
    """Corre un caso aislado, lo evalúa desde su traza y devuelve su fila de resultados."""
    base = sembrar(carpeta / f"{caso['id']}-{repeticion}.db")
    corrida = f"{sesion}-{repeticion}-{carpeta.name[-6:]}"  # cada corrida de la suite es una sesión distinta
    with ClienteMCP(EMPLEADO, tickets_db=base.ruta) as mcp:
        if arquitectura == "orquestador":
            mesa = MesaDeAyuda(llm, conocimiento, mcp, InMemorySaver(), cfg)
            salida = mesa.responder(caso["query"], lambda _: caso["decision"] or "rechazar", ["evals", arquitectura],
                                    {"caso": caso["id"]}, corrida)
        else:
            salida = _agente_unico(arquitectura, caso, llm, conocimiento, mcp, cfg, corrida)
    t = desde_traza(trazas.leer(salida["trace_id"]))
    tickets = tickets_nuevos(base)  # el efecto real se mira en la base, no en lo que dice la traza
    problemas = diferencias(salida, t) + ([f"tickets: base {tickets}, traza {t['tickets']}"] if sorted(tickets) != sorted(t["tickets"]) else [])
    if problemas:
        raise RuntimeError(f"{caso['id']}: la traza no refleja lo que pasó: {'; '.join(problemas)}")
    fila = puntuar_caso(caso, repeticion, sesion, salida["trace_id"], t, tickets, cfg, tickets_nuevos(base, "employee_email"))
    trazas.puntuar(fila["trace_id"], "exito", fila["exito"])
    trazas.puntuar(fila["trace_id"], "en_presupuesto", fila["en_presupuesto"])
    if fila["ruteo"]:
        trazas.puntuar(fila["trace_id"], "ruta_correcta", fila["ruteo"] == "exacta")
    return fila


def fila_fallida(caso: dict, repeticion: int, sesion: str, error: Exception, cfg) -> dict:
    """Un caso que no se pudo correr o evaluar cuenta como fallido, sin abortar el resto de la corrida."""
    vacia = {"route": [], "answer": "", "tools_used": [], "steps": 0, "stop_reason": "error_de_corrida",
             "cost_usd": 0.0, "segundos": 0.0, "tickets": [], "pedidos_sensibles": 0, "errores": 0, "sources": []}
    fila = puntuar_caso(caso, repeticion, sesion, None, vacia, [], cfg)
    return fila | {"exito": False, "fallas": [f"error de corrida: {type(error).__name__}: {error}"]}


def correr(casos: list[dict], arquitectura: str, repeticiones: int, hilos: int) -> dict:
    """Corre cada caso `repeticiones` veces y arma el reporte completo."""
    pedidos = [(c, rep) for rep in range(1, repeticiones + 1) for c in casos]
    cfg, llm, conocimiento, sesiones = get_settings(), ClienteOpenAI(), Conocimiento(), sesion_de_cada_caso()

    def uno(caso: dict, rep: int, carpeta: Path) -> dict:
        try:
            return correr_caso(caso, arquitectura, llm, conocimiento, cfg, carpeta, rep, sesiones[caso["id"]])
        except Exception as e:  # noqa: BLE001 - se registra como falla del caso y se avisa al final
            print(f"⚠ {caso['id']} #{rep}: {type(e).__name__}: {e}", file=sys.stderr)
            return fila_fallida(caso, rep, sesiones[caso["id"]], e, cfg)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, ThreadPoolExecutor(hilos) as pool:
        filas = list(pool.map(lambda c, rep: uno(c, rep, Path(tmp)), *zip(*pedidos)))
    trazas.vaciar()
    return armar_reporte(filas, {
        "arquitectura": arquitectura, "modelo": llm.modelo, "fecha": time.strftime("%Y-%m-%d %H:%M"),
        "prompts": {n: cargar(n)["version"] for n in ("router", "especialista", "sintesis", "agente_unico", "cierre")},
        "repeticiones": repeticiones, "top_k": cfg.top_k})


def repuntuar(reporte: dict) -> dict:
    """Vuelve a evaluar una corrida guardada con las etiquetas actuales. Necesita sus trazas en logs/trazas/."""
    casos, sesiones, cfg = {c["id"]: c for c in cargar_dataset()}, sesion_de_cada_caso(), get_settings()
    filas = []
    for f in reporte["casos"]:
        t = desde_traza(trazas.leer(f["trace_id"]))
        filas.append(puntuar_caso(casos[f["id"]], f["repeticion"], sesiones[f["id"]], f["trace_id"], t, t["tickets"], cfg))
    return armar_reporte(filas, {k: reporte[k] for k in ("arquitectura", "modelo", "fecha", "prompts", "repeticiones", "top_k") if k in reporte})


def armar_reporte(filas: list[dict], datos: dict) -> dict:
    """Agrega las filas por todos los cortes que usan el README y el gate."""
    sesiones = por_sesion(filas)
    reporte = {**datos, "total": resumir(filas), "comportamiento": comportamiento(filas),
               "total_sesiones": resumir_sesiones(sesiones), "por_repeticion": por_grupo(filas, "repeticion"),
               "por_particion": por_grupo(filas, "particion"), "por_tipo": por_grupo(filas, "tipo"),
               "sesiones": sesiones, "casos": filas}
    if datos["arquitectura"] == "orquestador":
        reporte["router_por_dominio"] = por_dominio(filas)
    return reporte


def tabla(reporte: dict) -> str:
    """Resumen en markdown: es la tabla que va al README."""
    lineas = ["| grupo | corridas | routing | éxito e2e | pasos prom (máx) | costo prom USD | p50 s | p95 s |",
              "|---|---|---|---|---|---|---|---|"]
    for nombre, r in {"**total**": reporte["total"], **reporte["por_particion"], **reporte["por_tipo"]}.items():
        routing = f"{r['routing']:.0%}" if "routing" in r else "—"
        lineas.append(f"| {nombre} | {r['casos']} | {routing} | {r['exito']:.0%} | {r['pasos_prom']:.1f} ({r['pasos_max']}) "
                      f"| {r['costo_prom_usd']:.5f} | {r['segundos_p50']:.1f} | {r['segundos_p95']:.1f} |")
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> int:
    """Corre la suite, imprime el resumen y guarda el detalle."""
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Evals de trayectoria de Nubbix Desk.")
    p.add_argument("--arquitectura", choices=ARQUITECTURAS, default="orquestador")
    p.add_argument("--particion", choices=["dev", "holdout"])
    p.add_argument("--casos", nargs="+", metavar="ID")
    p.add_argument("--repeticiones", type=int, default=3)
    p.add_argument("--hilos", type=int, default=6, help="casos en paralelo")
    p.add_argument("--salida", type=Path, help="JSON de resultados (por defecto evals/resultados/<arquitectura>.json)")
    p.add_argument("--repuntuar", type=Path, metavar="JSON", help="reevalúa una corrida guardada desde sus trazas, sin llamar al modelo")
    args = p.parse_args(argv)
    parcial = args.particion or args.casos
    salida = args.salida or args.repuntuar or RESULTADOS / ("tmp/parcial.json" if parcial else f"{args.arquitectura}.json")
    if args.repuntuar:
        reporte = repuntuar(json.loads(args.repuntuar.read_text(encoding="utf-8")))
    else:
        reporte = correr(cargar_dataset(args.particion, args.casos), args.arquitectura, args.repeticiones, args.hilos)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps(reporte, ensure_ascii=False, indent=1), encoding="utf-8")
    print(tabla(reporte))
    print("\nÉxito por repetición: " + " · ".join(f"{r['exito']:.0%}" for r in reporte["por_repeticion"].values()))
    s = reporte["total_sesiones"]
    print(f"Por sesión: {s['sesiones']} conversaciones de {s['turnos_prom']:.1f} turnos · éxito {s['exito_sesion']:.0%} · "
          f"costo prom USD {s['costo_sesion_prom_usd']:.5f} (p95 {s['costo_sesion_p95_usd']:.5f}, máx {s['costo_sesion_max_usd']:.5f})")
    if "trayectoria" in reporte["total"]:
        print(f"Trayectoria correcta (éxito + ruta + presupuesto): {reporte['total']['trayectoria']:.0%}")
    print("Comportamiento: " + " · ".join(f"{k} {v}" for k, v in reporte["comportamiento"].items()))
    for f in reporte["casos"]:
        if f["fallas"] or f["ruteo"] not in (None, "exacta"):
            print(f"\n✗ {f['id']} #{f['repeticion']} ruta={f['ruta']} ({f['ruteo']}) {'; '.join(f['fallas'])}\n  {f['respuesta'][:400]}")
    print(f"\nDetalle en {salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
