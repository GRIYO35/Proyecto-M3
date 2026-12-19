"""QA M3 · Fase 4: el grafo LangGraph (agente y orquestador), con modelo y herramientas falsas."""

import dataclasses
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import get_type_hints

import pytest
from conftest import ANA, ConocimientoFalso, MCPLocal, rutea
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agents.dominios import DOMINIOS
from agents.grafo_agente import EstadoAgente, construir_agente, entrada_agente
from agents.herramientas import CajaDeHerramientas
from agents.mensajes import DERIVACION
from agents.orquestador import EstadoMesa, construir_orquestador
from qa_m3.fakes import ConocimientoGuionado, ModeloFalso, distinta_cada_vez, herramienta, siempre, texto
from src import servicio
from src.config import ROOT, get_settings
from src.reglas import Reglas
from src.servicio import MesaDeAyuda

PROCESO = Path(__file__).with_name("_proceso_lg18.py")


def agente(llm, base, reglas=Reglas(), conocimiento=None, checkpointer=None):
    caja = CajaDeHerramientas(conocimiento or ConocimientoGuionado(), MCPLocal(base), dormir=lambda _: None)
    return construir_agente(llm, caja, "sistema", reglas, checkpointer or InMemorySaver())


def invocar(grafo, reglas=Reglas(), thread="t1", consulta="consulta"):
    cfg = {"configurable": {"thread_id": thread}, "recursion_limit": 50}
    return grafo.invoke(entrada_agente(consulta, reglas.max_pasos, reglas.max_costo_usd), cfg), cfg


def orquestador_falso(base, guion_especialista, **cfg):
    """Mesa completa: el router manda todo a IT y el especialista sigue `guion_especialista`."""
    def guion(m, tools, esquema):
        return rutea(("IT", "la tarea")) if esquema else guion_especialista(m, tools, esquema)

    llm = ModeloFalso(guion)
    mesa = MesaDeAyuda(llm, ConocimientoFalso(), MCPLocal(base), InMemorySaver(),
                       dataclasses.replace(get_settings(), **cfg))
    return mesa, llm


# --- 4.1 Estructura --------------------------------------------------------------------------------

def test_lg01_estado_tipado():
    for estado in (EstadoAgente, EstadoMesa):
        tipos = get_type_hints(estado, include_extras=True)
        assert tipos and all(t is not None for t in tipos.values())
    assert {"pasos", "costo_usd", "parada", "firmas", "mensajes"} <= set(get_type_hints(EstadoAgente))


def _grafos(base):
    llm = ModeloFalso([texto("x")])
    sub = agente(llm, base).get_graph()
    orq = construir_orquestador(llm, ConocimientoFalso(), MCPLocal(base), Reglas(), 14).get_graph()
    return sub, orq


def test_lg02_lg05_diagrama_real_sin_nodos_sueltos(base):
    sub, orq = _grafos(base)
    for g in (sub, orq):
        nodos = set(g.nodes) - {"__start__", "__end__"}
        conectados = {e.source for e in g.edges} | {e.target for e in g.edges}
        assert nodos <= conectados
    assert set(sub.nodes) >= {"control", "agente", "herramientas", "confirmacion", "cierre", "escalar"}
    assert set(orq.nodes) >= {"rutear", "especialista", "sintetizar", "fuera_de_alcance", "derivar"}
    # El archivo exportado (qa/grafo_real.mmd) tiene que corresponder a este grafo.
    mmd = (ROOT / "qa" / "grafo_real.mmd").read_text(encoding="utf-8")
    assert all(n in mmd for n in ("control", "confirmacion", "rutear", "sintetizar"))


def test_lg03_solo_se_llega_al_modelo_pasando_por_control(base):
    sub, _ = _grafos(base)
    hacia_agente = {e.source for e in sub.edges if e.target == "agente"}
    hacia_cierre = {e.source for e in sub.edges if e.target == "cierre"}
    assert hacia_agente == {"control"} and hacia_cierre == {"control"}
    assert {e.target for e in sub.edges if e.source == "herramientas"} == {"control", "escalar"}


def test_lg04_los_edges_condicionales_cubren_todos_los_casos(base):
    sub, orq = _grafos(base)
    salidas = {n: {e.target for e in sub.edges if e.source == n} for n in ("control", "agente", "herramientas")}
    assert salidas["control"] == {"agente", "cierre"}
    assert salidas["agente"] == {"herramientas", "confirmacion", "escalar", "__end__"}
    assert {e.target for e in orq.edges if e.source == "rutear"} == {"especialista", "fuera_de_alcance", "derivar"}


def test_lg06_los_nodos_devuelven_solo_lo_que_cambia(base):
    llm = ModeloFalso([herramienta(("buscar_conocimiento", {"consulta": "a"})), texto("listo")])
    grafo = agente(llm, base)
    cfg = {"configurable": {"thread_id": "t"}}
    for paso in grafo.stream(entrada_agente("x", 5, 0.02), cfg, stream_mode="updates"):
        for nodo, cambios in paso.items():
            assert "max_pasos" not in (cambios or {}) and "max_costo_usd" not in (cambios or {}), nodo


def test_lg07_el_reducer_no_duplica_mensajes(base):
    pedido = herramienta(("buscar_conocimiento", {"consulta": "a"}), ("get_ticket_status", {"ticket_id": "TICK-A1B2C3"}))
    s, _ = invocar(agente(ModeloFalso([pedido, texto("listo")]), base))
    roles = [m["role"] for m in s["mensajes"]]
    assert roles == ["user", "assistant", "tool", "tool", "assistant"]
    assert len({m["tool_call_id"] for m in s["mensajes"] if m["role"] == "tool"}) == 2


def test_lg08_recursion_limit_explicito():
    assert servicio.RECURSION_LIMIT == 50
    assert '"recursion_limit": RECURSION_LIMIT' in inspect.getsource(servicio.MesaDeAyuda._correr)


# --- 4.2 Presupuesto y stopping rules ----------------------------------------------------------------

@pytest.mark.parametrize("llm_f, reglas, parada, pasos", [
    (lambda: distinta_cada_vez(), Reglas(max_pasos=4), "max_pasos", 5),
    (lambda: siempre("get_ticket_status", {"ticket_id": "TICK-A1B2C3"}), Reglas(max_pasos=10), "llamada_repetida", 3),
    (lambda: distinta_cada_vez(costo_usd=0.008), Reglas(max_pasos=10, max_costo_usd=0.02), "presupuesto", 4),
    (lambda: distinta_cada_vez(demora_s=0.15), Reglas(max_pasos=20, max_segundos=0.3), "tiempo", None)])
def test_lg09_lg10_mismos_cortes_que_el_loop_con_cierre(base, llm_f, reglas, parada, pasos):
    llm = llm_f()
    s, _ = invocar(agente(llm, base, reglas), reglas)
    assert s["parada"] == parada and s["respuesta"] == "cierre con lo que se sabe"
    assert pasos is None or s["pasos"] == pasos
    assert llm.llamadas[-1].tools is None


def test_lg11_error_duro_escala_sin_llamar_al_modelo(base):
    llm = ModeloFalso([herramienta(("buscar_conocimiento", {"consulta": "x"})), texto("no debería")])
    s, _ = invocar(agente(llm, base, conocimiento=ConocimientoGuionado("permisos")))
    assert (s["parada"], s["respuesta"], llm.n) == ("error_duro", DERIVACION, 1)


def test_lg12_lg13_cada_consulta_arranca_con_contadores_y_firmas_en_cero(base):
    """El producto abre un thread por consulta: los contadores no se arrastran."""
    mesa, llm = orquestador_falso(
        base, lambda m, t, e: texto("ok") if m[-1]["role"] == "tool" else herramienta(("get_ticket_status", {"ticket_id": "TICK-A1B2C3"})),
        max_pasos_agente=3)
    salidas = [mesa.responder(f"consulta {i}", lambda _: None) for i in range(3)]
    assert [s["stop_reason"] for s in salidas] == ["respuesta"] * 3
    assert [s["steps"] for s in salidas] == [3, 3, 3] and len({s["thread_id"] for s in salidas}) == 3


def test_lg12_riesgo_latente_si_se_reusa_un_thread(base):
    """Documenta (no es un camino del producto): reusar el mismo thread acumula pasos por los reducers."""
    llm = ModeloFalso(lambda m, t, e: texto("ok") if m[-1]["role"] == "tool" else herramienta(("buscar_conocimiento", {"consulta": f"q{len(m)}"})))
    grafo = agente(llm, base)
    s1, _ = invocar(grafo, thread="mismo")
    s2, _ = invocar(grafo, thread="mismo")
    assert s1["pasos"] == 2 and s2["pasos"] > 2  # el segundo turno arrastra los pasos del primero


def test_lg14_parada_y_contadores_quedan_en_el_checkpoint(base):
    grafo = agente(distinta_cada_vez(), base, Reglas(max_pasos=2))
    _, cfg = invocar(grafo, Reglas(max_pasos=2))
    v = grafo.get_state(cfg).values
    assert v["parada"] == "max_pasos" and v["pasos"] == 3 and len(v["firmas"]) == 2 and v["costo_usd"] > 0


# --- 4.3 Checkpoints y threads ---------------------------------------------------------------------

def test_lg15_checkpointer_documentado():
    assert "SqliteSaver" in inspect.getsource(servicio.abrir_checkpointer)
    assert "SQLite" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_lg16_sin_memoria_entre_consultas(base):
    """N/A documentado: cada consulta tiene su thread; el segundo turno no ve el primero (extra credit no hecho)."""
    vistos = []
    mesa, _ = orquestador_falso(base, lambda m, t, e: vistos.append(m) or texto("ok"))
    mesa.responder("Mi ticket es TICK-A1B2C3", lambda _: None)
    mesa.responder("¿y de qué categoría es?", lambda _: None)
    assert "TICK-A1B2C3" not in json.dumps(vistos[-1], ensure_ascii=False)


def test_lg17_otro_thread_arranca_vacio(base):
    grafo = agente(ModeloFalso([texto("ok")]), base)
    invocar(grafo, thread="uno")
    assert grafo.get_state({"configurable": {"thread_id": "otro"}}).values == {}


def test_lg18_persistencia_entre_procesos(tmp_path):
    env = {**os.environ, "TRAZAS": "local", "PYTHONIOENCODING": "utf-8"}
    args = [str(tmp_path / "t.db"), str(tmp_path / "c.db")]

    def correr(fase):
        p = subprocess.run([sys.executable, str(PROCESO), fase, *args], capture_output=True, text=True, env=env,
                           cwd=ROOT, timeout=120, encoding="utf-8")
        assert p.returncode == 0, p.stderr[-800:]
        return json.loads(p.stdout.strip().splitlines()[-1])

    pausa = correr("pausar")
    assert (pausa["pausas"], pausa["tickets"]) == (1, 0)
    final = correr("reanudar")
    assert (final["pausas"], final["tickets"], final["parada"]) == (0, 1, "respuesta")


def test_lg19_historial_de_checkpoints(base):
    pedido = herramienta(("buscar_conocimiento", {"consulta": "a"}), ("get_ticket_status", {"ticket_id": "TICK-A1B2C3"}))
    grafo = agente(ModeloFalso([pedido, texto("listo")]), base)
    _, cfg = invocar(grafo)
    historia = list(grafo.get_state_history(cfg))
    assert len(historia) >= 5
    assert all(h.config["configurable"]["checkpoint_id"] for h in historia)
    assert {n for h in historia for n in h.next} >= {"control", "agente", "herramientas"}


def test_lg20_time_travel_crea_una_rama_y_conserva_la_historia(base):
    llm = ModeloFalso(lambda m, t, e: texto(f"respuesta {len(m)}") if m[-1]["role"] == "tool"
                      else herramienta(("buscar_conocimiento", {"consulta": "a"})))
    grafo = agente(llm, base)
    _, cfg = invocar(grafo)
    antes = list(grafo.get_state_history(cfg))
    previo = next(h for h in antes if h.next == ("agente",) and h.values["pasos"] == 1)  # antes de la 2.ª llamada
    grafo.invoke(None, previo.config)
    despues = list(grafo.get_state_history(cfg))
    ids_antes = {h.config["configurable"]["checkpoint_id"] for h in antes}
    assert ids_antes <= {h.config["configurable"]["checkpoint_id"] for h in despues} and len(despues) > len(antes)
    assert grafo.get_state(cfg).values["parada"] == "respuesta"


def test_fusible_del_grafo_falla_cerrado(base, monkeypatch):
    """Si las reglas tuvieran un bug, el recursion_limit corta el subgrafo y el orquestador deriva esa parte."""
    monkeypatch.setattr(Reglas, "evaluar", lambda self, *a: None)
    mesa, llm = orquestador_falso(base, lambda m, t, e: herramienta(("buscar_conocimiento", {"consulta": f"q{len(m)}"})))
    s = mesa.responder("consulta", lambda _: None)
    assert s["stop_reason"] == "error_duro" and s["answer"] == DERIVACION and llm.n < 60


@pytest.mark.xfail(strict=True, reason="hallazgo LG-FUS: si un especialista se cae después de gastar (recursion_limit o "
                                       "excepción), sus pasos y su costo se pierden: agents/orquestador.py:114-115 los pone en 0")
def test_lg_fus_un_especialista_caido_igual_cuenta_lo_que_gasto(base, monkeypatch):
    monkeypatch.setattr(Reglas, "evaluar", lambda self, *a: None)
    mesa, llm = orquestador_falso(base, lambda m, t, e: herramienta(("buscar_conocimiento", {"consulta": f"q{len(m)}"})))
    s = mesa.responder("consulta", lambda _: None)
    assert s["steps"] == llm.n and s["cost_usd"] == pytest.approx(llm.n * llm.costo_usd)
