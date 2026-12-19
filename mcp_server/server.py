"""Server MCP de tickets (stdio). Corre como proceso separado: `python -m mcp_server.server`.

No confía en el cliente:
- la identidad sale de la sesión (variable de entorno que pone el host), nunca de un argumento;
- cada rol ve y ejecuta sólo sus herramientas;
- valida formatos y valores cerrados, y consulta la base siempre con parámetros;
- devuelve errores tipados ([entrada], [transitorio], [permisos], [sistema]) sin detalles internos;
- audita cada invocación y limita las llamadas por sesión.
"""

import json
import logging
import os
import sys
from typing import Annotated, Callable, Literal, TypedDict

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from mcp_server.base import MAX_DESCRIPCION, MIN_DESCRIPCION, BaseTickets, validar_email
from src.config import LOGS_DIR, get_settings
from src.errores import ErrorDeEntrada, ErrorTransitorio

log = logging.getLogger("mcp_server")
ROLES = {
    "lectura": ("get_ticket_status",),
    "gestion": ("get_ticket_status", "create_ticket"),
}
MAX_LLAMADAS_SESION = 40


class EstadoTicket(TypedDict, total=False):
    encontrado: bool
    ticket_id: str
    category: str
    description: str
    status: str
    status_detail: str
    created_at: str
    detalle: str


class TicketCreado(TypedDict, total=False):
    creado: bool
    ya_existia: bool
    ticket_id: str
    category: str
    description: str
    status: str
    status_detail: str
    created_at: str


class Sesion:
    """Quién usa el server y con qué permisos."""

    def __init__(self, email: str, rol: str, base: BaseTickets):
        if rol not in ROLES:
            raise ErrorDeEntrada(f"rol desconocido: {rol!r}")
        self.email, self.rol, self.base = validar_email(email), rol, base
        self.llamadas = 0

    def ejecutar(self, herramienta: str, argumentos: dict, fn: Callable[[], dict]) -> dict:
        """Aplica permisos y límite, ejecuta, traduce los errores y audita."""
        if herramienta not in ROLES[self.rol]:
            self._auditar(herramienta, argumentos, "denegada")
            raise ToolError("[permisos] operación no permitida")
        if self.llamadas >= MAX_LLAMADAS_SESION:
            self._auditar(herramienta, argumentos, "limite")
            raise ToolError("[sistema] se alcanzó el límite de llamadas de la sesión")
        self.llamadas += 1
        try:
            resultado = fn()
        except ErrorDeEntrada as e:
            self._auditar(herramienta, argumentos, "entrada")
            raise ToolError(f"[entrada] {e}") from None
        except ErrorTransitorio as e:
            self._auditar(herramienta, argumentos, "transitorio")
            raise ToolError(f"[transitorio] {e}") from None
        except Exception:
            log.exception("falla interna en %s", herramienta)
            self._auditar(herramienta, argumentos, "sistema")
            raise ToolError("[sistema] la base de tickets no está disponible") from None
        self._auditar(herramienta, argumentos, "ok" if resultado.get("encontrado", True) else "no_encontrado")
        return resultado

    def _auditar(self, herramienta: str, argumentos: dict, resultado: str) -> None:
        """La auditoría no puede voltear una operación que ya se hizo: si falla, queda en el log."""
        try:
            self.base.auditar(self.email, herramienta, json.dumps(argumentos, ensure_ascii=False), resultado)
        except Exception:
            log.exception("no se pudo auditar %s", herramienta)


def crear_server(sesion: Sesion) -> MCPServer:
    """Arma el server con las herramientas que el rol de la sesión permite."""
    server = MCPServer("nubbix-tickets", version="1.0", log_level="WARNING",
                       instructions="Tickets de la mesa de ayuda de Nubbix del empleado de la sesión.")
    permitidas = ROLES[sesion.rol]

    if "get_ticket_status" in permitidas:
        @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
        def get_ticket_status(
            ticket_id: Annotated[str, Field(description="Número de ticket: TICK- y 6 letras o números, ej. TICK-A1B2C3.",
                                            max_length=40)],
        ) -> EstadoTicket:
            """Consulta el estado de un ticket existente del empleado. Usarla siempre que pregunte por un ticket
            con su número. Si encontrado es false, no hay un ticket con ese número a su nombre."""
            return sesion.ejecutar("get_ticket_status", {"ticket_id": ticket_id},
                                   lambda: sesion.base.consultar(sesion.email, ticket_id))

    if "create_ticket" in permitidas:
        @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True))
        def create_ticket(
            category: Annotated[Literal["IT", "HR", "Finance"], Field(description="Área que resuelve el ticket.")],
            description: Annotated[str, Field(
                description="Qué necesita el empleado, con los datos que dio. Sin inventar detalles.",
                min_length=MIN_DESCRIPCION, max_length=MAX_DESCRIPCION)],
        ) -> TicketCreado:
            """Crea un ticket en la mesa de ayuda. Tiene efectos. Usarla sólo si el empleado pide explícitamente
            crear, abrir o generar un ticket; si sólo pregunta cómo se hace algo, no usarla."""
            return sesion.ejecutar("create_ticket", {"category": category, "description": description},
                                   lambda: sesion.base.crear(sesion.email, category, description))

    return server


def main() -> int:
    """Lanza el server. Sin una sesión válida no arranca."""
    LOGS_DIR.mkdir(exist_ok=True)  # stdout es el canal del protocolo: los logs van a un archivo
    logging.basicConfig(filename=LOGS_DIR / "mcp_server.log", level=logging.INFO, force=True, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        sesion = Sesion(os.getenv("NUBBIX_EMPLEADO_EMAIL", ""), os.getenv("NUBBIX_ROL", "lectura"),
                        BaseTickets(get_settings().tickets_db))
    except (ErrorDeEntrada, ValueError) as e:
        print(f"[server MCP] sesión inválida: {e}", file=sys.stderr)
        return 1
    crear_server(sesion).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
