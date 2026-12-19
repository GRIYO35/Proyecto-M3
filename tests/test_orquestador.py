"""Routing como contrato, paralelismo, presupuesto, falla parcial y pausas del sistema completo."""

import dataclasses
import json
import threading

import pytest
from conftest import ANA, BRUNO, ConocimientoFalso, MCPLocal, ModeloGuionado, dice, pide, rutea
from langgraph.checkpoint.memory import InMemorySaver

from agents.mensajes import DERIVACION, FUERA_DE_ALCANCE
from agents.router import validar_ruteo
from evals.trayectoria import desde_traza, diferencias
from src import trazas
from src.config import get_settings
from src.errores import ErrorDelSistema
from src.llm import LLMUnavailableError
from src.servicio import MesaDeAyuda, abrir_checkpointer


def mesa(guion, base, conocimiento=None, checkpointer=None, email=ANA, costo=0.001, **cfg):
    m = MesaDeAyuda(ModeloGuionado(guion, costo), conocimiento or ConocimientoFalso(), MCPLocal(base, email),
                    checkpointer or InMemorySaver(), dataclasses.replace(get_settings(), **cfg))
    return m


def guion(rutas, especialista=None):
    """Router fijo; cada especialista busca una vez y responde; la síntesis dice «junto»."""
    def por_defecto(m):
        return dice("parte") if m[-1]["role"] == "tool" else pide(("buscar_conocimiento", {"consulta": "x"}))

    def fn(m, tools, esquema):
        if esquema:
            return rutea(*rutas)
        return (especialista or por_defecto)(m) if tools else dice("junto")
    return fn


@pytest.mark.parametrize("propuesta, dominios", [
    ({"intenciones": [{"dominio": "Legales", "tarea": "x"}, {"dominio": "HR", "tarea": "y"}]}, ["HR"]),
    ({"intenciones": [{"dominio": "otros", "tarea": "x"}, {"dominio": "IT", "tarea": "y"}]}, ["IT"]),
    ({"intenciones": [{"dominio": "otros", "tarea": "x"}]}, []),
    ({"intenciones": [{"dominio": "HR"}, "HR", None, {"dominio": ["HR"], "tarea": "x"}, {"dominio": "HR", "tarea": " "}]}, []),
    ({"intenciones": "HR"}, []), ("texto", []), (None, []), ({}, []),
])
def test_validar_ruteo(propuesta, dominios):
    assert [i["dominio"] for i in validar_ruteo(propuesta).intenciones] == dominios


def test_validar_ruteo_une_repetidos():
    r = validar_ruteo({"intenciones": [{"dominio": "HR", "tarea": "a"}, {"dominio": "HR", "tarea": "b"}]})
    assert r.intenciones == [{"dominio": "HR", "tarea": "a · b"}]


def test_un_dominio_no_paga_sintesis(base):
    s = mesa(guion([("HR", "vacaciones")]), base).responder("q", lambda _: None)
    assert (s["route"], s["answer"], s["steps"], s["stop_reason"]) == (["HR"], "parte", 3, "respuesta")
    assert s["cost_usd"] == pytest.approx(0.003) and s["sources"] == ["hr_policies.md_0"]


def test_fuera_de_alcance_no_llama_especialistas(base):
    s = mesa(guion([("otros", "x")]), base).responder("q", lambda _: None)
    assert (s["route"], s["answer"], s["steps"]) == (["otros"], FUERA_DE_ALCANCE, 1)


def test_router_caido_deriva(base):
    def caido(*_):
        raise LLMUnavailableError("x")

    s = mesa(caido, base).responder("q", lambda _: None)
    assert (s["answer"], s["stop_reason"], s["route"]) == (DERIVACION, "error_duro", [])


def test_cruce_en_paralelo_con_traza_completa(base):
    barrera = threading.Barrier(2, timeout=10)  # sólo se abre si los dos especialistas corren a la vez

    class Sincronizado(ConocimientoFalso):
        def buscar(self, consulta, fuente=None):
            barrera.wait()
            return super().buscar(consulta, fuente)

    s = mesa(guion([("IT", "a"), ("Finance", "b")]), base, Sincronizado()).responder("q", lambda _: None)
    assert (s["route"], s["answer"], s["steps"]) == (["IT", "Finance"], "junto", 6)

    obs = json.loads((trazas.TRAZAS_DIR / f"{s['trace_id']}.json").read_text(encoding="utf-8"))
    ids = {o["id"]: o for o in obs}
    agentes = {o["nombre"] for o in obs if o["tipo"] == "agent"}
    assert agentes == {"nubbix-desk", "especialista IT", "especialista Finance"}
    for tool in (o for o in obs if o["tipo"] == "tool"):  # cada herramienta cuelga de su especialista
        o = tool
        while not o["nombre"].startswith("especialista"):
            o = ids[o["padre_id"]]
    assert "especialista IT" in trazas.arbol(s["trace_id"])


def test_presupuesto_de_la_consulta(base):
    n = iter(range(99))
    insistente = lambda m: pide(("buscar_conocimiento", {"consulta": f"t{next(n)}"}))
    rutas = [("HR", "a"), ("IT", "b"), ("Finance", "c")]
    s = mesa(guion(rutas, insistente), base, max_costo_usd=1.0, max_pasos_consulta=14).responder("q", lambda _: None)
    assert s["stop_reason"] == "max_pasos" and s["steps"] <= 14
    s = mesa(guion(rutas, insistente), base, costo=0.005, max_costo_usd=0.02).responder("q", lambda _: None)
    assert s["stop_reason"] == "presupuesto" and s["answer"].startswith("HR: ")  # sin pagar la síntesis


def test_falla_parcial_deriva_solo_su_parte(base):
    class ITCaido(ConocimientoFalso):
        def buscar(self, consulta, fuente=None):
            if fuente == "it_manual.md":
                raise ErrorDelSistema("x")
            return super().buscar(consulta, fuente)

    vistos = []
    base_guion = guion([("IT", "a"), ("HR", "b")])

    def fn(m, tools, esquema):
        if not tools and not esquema:
            vistos.append(m[-1]["content"])
        return base_guion(m, tools, esquema)

    s = mesa(fn, base, ITCaido()).responder("q", lambda _: None)
    assert s["stop_reason"] == "error_duro" and s["answer"] == "junto"
    assert DERIVACION in vistos[0] and "parte" in vistos[0]


def crear_segun_tarea(m):
    if m[-1]["role"] == "tool":
        return dice("listo")
    return pide(("create_ticket", {"description": f"Pedido: {m[-1]['content']}"}))


def test_dos_pausas_a_la_vez_reciben_su_decision(base, contar):
    m = mesa(guion([("IT", "teclado roto"), ("HR", "días mal")], crear_segun_tarea), base)
    decidir = lambda p: "aprobar" if p["acciones"][0]["argumentos"]["category"] == "IT" else "rechazar"
    s = m.responder("q", decidir)
    assert s["stop_reason"] == "respuesta" and contar() == 1


def test_pausa_sobrevive_al_proceso_y_es_del_empleado(base, contar, tmp_path):
    g, ruta = guion([("IT", "teclado roto")], crear_segun_tarea), tmp_path / "chk.db"
    s = mesa(g, base, checkpointer=abrir_checkpointer(ruta)).responder("q", lambda _: None)
    assert s["stop_reason"] == "confirmacion_pendiente" and contar() == 0
    assert s["pending"][0]["argumentos"]["category"] == "IT"

    with pytest.raises(ValueError):
        mesa(g, base, checkpointer=abrir_checkpointer(ruta), email=BRUNO).reanudar(s["thread_id"], "aprobar")
    otra = mesa(g, base, checkpointer=abrir_checkpointer(ruta))
    final = otra.reanudar(s["thread_id"], "aprobar")
    assert final["stop_reason"] == "respuesta" and final["steps"] == 3 and contar() == 1
    with pytest.raises(ValueError):  # no se puede aprobar dos veces
        otra.reanudar(s["thread_id"], "aprobar")


@pytest.mark.parametrize("consulta", ["", "   ", "x" * 2001])
def test_consulta_invalida(consulta, base):
    with pytest.raises(ValueError):
        mesa(guion([]), base).responder(consulta, lambda _: None)


def test_la_traza_reproduce_la_salida_y_no_muestra_el_email(base):
    def guion(mensajes, tools, esquema):
        if esquema:
            return rutea(("IT", "crear un ticket: VPN"))
        return dice("Listo.") if mensajes[-1]["role"] == "tool" else pide(("create_ticket", {"description": "No anda la VPN"}))

    mesa = MesaDeAyuda(ModeloGuionado(guion), ConocimientoFalso(), MCPLocal(base), InMemorySaver())
    pausada = mesa.responder("ticket", lambda _: None, sesion="lunes")
    final = mesa.reanudar(pausada["thread_id"], "aprobar")
    completa = mesa.responder("ticket por la VPN", lambda _: "aprobar", sesion="lunes")

    raices = [trazas.leer(s["trace_id"])[0] for s in (pausada, final, completa)]
    assert {r["metadata"]["sesion"] for r in raices} == {f"{trazas.seudonimo(ANA)}:lunes"}
    assert all(r["metadata"]["version"] for r in raices)
    assert {"ruta:IT", "parada:respuesta"} <= set(raices[2]["metadata"]["etiquetas"])
    assert not any(ANA in p.read_text(encoding="utf-8") for p in trazas.TRAZAS_DIR.glob("*.json"))

    t = desde_traza(trazas.leer(completa["trace_id"]))
    assert diferencias(completa, t) == [] and t["pedidos_sensibles"] == 1
    assert diferencias({**completa, "steps": 9, "route": ["HR"]}, t) == ["route: sistema ['HR'], traza ['IT']",
                                                                     "steps: sistema 9, traza 3"]


def test_seudonimo_estable_y_distinto_por_empleado(monkeypatch):
    assert trazas.seudonimo(ANA) == trazas.seudonimo(ANA.upper()) != trazas.seudonimo("bruno.diaz@nubbix.com")
    antes = trazas.seudonimo(ANA)
    monkeypatch.setenv("SEUDONIMO_CLAVE", "otra")
    assert trazas.seudonimo(ANA) != antes


def test_una_llamada_fallida_no_es_un_paso_pero_queda_como_error(base):
    def guion(mensajes, tools, esquema):
        raise LLMUnavailableError("404: modelo retirado")

    s = mesa(guion, base).responder("hola", lambda _: None)
    t = desde_traza(trazas.leer(s["trace_id"]))
    assert diferencias(s, t) == [] and t["steps"] == 0 and t["errores"] >= 1 and t["stop_reason"] == "error_duro"
