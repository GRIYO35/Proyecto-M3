"""Stopping rules, triage y confirmación: el loop a mano y el grafo tienen que comportarse igual."""

import pytest
from conftest import ConocimientoFalso, MCPLocal, ModeloGuionado, dice, pide
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agents.dominios import DOMINIOS
from agents.grafo_agente import construir_agente, entrada_agente
from agents.handwritten_agent import correr_loop
from agents.herramientas import CajaDeHerramientas
from agents.mensajes import DERIVACION, quitar_citas_falsas, reponer_citas
from src.errores import ErrorDeEntrada, ErrorDelSistema, ErrorDePermisos, ErrorTransitorio, ejecutar_con_triage
from src.llm import LLMUnavailableError, ToolCall
from src.reglas import Reglas

TICKET = ("create_ticket", {"category": "IT", "description": "No anda la VPN"})


def correr(arquitectura, guion, base, reglas=Reglas(), aprobar=False, conocimiento=None, costo=0.001):
    """Devuelve (respuesta, parada, pasos, herramientas) de cualquiera de las dos implementaciones."""
    llm = ModeloGuionado(guion, costo)
    caja = CajaDeHerramientas(conocimiento or ConocimientoFalso(), MCPLocal(base), dormir=lambda _: None)
    if arquitectura == "loop":
        r = correr_loop("hola", llm, caja, "sistema", reglas, lambda *_: aprobar)
        return r.respuesta, r.parada, r.pasos, r.herramientas
    grafo, cfg = construir_agente(llm, caja, "sistema", reglas, InMemorySaver()), {"configurable": {"thread_id": "1"}}
    s = grafo.invoke(entrada_agente("hola", reglas.max_pasos, reglas.max_costo_usd), cfg)
    while grafo.get_state(cfg).interrupts:
        s = grafo.invoke(Command(resume="aprobar" if aprobar else "rechazar"), cfg)
    return s["respuesta"], s["parada"], s["pasos"], s["herramientas"]


ambos = pytest.mark.parametrize("arq", ["loop", "grafo"])


def buscar_siempre_distinto():
    n = iter(range(100))
    return lambda m, tools, e: pide(("buscar_conocimiento", {"consulta": f"tema {next(n)}"})) if tools else dice("corte")


@ambos
def test_responde_despues_de_una_herramienta(arq, base):
    guion = lambda m, *_: dice("14 días") if m[-1]["role"] == "tool" else pide(("buscar_conocimiento", {"consulta": "x"}))
    assert correr(arq, guion, base) == ("14 días", "respuesta", 2, ["buscar_conocimiento"])


@ambos
def test_corta_por_llamada_repetida(arq, base):
    guion = lambda m, tools, e: pide(("buscar_conocimiento", {"consulta": "Vacaciones "})) if tools else dice("corte")
    respuesta, parada, pasos, _ = correr(arq, guion, base)
    assert (respuesta, parada, pasos) == ("corte", "llamada_repetida", 3)  # dos vueltas y el cierre


@ambos
def test_corta_por_maximo_de_pasos(arq, base):
    _, parada, pasos, _ = correr(arq, buscar_siempre_distinto(), base, Reglas(max_pasos=3))
    assert (parada, pasos) == ("max_pasos", 4)


@ambos
def test_corta_por_presupuesto(arq, base):
    _, parada, pasos, _ = correr(arq, buscar_siempre_distinto(), base, Reglas(max_costo_usd=0.02), costo=0.015)
    assert (parada, pasos) == ("presupuesto", 3)


@ambos
def test_corta_por_tiempo(arq, base):
    _, parada, _, _ = correr(arq, buscar_siempre_distinto(), base, Reglas(max_segundos=0.0))
    assert parada == "tiempo"


@ambos
def test_error_duro_deriva_sin_volver_al_modelo(arq, base):
    class Caido:
        def buscar(self, *_):
            raise ErrorDelSistema("detalle interno")

    guion = lambda m, *_: pide(("buscar_conocimiento", {"consulta": "x"}))
    respuesta, parada, pasos, _ = correr(arq, guion, base, conocimiento=Caido())
    assert (respuesta, parada, pasos) == (DERIVACION, "error_duro", 1)


@ambos
def test_modelo_no_disponible_deriva(arq, base):
    def guion(*_):
        raise LLMUnavailableError("caído")

    assert correr(arq, guion, base)[:2] == (DERIVACION, "error_duro")


@ambos
@pytest.mark.parametrize("aprobar, tickets", [(True, 1), (False, 0)])
def test_crear_ticket_depende_de_la_confirmacion(arq, aprobar, tickets, base, contar):
    guion = lambda m, *_: dice("listo") if m[-1]["role"] == "tool" else pide(TICKET)
    assert correr(arq, guion, base, aprobar=aprobar)[1] == "respuesta"
    assert contar() == tickets


def test_una_decision_desconocida_es_un_rechazo(base, contar):
    guion = lambda m, *_: dice("listo") if m[-1]["role"] == "tool" else pide(TICKET)
    grafo = construir_agente(ModeloGuionado(guion), CajaDeHerramientas(ConocimientoFalso(), MCPLocal(base)), "s",
                             Reglas(), InMemorySaver())
    cfg = {"configurable": {"thread_id": "1"}}
    grafo.invoke(entrada_agente("x", 5, 1.0), cfg)
    assert contar() == 0  # en pausa no se escribió nada
    grafo.invoke(Command(resume="dale"), cfg)
    assert contar() == 0


def test_triage():
    fallas = [ErrorTransitorio("t"), ErrorTransitorio("t")]

    def se_recupera():
        if fallas:
            raise fallas.pop()
        return {"ok": 1}

    r = ejecutar_con_triage(se_recupera, dormir=lambda _: None)
    assert r.ok and r.intentos == 3

    def falla(e):
        def fn():
            raise e
        return ejecutar_con_triage(fn, dormir=lambda _: None)

    assert isinstance(falla(ErrorTransitorio("t")).error_duro, ErrorDelSistema)
    entrada = falla(ErrorDeEntrada("formato"))
    assert entrada.error_duro is None and entrada.contenido["error"] == "formato" and entrada.intentos == 1
    for e in (ErrorDePermisos("secreto"), KeyError("secreto")):
        r = falla(e)
        assert r.error_duro is e and "secreto" not in str(r.contenido)


def test_la_caja_limita_al_especialista(base):
    conocimiento = ConocimientoFalso()
    caja = CajaDeHerramientas(conocimiento, MCPLocal(base), DOMINIOS["HR"])
    crear = next(s for s in caja.specs if s["function"]["name"] == "create_ticket")["function"]["parameters"]
    assert "category" not in crear["properties"]

    caja.ejecutar(ToolCall("1", "buscar_conocimiento", {"consulta": "sueldo"}))
    assert conocimiento.pedidos == [("sueldo", "hr_policies.md")]
    assert caja.ejecutar(ToolCall("2", "create_ticket", {"description": "Corregir mis días"})).contenido["category"] == "HR"

    for nombre, args in [("create_ticket", {"category": "IT", "description": "Corregir mis días"}),
                         ("create_ticket", {"description": "Corregir mis días", "employee_email": "x@nubbix.com"}),
                         ("create_ticket", {}), ("create_ticket", None), ("borrar_ticket", {})]:
        r = caja.ejecutar(ToolCall("3", nombre, args))
        assert not r.ok and r.error_duro is None, (nombre, args)


def test_la_firma_normaliza():
    a = ToolCall("1", "f", {"x": "Hola  Mundo", "y": 1})
    assert a.firma == ToolCall("2", "f", {"y": 1, "x": " hola mundo"}).firma != ToolCall("3", "f", {"x": "otro"}).firma


def test_repone_las_citas_que_pierde_la_sintesis():
    partes = ["14 [hr_policies.md_0]", "25 [finance_processes.md_0]"]
    assert reponer_citas("14 [hr_policies.md_0] y 25.", partes) == "14 [hr_policies.md_0] y 25. [finance_processes.md_0]"
    assert reponer_citas("hola", ["creé TICK-AAAAAA"]) == "hola"


def test_quita_solo_las_citas_falsas():
    assert quitar_citas_falsas("Son 14 [hr_policies.md_0, it_manual.md_9].", ["hr_policies.md_0"]) == "Son 14 [hr_policies.md_0]."
    assert quitar_citas_falsas("Son 14 [it_manual.md_9].", []) == "Son 14."
    assert quitar_citas_falsas("Son 14 [nota].", []) == "Son 14 [nota]."
