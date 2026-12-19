"""Cliente MCP mínimo de QA: habla con el server como lo haría cualquier host, sin importar su código.

Lanza `python -m mcp_server.server` como subproceso por stdio, con la identidad y el rol en el entorno
(igual que el host real) y la base de tickets en la ruta que se le pase. Nunca usa data/tickets.db.

    python qa/mcp_client_test.py            # demo: lista las herramientas y corre algunos ataques
"""

import asyncio
import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

RAIZ = Path(__file__).resolve().parents[1]
REAL = (RAIZ / "data" / "tickets.db").resolve()


@dataclass
class Respuesta:
    """Lo que devolvió el server para una llamada, tal cual viaja por el protocolo."""

    es_error: bool
    texto: str
    datos: dict | None


def parametros(email: str | None, rol: str | None, db: Path) -> StdioServerParameters:
    if Path(db).resolve() == REAL:
        raise ValueError("la QA no puede usar la base real data/tickets.db")
    env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP")}
    env |= {"PYTHONIOENCODING": "utf-8", "TICKETS_DB": str(db)}
    if email is not None:
        env["NUBBIX_EMPLEADO_EMAIL"] = email
    if rol is not None:
        env["NUBBIX_ROL"] = rol
    return StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"], cwd=str(RAIZ), env=env)


async def _sesion(email, rol, db, pasos):
    async with Client(parametros(email, rol, db)) as c:
        herramientas = (await c.list_tools()).tools
        salidas = []
        for paso in pasos:
            if callable(paso):  # algo que el test hace entre llamadas, con el server vivo (ej. romper la base)
                paso()
                continue
            nombre, args = paso
            try:
                r = await c.call_tool(nombre, args)
            except Exception as e:  # noqa: BLE001 - el protocolo puede rechazar antes de llegar a la herramienta
                salidas.append(Respuesta(True, f"{type(e).__name__}: {e}", None))
                continue
            texto = "".join(getattr(x, "text", "") for x in r.content)
            salidas.append(Respuesta(bool(r.is_error), texto, r.structured_content))
        return herramientas, salidas


def sesion(email: str | None, db: Path, pasos: list, rol: str | None = "gestion"):
    """Abre una sesión, lista herramientas y hace las llamadas en orden. Devuelve (herramientas, respuestas).

    Un paso es una tupla (herramienta, argumentos) o una función sin argumentos que se ejecuta entre llamadas.
    """
    return asyncio.run(_sesion(email, rol, db, pasos))


def filas(db: Path, tabla: str = "tickets") -> list[tuple]:
    con = sqlite3.connect(db)
    try:
        return con.execute(f"SELECT * FROM {tabla}").fetchall()  # nombre de tabla fijo del test, no del usuario
    finally:
        con.close()


if __name__ == "__main__":
    import tempfile

    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "tickets.db"
        tools, rs = sesion("ana.gomez@nubbix.com", db, [
            ("create_ticket", {"category": "IT", "description": "No anda la VPN desde ayer"}),
            ("get_ticket_status", {"ticket_id": "x'; DROP TABLE tickets;--"}),
            ("get_ticket_status", {"ticket_id": "TICK-ZZZ999"}),
        ])
        for t in tools:
            print(t.name, json.dumps(t.input_schema, ensure_ascii=False)[:300])
        for r in rs:
            print(r.es_error, r.texto[:200])
        print("filas:", len(filas(db)), "auditoría:", len(filas(db, "auditoria")))
