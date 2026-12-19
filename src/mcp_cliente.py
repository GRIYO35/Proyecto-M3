"""Cliente MCP: lanza el server de tickets, descubre sus herramientas y traduce sus errores al triage.

El SDK es asíncrono y los nodos del grafo son síncronos: la conexión vive en un hilo con su propio
event loop y queda abierta durante toda la sesión. Si el server se cae, la llamada falla como
transitoria y el reintento lo vuelve a lanzar.
"""

import asyncio
import os
import sys
import threading
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

from src.config import ROOT, get_settings
from src.errores import ErrorDeEntrada, ErrorDelSistema, ErrorDePermisos, ErrorTransitorio

# El server recibe sólo lo necesario para correr: ninguna clave de API.
_ENTORNO_PERMITIDO = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG")


class ClienteMCP:
    """Una sesión con el server de tickets, para un empleado y un rol."""

    def __init__(self, email: str, rol: str = "gestion", tickets_db: Path | None = None, timeout_s: float = 20.0):
        self.email, self.timeout_s = email, timeout_s
        env = {k: v for k, v in os.environ.items() if k.upper() in _ENTORNO_PERMITIDO}
        env |= {"NUBBIX_EMPLEADO_EMAIL": email, "NUBBIX_ROL": rol, "PYTHONIOENCODING": "utf-8",
                "TICKETS_DB": str(tickets_db or get_settings().tickets_db)}
        self._parametros = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"],
                                                 cwd=str(ROOT), env=env)
        self._cerrojo = threading.Lock()
        self._hilo: threading.Thread | None = None
        self._conectar()
        self.specs: dict[str, dict] = {
            t.name: {"type": "function", "function": {"name": t.name, "description": " ".join((t.description or "").split()),
                                                      "parameters": t.input_schema}}
            for t in self._rpc("list_tools").tools}

    def _conectar(self) -> None:
        listo: Future = Future()
        self._hilo = threading.Thread(target=lambda: asyncio.run(self._sesion(listo)), daemon=True)
        self._hilo.start()
        try:
            self._loop, self._pedidos = listo.result(timeout=self.timeout_s)
        except FutureTimeout:
            raise ErrorDelSistema("el server MCP no arrancó a tiempo") from None

    async def _sesion(self, listo: Future) -> None:
        pedidos: asyncio.Queue = asyncio.Queue()
        try:
            async with Client(self._parametros) as cliente:
                listo.set_result((asyncio.get_running_loop(), pedidos))
                while (pedido := await pedidos.get()) is not None:
                    metodo, args, futuro = pedido
                    try:
                        futuro.set_result(await asyncio.wait_for(getattr(cliente, metodo)(*args), self.timeout_s))
                    except Exception as e:  # noqa: BLE001 - se relanza en el hilo que llamó
                        futuro.set_exception(ErrorTransitorio(f"se perdió la conexión con el server MCP ({type(e).__name__})"))
                        break  # conexión dudosa: se cierra, y el próximo intento abre otra
        except Exception as e:  # noqa: BLE001
            if not listo.done():
                listo.set_exception(ErrorDelSistema(f"el server MCP no arrancó ({type(e).__name__})"))
        while not pedidos.empty():  # nadie queda esperando a una sesión cerrada
            if pendiente := pedidos.get_nowait():
                pendiente[2].set_exception(ErrorTransitorio("se cerró la conexión con el server MCP"))

    def _rpc(self, metodo: str, *args):
        futuro: Future = Future()
        with self._cerrojo:
            if not self._hilo.is_alive():
                self._conectar()
            self._loop.call_soon_threadsafe(self._pedidos.put_nowait, (metodo, args, futuro))
        try:
            return futuro.result(timeout=self.timeout_s + 5)
        except FutureTimeout:
            raise ErrorTransitorio(f"el server MCP no respondió {metodo}") from None

    def llamar(self, nombre: str, argumentos: dict) -> dict:
        """Invoca una herramienta; si el server devuelve un error, lanza la excepción del triage que corresponde."""
        r = self._rpc("call_tool", nombre, argumentos)
        texto = "".join(c.text for c in r.content if hasattr(c, "text"))
        if not r.is_error:
            return dict(r.structured_content or {})
        if "[transitorio]" in texto:
            raise ErrorTransitorio(texto.split("[transitorio] ")[-1])
        if "[entrada]" in texto:
            raise ErrorDeEntrada(texto.split("[entrada] ")[-1])
        if "validation error" in texto:
            raise ErrorDeEntrada(f"argumentos inválidos para {nombre}: {texto[:300]}")
        if "[permisos]" in texto or "Unknown tool" in texto:
            raise ErrorDePermisos("operación no permitida")
        raise ErrorDelSistema("falla del server de tickets")

    def cerrar(self) -> None:
        """Termina la sesión y el proceso del server."""
        if self._hilo.is_alive():
            self._loop.call_soon_threadsafe(self._pedidos.put_nowait, None)
            self._hilo.join(timeout=10)

    def __enter__(self) -> "ClienteMCP":
        return self

    def __exit__(self, *_) -> None:
        self.cerrar()
