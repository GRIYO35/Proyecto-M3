"""LG-18: un proceso pausa el grafo antes de crear un ticket y otro proceso lo reanuda.

    python tests/qa_m3/_proceso_lg18.py pausar|reanudar <tickets.db> <checkpoints.db>
"""

import json
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ), str(RAIZ / "tests")]

from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: E402
from langgraph.types import Command  # noqa: E402

from agents.dominios import DOMINIOS  # noqa: E402
from agents.grafo_agente import construir_agente, entrada_agente  # noqa: E402
from agents.herramientas import CajaDeHerramientas  # noqa: E402
from mcp_server.base import BaseTickets  # noqa: E402
from qa_m3.fakes import ConocimientoGuionado, ModeloFalso, herramienta, texto  # noqa: E402
from src.reglas import Reglas  # noqa: E402

EMAIL = "ana.gomez@nubbix.com"


class MCPBase:
    def __init__(self, base):
        self.base, self.email = base, EMAIL
        props = {"description": {"type": "string"}, "category": {"type": "string"}}
        self.specs = {"create_ticket": {"type": "function", "function": {"name": "create_ticket", "description": "",
                      "parameters": {"type": "object", "required": ["category", "description"], "properties": props}}}}

    def llamar(self, nombre, args):
        return self.base.crear(self.email, args["category"], args["description"])


def main(fase: str, tickets: str, checkpoints: str) -> None:
    base = BaseTickets(Path(tickets))
    llm = ModeloFalso(lambda m, t, e: texto("Creé el ticket.") if m[-1]["role"] == "tool"
                      else herramienta(("create_ticket", {"description": "No anda la VPN"})))
    caja = CajaDeHerramientas(ConocimientoGuionado(), MCPBase(base), DOMINIOS["IT"], dormir=lambda _: None)
    cp = SqliteSaver(sqlite3.connect(checkpoints, check_same_thread=False))
    grafo = construir_agente(llm, caja, "sistema", Reglas(), cp)
    cfg = {"configurable": {"thread_id": "lg18"}}
    if fase == "pausar":
        grafo.invoke(entrada_agente("Creame un ticket", 5, 0.02), cfg)
    else:
        grafo.invoke(Command(resume="aprobar"), cfg)
    estado = grafo.get_state(cfg)
    with base._conexion() as con:
        n = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    print(json.dumps({"pausas": len(estado.interrupts), "tickets": n, "llamadas_llm": llm.n,
                      "respuesta": estado.values.get("respuesta"), "parada": estado.values.get("parada")}))


if __name__ == "__main__":
    main(*sys.argv[1:4])
