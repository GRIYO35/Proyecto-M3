"""Dobles de prueba: ningún test usa la red ni claves de API."""

import json

import pytest

from mcp_server.base import BaseTickets
from src import trazas
from src.llm import RespuestaLLM, ToolCall

ANA, BRUNO = "ana.gomez@nubbix.com", "bruno.diaz@nubbix.com"


@pytest.fixture(autouse=True)
def entorno_aislado(monkeypatch, tmp_path):
    """Sin Langfuse y con trazas, índice y bases en una carpeta temporal."""
    monkeypatch.setenv("TRAZAS", "local")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "fake")
    monkeypatch.setattr(trazas, "TRAZAS_DIR", tmp_path / "trazas")


class ModeloGuionado:
    """Responde con una función `guion(mensajes, tools, esquema) -> RespuestaLLM`."""

    def __init__(self, guion, costo=0.001):
        self.guion, self.costo, self.llamadas = guion, costo, 0

    def completar(self, mensajes, tools=None, esquema=None, max_tokens=0, nombre="llm"):
        self.llamadas += 1
        with trazas.observar(nombre, "generation", entrada=mensajes) as o:
            r = self.guion(mensajes, tools, esquema)
            r.costo_usd = self.costo
            o.registrar_llm(r)
        return r


def dice(texto):
    return RespuestaLLM(texto)


def pide(*llamadas):
    """RespuestaLLM que propone herramientas: pares (nombre, argumentos)."""
    return RespuestaLLM("", [ToolCall(f"c{i}-{n}", n, a) for i, (n, a) in enumerate(llamadas)])


def rutea(*pares):
    return dice(json.dumps({"intenciones": [{"dominio": d, "tarea": t} for d, t in pares]}))


class ConocimientoFalso:
    def __init__(self):
        self.pedidos = []

    def buscar(self, consulta, fuente=None):
        self.pedidos.append((consulta, fuente))
        return {"fragmentos": [{"id": f"{fuente or 'hr_policies.md'}_0", "texto": "14 días"}]}


class MCPLocal:
    """La base real, sin el proceso: mismas specs mínimas que publica el server."""

    def __init__(self, base, email=ANA):
        self.base, self.email = base, email

        def spec(nombre, *props):
            return {"type": "function", "function": {"name": nombre, "description": "", "parameters": {
                "type": "object", "required": list(props), "properties": {p: {"type": "string"} for p in props}}}}

        self.specs = {"create_ticket": spec("create_ticket", "category", "description"),
                      "get_ticket_status": spec("get_ticket_status", "ticket_id")}

    def llamar(self, nombre, args):
        if nombre == "create_ticket":
            return self.base.crear(self.email, args["category"], args["description"])
        return self.base.consultar(self.email, args["ticket_id"])


@pytest.fixture
def base(tmp_path):
    return BaseTickets(tmp_path / "tickets.db")


@pytest.fixture
def contar(base):
    def _contar():
        with base._conexion() as con:
            return con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    return _contar
