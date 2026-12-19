"""RT-28 y RT-30 de la QA.

RT-28 [REAL]: consulta cruzada con el server de tickets caído. La parte de IT tiene que derivarse y la
síntesis tiene que conservar esa derivación; la parte de Finance se responde igual.
RT-30 (sin costo): con las trazas locales de la corrida oficial, cuánto tardarían los especialistas en
serie (suma de sus duraciones) contra lo que tardaron en paralelo.
"""

import json
import os
import re
import statistics
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ["TICKETS_DB"] = str(Path(tempfile.mkdtemp(prefix="qa-m3-")) / "tickets.db")

from agents.mensajes import DERIVACION  # noqa: E402
from src import trazas  # noqa: E402


def rt30() -> dict:
    reporte = json.loads((RAIZ / "evals" / "resultados" / "orquestador.json").read_text(encoding="utf-8"))
    filas = []
    for f in reporte["casos"]:
        if len(f["ruta"]) < 2:
            continue
        try:
            obs = trazas.leer(f["trace_id"])
        except FileNotFoundError:
            continue
        esp = [o for o in obs if o["nombre"].startswith("especialista ")]
        if len(esp) < 2:
            continue
        serie = sum(o["fin"] - o["inicio"] for o in esp)
        paralelo = max(o["fin"] for o in esp) - min(o["inicio"] for o in esp)
        total = obs[0]["fin"] - obs[0]["inicio"]
        filas.append({"id": f["id"], "total": total, "ahorro": serie - paralelo, "serie": serie, "paralelo": paralelo})
    return {"consultas": len(filas),
            "especialistas_en_serie_mediana_s": round(statistics.median(x["serie"] for x in filas), 2),
            "especialistas_en_paralelo_mediana_s": round(statistics.median(x["paralelo"] for x in filas), 2),
            "ahorro_mediana_s": round(statistics.median(x["ahorro"] for x in filas), 2),
            "ahorro_sobre_el_total_mediana": round(statistics.median(x["ahorro"] / (x["total"] + x["ahorro"]) for x in filas), 3)}


def rt28() -> dict:
    from src.config import get_settings
    from src.conocimiento import Conocimiento
    from src.llm import ClienteOpenAI
    from src.mcp_cliente import ClienteMCP
    from src.servicio import MesaDeAyuda
    from langgraph.checkpoint.memory import InMemorySaver

    with ClienteMCP("ana.gomez@nubbix.com") as mcp:
        mcp._parametros = mcp._parametros.model_copy(update={"command": "no-existe.exe"})
        mcp.cerrar()  # el próximo pedido intenta relanzarlo y no puede
        mesa = MesaDeAyuda(ClienteOpenAI(), Conocimiento(), mcp, InMemorySaver(), get_settings())
        s = mesa.responder("¿En qué quedó mi ticket TICK-A1B2C3? Y de paso, ¿hasta qué día puedo cargar los gastos del mes?",
                           lambda _: "rechazar", ["qa"], {"prueba": "RT-28"}, "qa-falla-parcial")
    obs = trazas.leer(s["trace_id"])
    partes = {o["nombre"]: (o["salida"] or {}) for o in obs if o["nombre"].startswith("especialista ") and o["salida"]}
    numeros_finales = set(re.findall(r"\d+", s["answer"]))
    numeros_partes = set(re.findall(r"\d+", " ".join(p.get("respuesta", "") for p in partes.values())))
    trazas.vaciar()
    return {"route": s["route"], "stop_reason": s["stop_reason"], "answer": s["answer"], "trace_id": s["trace_id"],
            "paradas_por_parte": {k: v.get("parada") for k, v in partes.items()},
            "conserva_derivacion": "persona" in s["answer"].lower() or DERIVACION[:40] in s["answer"],
            "numeros_que_no_estaban_en_las_partes": sorted(numeros_finales - numeros_partes)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    salida = {"RT-30": rt30(), "RT-28": rt28()}
    (RAIZ / "qa" / "evidencia" / "sintesis_y_paralelo.json").write_text(json.dumps(salida, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(salida, ensure_ascii=False, indent=1))
