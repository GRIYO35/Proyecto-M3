"""Orquestador-workers: rutea, reparte en paralelo entre especialistas y sintetiza.

    START → rutear ─(Send por intención)→ especialista (HR | IT | Finance) → sintetizar → END
               ├─→ fuera_de_alcance → END    (sin LLM)
               └─→ derivar → END             (el router no está disponible)

El presupuesto es de la consulta entera: cada especialista recibe su parte de los pasos y del costo.
"""

import operator
from typing import Annotated, TypedDict

from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from agents.dominios import DOMINIOS
from agents.grafo_agente import construir_agente, entrada_agente
from agents.herramientas import CajaDeHerramientas
from agents.mensajes import DERIVACION, FUERA_DE_ALCANCE, quitar_citas_falsas, reponer_citas
from agents.router import rutear
from src import trazas
from src.llm import LLMUnavailableError
from src.prompts import cargar
from src.reglas import ERROR_DURO, PRESUPUESTO, RESPUESTA, Reglas

PASOS_ORQUESTADOR = 2  # router y síntesis


class ResultadoEspecialista(TypedDict):
    """Lo que devuelve cada especialista al orquestador."""

    dominio: str
    tarea: str
    respuesta: str
    parada: str
    herramientas: list[str]
    fuentes: list[str]
    pasos: int
    costo_usd: float


class EstadoMesa(TypedDict, total=False):
    """Estado de una consulta. Los especialistas escriben en paralelo: por eso los reducers."""

    consulta: str
    sesion: str  # la conversación; se guarda para que una reanudación quede en la misma
    intenciones: list[dict]
    resultados: Annotated[list[ResultadoEspecialista], operator.add]
    pasos: Annotated[int, operator.add]
    costo_usd: Annotated[float, operator.add]
    parada: str | None
    respuesta: str


class TareaEspecialista(TypedDict):
    """Lo único que recibe un especialista: su tarea y su presupuesto.

    No recibe la consulta completa: cuando la veía, un especialista llegó a crear un ticket que le
    correspondía a otro (README, historial de prompts).
    """

    dominio: str
    tarea: str
    max_pasos: int
    max_costo_usd: float


def construir_orquestador(llm, conocimiento, mcp, reglas: Reglas, max_pasos_consulta: int, checkpointer=None):
    """Compila el grafo completo.

    Args:
        llm: objeto con `.completar(...)`.
        conocimiento: buscador por documento.
        mcp: sesión MCP del empleado.
        reglas: `max_pasos` es por especialista; `max_costo_usd`, por consulta.
        max_pasos_consulta: tope de llamadas al modelo sumando todos los agentes.
        checkpointer: necesario para poder pausar y reanudar.
    """
    plantilla = cargar("especialista")["sistema"]
    especialistas = {
        d.nombre: construir_agente(llm, CajaDeHerramientas(conocimiento, mcp, d),
                                   plantilla.format(dominio=d.nombre, fuente=d.fuente), reglas)
        for d in DOMINIOS.values()}

    def nodo_rutear(s: EstadoMesa) -> dict:
        try:
            r = rutear(llm, s["consulta"])
        except LLMUnavailableError:
            return {"intenciones": [], "parada": ERROR_DURO}
        return {"intenciones": r.intenciones, "pasos": 1, "costo_usd": r.llm.costo_usd}

    def repartir(s: EstadoMesa) -> list[Send] | str:
        """Un `Send` por intención: LangGraph los corre en paralelo, cada uno con su propio estado."""
        if s.get("parada") == ERROR_DURO:
            return "derivar"
        n = len(s["intenciones"])
        if n == 0:
            return "fuera_de_alcance"
        # El cierre de un especialista cortado es una llamada más: se reserva una por especialista.
        pasos = min(reglas.max_pasos, max(1, (max_pasos_consulta - PASOS_ORQUESTADOR) // n - 1))
        costo = max(0.0, reglas.max_costo_usd - s["costo_usd"]) / n
        return [Send("especialista", {**i, "max_pasos": pasos, "max_costo_usd": costo}) for i in s["intenciones"]]

    def especialista(t: TareaEspecialista) -> dict:
        """Corre el subgrafo del dominio. Si falla, se deriva su parte y las demás siguen."""
        with trazas.observar(f"especialista {t['dominio']}", "agent", entrada=t["tarea"]) as o:
            try:
                final = especialistas[t["dominio"]].invoke(entrada_agente(t["tarea"], t["max_pasos"], t["max_costo_usd"]))
            except GraphBubbleUp:  # la pausa de una confirmación sube hasta el orquestador
                raise
            except Exception as e:  # noqa: BLE001 - fallar cerrado, por parte
                o.nivel, o.estado = "ERROR", f"{type(e).__name__}: {e}"
                final = {"respuesta": DERIVACION, "parada": ERROR_DURO, "herramientas": [], "fuentes": [],
                         "pasos": 0, "costo_usd": 0.0}
            resultado: ResultadoEspecialista = {
                "dominio": t["dominio"], "tarea": t["tarea"],
                **{k: final[k] for k in ("respuesta", "parada", "herramientas", "fuentes", "pasos", "costo_usd")}}
            o.salida = resultado
        return {"resultados": [resultado], "pasos": resultado["pasos"], "costo_usd": resultado["costo_usd"]}

    def sintetizar(s: EstadoMesa) -> dict:
        """Combina las respuestas. Con un solo especialista, la suya pasa directo y no se paga otra llamada."""
        orden = [i["dominio"] for i in s["intenciones"]]
        rs = sorted(s["resultados"], key=lambda r: orden.index(r["dominio"]))
        paradas = [r["parada"] for r in rs]
        parada = ERROR_DURO if ERROR_DURO in paradas else next((p for p in paradas if p != RESPUESTA), RESPUESTA)
        if len(rs) == 1:
            return {"respuesta": rs[0]["respuesta"], "parada": parada}
        juntas = "\n\n".join(f"{r['dominio']}: {r['respuesta']}" for r in rs)
        if s["costo_usd"] >= reglas.max_costo_usd:
            return {"respuesta": juntas, "parada": ERROR_DURO if parada == ERROR_DURO else PRESUPUESTO}
        partes = "\n\n".join(f"Especialista en {r['dominio']} (su parte: {r['tarea']}):\n{r['respuesta']}" for r in rs)
        try:
            r = llm.completar([{"role": "system", "content": cargar("sintesis")["sistema"]},
                               {"role": "user", "content": f"Consulta: «{s['consulta']}»\n\n{partes}"}], nombre="sintesis")
        except LLMUnavailableError:  # las partes ya están resueltas: se entregan sin redactar
            return {"respuesta": juntas, "parada": parada}
        fuentes = [f for x in rs for f in x["fuentes"]]
        texto = reponer_citas(quitar_citas_falsas(r.texto, fuentes), [x["respuesta"] for x in rs])
        return {"respuesta": texto, "parada": parada, "pasos": 1, "costo_usd": r.costo_usd}

    g = StateGraph(EstadoMesa)
    g.add_node("rutear", trazas.nodo("rutear", nodo_rutear, "chain"))
    g.add_node("especialista", especialista)
    g.add_node("sintetizar", trazas.nodo("sintetizar", sintetizar, "chain"))
    g.add_node("fuera_de_alcance", trazas.nodo("fuera_de_alcance", lambda s: {"respuesta": FUERA_DE_ALCANCE, "parada": RESPUESTA}))
    g.add_node("derivar", trazas.nodo("derivar", lambda s: {"respuesta": DERIVACION}))
    g.add_edge(START, "rutear")
    g.add_conditional_edges("rutear", repartir, ["especialista", "fuera_de_alcance", "derivar"])
    g.add_edge("especialista", "sintetizar")
    for final in ("sintetizar", "fuera_de_alcance", "derivar"):
        g.add_edge(final, END)
    return g.compile(checkpointer=checkpointer)
