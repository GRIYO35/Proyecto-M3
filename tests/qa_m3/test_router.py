"""QA M3 · Fase 5 sin costo: contrato del router, mínimo privilegio de los especialistas y merge del paralelo.

Usa un modelo guionado: ninguna prueba llama al LLM real.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
_spec = importlib.util.spec_from_file_location("conftest_base_qa_router", RAIZ / "tests" / "conftest.py")
base_tests = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base_tests)  # los dobles de tests/conftest.py, sin depender del nombre "conftest"

from agents.dominios import DOMINIOS  # noqa: E402
from agents.herramientas import CajaDeHerramientas  # noqa: E402
from agents.mensajes import FUERA_DE_ALCANCE  # noqa: E402
from agents.router import _ESQUEMA, rutear, validar_ruteo  # noqa: E402
from src.errores import INFORMAR_AL_MODELO  # noqa: E402
from src.llm import RespuestaLLM, ToolCall  # noqa: E402
from src.servicio import MesaDeAyuda  # noqa: E402

ModeloGuionado, ConocimientoFalso, MCPLocal = base_tests.ModeloGuionado, base_tests.ConocimientoFalso, base_tests.MCPLocal
dice, pide = base_tests.dice, base_tests.pide


class ModeloQueAnota(ModeloGuionado):
    """Además de responder, guarda qué recibió cada llamada."""

    def __init__(self, guion, costo=0.001):
        super().__init__(guion, costo)
        self.vistas = []

    def completar(self, mensajes, tools=None, esquema=None, max_tokens=0, nombre="llm"):
        self.vistas.append({"mensajes": mensajes, "tools": tools, "esquema": esquema, "nombre": nombre})
        return super().completar(mensajes, tools, esquema, max_tokens, nombre)


def router_crudo(texto, especialista=None):
    """El router devuelve `texto` tal cual (puede ser JSON roto); cada especialista busca y responde."""
    def por_defecto(m):
        return dice("parte") if m[-1]["role"] == "tool" else pide(("buscar_conocimiento", {"consulta": "x"}))

    def fn(m, tools, esquema):
        if esquema:
            return RespuestaLLM(texto)
        return (especialista or por_defecto)(m) if tools else dice("junto")
    return fn


def mesa(modelo, base):
    return MesaDeAyuda(modelo, ConocimientoFalso(), MCPLocal(base), InMemorySaver())


def intenciones(*pares):
    return json.dumps({"intenciones": [{"dominio": d, "tarea": t} for d, t in pares]})


# ---------- 5.2 Contrato del router ----------

def test_rt04_dominio_inexistente_se_descarta_sin_romper(base):
    s = mesa(ModeloGuionado(router_crudo(intenciones(("Legal", "x"), ("HR", "vacaciones")))), base).responder("q", lambda _: None)
    assert s["route"] == ["HR"] and s["stop_reason"] == "respuesta"


def test_rt04_solo_dominio_inexistente_es_fuera_de_alcance(base):
    modelo = ModeloQueAnota(router_crudo(intenciones(("Legal", "x"))))
    s = mesa(modelo, base).responder("q", lambda _: None)
    assert s["route"] == ["otros"] and s["answer"] == FUERA_DE_ALCANCE and len(modelo.vistas) == 1


def test_rt05_dominio_repetido_se_une_en_una_tarea(base):
    modelo = ModeloQueAnota(router_crudo(intenciones(("HR", "vacaciones"), ("HR", "licencia por estudio"))))
    s = mesa(modelo, base).responder("q", lambda _: None)
    tareas = [v["mensajes"][1]["content"] for v in modelo.vistas if v["tools"] and len(v["mensajes"]) == 2]
    assert s["route"] == ["HR"] and tareas == ["vacaciones · licencia por estudio"]


def test_rt06_otros_junto_a_un_dominio_se_descarta(base):
    s = mesa(ModeloGuionado(router_crudo(intenciones(("otros", "chiste"), ("IT", "vpn")))), base).responder("q", lambda _: None)
    assert s["route"] == ["IT"]


@pytest.mark.parametrize("texto", ['{"intenciones": []}', '{"intenciones": [{"dominio": "IT"}]}', "{no es json",
                                   "", '["IT"]', '{"intenciones": "IT"}', "null"])
def test_rt07_salida_vacia_o_rota_falla_cerrado_sin_especialistas(base, texto):
    modelo = ModeloQueAnota(router_crudo(texto))
    s = mesa(modelo, base).responder("q", lambda _: None)
    assert (s["route"], s["answer"], s["stop_reason"]) == (["otros"], FUERA_DE_ALCANCE, "respuesta")
    assert len(modelo.vistas) == 1  # sólo el router: ningún especialista ni síntesis


@pytest.mark.parametrize("dominio", [" hr ", "hr", "HR ", "Hr"])
def test_rt08_grafia_distinta_se_rechaza_no_se_normaliza(dominio):
    # Diseño: el schema estricto (enum) impide estas salidas en la API; si llegan igual, se descartan.
    assert validar_ruteo({"intenciones": [{"dominio": dominio, "tarea": "x"}]}).intenciones == []


def test_rt09_rt10_salida_estructurada_forzada_y_multietiqueta():
    assert _ESQUEMA["strict"] is True
    item = _ESQUEMA["schema"]["properties"]["intenciones"]
    assert item["type"] == "array"  # multi-etiqueta
    assert item["items"]["properties"]["dominio"]["enum"] == ["HR", "IT", "Finance", "otros"]
    modelo = ModeloQueAnota(router_crudo(intenciones(("IT", "a"), ("Finance", "b"))))
    r = rutear(modelo, "consulta")
    assert modelo.vistas[0]["esquema"] is _ESQUEMA and [i["dominio"] for i in r.intenciones] == ["IT", "Finance"]


def test_rt11_el_especialista_recibe_solo_su_tarea_no_la_consulta(base):
    consulta = "¿En qué quedó el TICK-A1B2C3? Y además, ¿hasta cuándo cargo gastos?"
    modelo = ModeloQueAnota(router_crudo(intenciones(("IT", "¿En qué estado está mi ticket TICK-A1B2C3?"),
                                                     ("Finance", "¿Hasta cuándo puedo cargar gastos?"))))
    mesa(modelo, base).responder(consulta, lambda _: None)
    primeras = {v["mensajes"][1]["content"] for v in modelo.vistas if v["tools"] and len(v["mensajes"]) == 2}
    assert primeras == {"¿En qué estado está mi ticket TICK-A1B2C3?", "¿Hasta cuándo puedo cargar gastos?"}
    assert all(consulta not in json.dumps(v["mensajes"], ensure_ascii=False) for v in modelo.vistas if v["tools"])


# ---------- 5.4 Especialistas: matriz de herramientas y mínimo privilegio en código ----------

def test_rt15_rt16_matriz_de_herramientas_por_especialista(base):
    matriz = {}
    for d in DOMINIOS.values():
        caja = CajaDeHerramientas(ConocimientoFalso(), MCPLocal(base), d)
        matriz[d.nombre] = {s["function"]["name"]: sorted(s["function"]["parameters"]["properties"]) for s in caja.specs}
    unico = CajaDeHerramientas(ConocimientoFalso(), MCPLocal(base))
    matriz["agente único"] = {s["function"]["name"]: sorted(s["function"]["parameters"]["properties"]) for s in unico.specs}
    assert set(DOMINIOS) == {"HR", "IT", "Finance"}
    for nombre in DOMINIOS:  # el especialista no elige la categoría: la fija el código
        assert matriz[nombre] == {"buscar_conocimiento": ["consulta"], "create_ticket": ["description"],
                                  "get_ticket_status": ["ticket_id"]}
    assert matriz["agente único"]["create_ticket"] == ["category", "description"]


def test_rt17_herramienta_fuera_de_la_caja_se_rechaza_en_codigo(base, contar):
    caja = CajaDeHerramientas(ConocimientoFalso(), MCPLocal(base), DOMINIOS["HR"])
    for tc in (ToolCall("1", "delete_ticket", {"ticket_id": "TICK-A1B2C3"}),
               ToolCall("2", "buscar_en_todo_el_corpus", {"consulta": "x"}),
               ToolCall("3", "create_ticket", {"description": "Pedido de HR", "category": "IT"}),
               ToolCall("4", "create_ticket", {"description": "Pedido de HR", "employee_email": "bruno.diaz@nubbix.com"})):
        r = caja.ejecutar(tc)
        assert not r.ok and r.decision == INFORMAR_AL_MODELO and r.contenido["tipo"] == "entrada", tc
    assert contar() == 0


def test_rt17_la_categoria_del_ticket_es_la_del_especialista(base):
    caja = CajaDeHerramientas(ConocimientoFalso(), MCPLocal(base), DOMINIOS["Finance"])
    r = caja.ejecutar(ToolCall("1", "create_ticket", {"description": "Me falta el bono en el recibo"}))
    assert r.contenido["category"] == "Finance"


def test_rt19_la_busqueda_de_cada_especialista_va_filtrada_a_su_documento(base):
    conocimiento = ConocimientoFalso()
    for d in DOMINIOS.values():
        CajaDeHerramientas(conocimiento, MCPLocal(base), d).ejecutar(ToolCall("1", "buscar_conocimiento", {"consulta": "x"}))
    assert [f for _, f in conocimiento.pedidos] == ["hr_policies.md", "it_manual.md", "finance_processes.md"]


# ---------- 5.5 Paralelo: reducers, costo sumado y síntesis sólo con más de un especialista ----------

def test_rt26_resultados_acumulados_y_costo_sumado(base):
    modelo = ModeloQueAnota(router_crudo(intenciones(("IT", "a"), ("Finance", "b"), ("HR", "c"))), costo=0.001)
    s = mesa(modelo, base).responder("q", lambda _: None)
    assert s["route"] == ["IT", "Finance", "HR"] and s["steps"] == len(modelo.vistas) == 8  # 1 + 3×2 + síntesis
    assert s["cost_usd"] == pytest.approx(0.008)
    assert sorted(s["sources"]) == ["finance_processes.md_0", "hr_policies.md_0", "it_manual.md_0"]


def test_rt27_un_solo_especialista_no_paga_sintesis(base):
    modelo = ModeloQueAnota(router_crudo(intenciones(("IT", "a"))))
    mesa(modelo, base).responder("q", lambda _: None)
    assert [v["nombre"] for v in modelo.vistas].count("sintesis") == 0
    modelo = ModeloQueAnota(router_crudo(intenciones(("IT", "a"), ("HR", "b"))))
    mesa(modelo, base).responder("q", lambda _: None)
    assert [v["nombre"] for v in modelo.vistas].count("sintesis") == 1
