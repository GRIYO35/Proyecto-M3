"""Punto de control entre lo que propone el modelo y lo que se ejecuta.

Cada agente recibe una `CajaDeHerramientas` armada para su dominio: lo que no está en la caja no existe
para él, aunque el modelo lo pida. La caja también completa lo que el modelo no decide (la categoría
del ticket); la identidad del empleado ni siquiera pasa por acá: la fija la sesión MCP.
"""

import copy
import time
from typing import Callable

from agents.dominios import Dominio
from src import trazas
from src.errores import ErrorDeEntrada, ResultadoHerramienta, ejecutar_con_triage
from src.llm import ToolCall

SENSIBLES = frozenset({"create_ticket"})  # tienen efectos: requieren confirmación del empleado

_SPEC_BUSCAR = {"type": "function", "function": {
    "name": "buscar_conocimiento",
    "description": "Busca en la documentación oficial de Nubbix los fragmentos que responden una pregunta sobre "
                   "políticas, beneficios, plazos, montos o procedimientos. Usarla antes de responder cualquiera de esos temas.",
    "parameters": {"type": "object", "additionalProperties": False, "required": ["consulta"], "properties": {
        "consulta": {"type": "string", "description": "Qué buscar, en una frase corta y con los términos del tema."}}}}}


class CajaDeHerramientas:
    """Las herramientas de un agente.

    Args:
        conocimiento: objeto con `.buscar(consulta, fuente)`.
        mcp: cliente MCP con `.specs` y `.llamar(nombre, argumentos)`.
        dominio: limita la búsqueda a su documento y fija la categoría de los tickets. None: agente único.
    """

    def __init__(self, conocimiento, mcp, dominio: Dominio | None = None,
                 dormir: Callable[[float], None] = time.sleep):
        self._conocimiento, self._mcp, self._dominio, self._dormir = conocimiento, mcp, dominio, dormir
        self._specs = {"buscar_conocimiento": _SPEC_BUSCAR, **{n: self._adaptar(s) for n, s in mcp.specs.items()}}

    def _adaptar(self, spec: dict) -> dict:
        """Cierra el schema del server y, si hay dominio, saca `category`: la pone el código."""
        spec = copy.deepcopy(spec)
        parametros = spec["function"]["parameters"]
        parametros["additionalProperties"] = False
        if self._dominio and "category" in parametros["properties"]:
            del parametros["properties"]["category"]
            parametros["required"].remove("category")
        return spec

    @property
    def specs(self) -> list[dict]:
        """Lo que ve el modelo."""
        return list(self._specs.values())

    def argumentos_finales(self, tc: ToolCall) -> dict:
        """Los argumentos con los que se ejecutaría: es lo que se le muestra al empleado para confirmar."""
        args = dict(tc.argumentos or {})
        if tc.nombre == "create_ticket" and self._dominio:
            args["category"] = self._dominio.nombre
        return args

    def ejecutar(self, tc: ToolCall) -> ResultadoHerramienta:
        """Valida y ejecuta una llamada con triage. Siempre devuelve una observación."""
        with trazas.observar(tc.nombre, "tool", entrada=tc.argumentos) as o:
            resultado = ejecutar_con_triage(lambda: self._despachar(tc), dormir=self._dormir)
            o.registrar_herramienta(resultado)
        return resultado

    def _despachar(self, tc: ToolCall) -> dict:
        if tc.nombre not in self._specs:
            raise ErrorDeEntrada(f"no existe la herramienta {tc.nombre}; disponibles: {', '.join(self._specs)}")
        if tc.argumentos is None:
            raise ErrorDeEntrada("los argumentos no son un JSON válido")
        esquema = self._specs[tc.nombre]["function"]["parameters"]
        if sobrantes := set(tc.argumentos) - set(esquema["properties"]):
            raise ErrorDeEntrada(f"argumentos no permitidos: {', '.join(sorted(sobrantes))}")
        if faltantes := set(esquema["required"]) - set(tc.argumentos):
            raise ErrorDeEntrada(f"faltan argumentos: {', '.join(sorted(faltantes))}")
        if tc.nombre == "buscar_conocimiento":
            return self._conocimiento.buscar(tc.argumentos["consulta"], self._dominio.fuente if self._dominio else None)
        return self._mcp.llamar(tc.nombre, self.argumentos_finales(tc))
