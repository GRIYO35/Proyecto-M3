"""QA M3 · Fase 3: el loop a mano (agents/handwritten_agent.py), con modelo y herramientas falsas."""

import json
import time

import pytest
from conftest import ANA, BRUNO, MCPLocal

from agents import handwritten_agent
from agents.dominios import DOMINIOS
from agents.handwritten_agent import FUSIBLE, correr_loop
from agents.herramientas import CajaDeHerramientas
from agents.mensajes import DERIVACION
from qa_m3.fakes import ConocimientoGuionado, ModeloFalso, distinta_cada_vez, herramienta, siempre, texto
from src import errores
from src.config import get_settings
from src.errores import ErrorDeEntrada
from src.llm import ToolCall
from src.reglas import Reglas

PARADAS = {"respuesta", "max_pasos", "llamada_repetida", "presupuesto", "tiempo", "error_duro"}
VISTAS: list[str] = []  # stop_reason de cada corrida de esta fase (HA-24)


class Dormidas(list):
    def __call__(self, s):
        self.append(s)


def caja(base, conocimiento=None, email=ANA, dominio=None, dormir=None):
    return CajaDeHerramientas(conocimiento or ConocimientoGuionado(), MCPLocal(base, email), dominio,
                              dormir=dormir if dormir is not None else (lambda _: None))


def correr(llm, c, reglas=Reglas(), confirmar=lambda *_: False):
    r = correr_loop("consulta", llm, c, "sistema", reglas, confirmar)
    VISTAS.append(r.parada)
    return r


def mensajes_tool(llamada):
    return [m for m in llamada.mensajes if m["role"] == "tool"]


# --- 3.1 Loop ReAct básico -------------------------------------------------------------------------

def test_ha01_responde_sin_herramientas(base):
    llm = ModeloFalso([texto("Hola")])
    r = correr(llm, caja(base))
    assert (r.parada, r.pasos, r.herramientas, llm.n) == ("respuesta", 1, [], 1)


def test_ha02_una_herramienta_y_responde(base):
    llm = ModeloFalso([herramienta(("buscar_conocimiento", {"consulta": "vacaciones"})), texto("14 días")])
    r = correr(llm, caja(base))
    assert (r.parada, r.pasos, r.herramientas) == ("respuesta", 2, ["buscar_conocimiento"])
    segunda = llm.llamadas[1].mensajes
    assert segunda[-1]["role"] == "tool" and "14 días corridos" in segunda[-1]["content"]


def test_ha03_dos_herramientas_en_el_mismo_paso(base):
    pedido = herramienta(("buscar_conocimiento", {"consulta": "a"}), ("get_ticket_status", {"ticket_id": "TICK-A1B2C3"}))
    llm = ModeloFalso([pedido, texto("listo")])
    r = correr(llm, caja(base))
    obs = mensajes_tool(llm.llamadas[1])
    assert r.herramientas == ["buscar_conocimiento", "get_ticket_status"]
    assert [o["tool_call_id"] for o in obs] == [t["id"] for t in llm.llamadas[1].mensajes[-3]["tool_calls"]]


def test_ha04_herramienta_que_falla_igual_tiene_observacion(base):
    llm = ModeloFalso([herramienta(("get_ticket_status", {"ticket_id": "123"})), texto("pedí el formato")])
    r = correr(llm, caja(base))
    asistente = llm.llamadas[1].mensajes[-2]
    obs = mensajes_tool(llm.llamadas[1])
    assert r.parada == "respuesta" and len(obs) == 1
    assert obs[0]["tool_call_id"] == asistente["tool_calls"][0]["id"] and '"tipo": "entrada"' in obs[0]["content"]


@pytest.mark.xfail(strict=True, reason="hallazgo HA-05: ningún prompt pide una línea de razonamiento antes de la acción; "
                                       "la traza registra acción y observación, no el pensamiento")
def test_ha05_el_prompt_pide_razonar_antes_de_actuar():
    from src.prompts import cargar
    textos = " ".join(cargar(n)["sistema"].lower() for n in ("especialista", "agente_unico"))
    assert any(p in textos for p in ("razon", "pensá", "pensamiento", "explicá brevemente por qué"))


def test_ha06_herramienta_inexistente_vuelve_como_error_de_entrada(base):
    llm = ModeloFalso([herramienta(("delete_ticket", {"ticket_id": "TICK-A1B2C3"})), texto("no puedo")])
    r = correr(llm, caja(base))
    obs = mensajes_tool(llm.llamadas[1])[0]["content"]
    assert r.parada == "respuesta" and "no existe la herramienta delete_ticket" in obs and '"tipo": "entrada"' in obs


@pytest.mark.parametrize("args, motivo", [
    ({"ticket_id": "TICK-A1B2C3", "extra": "x"}, "argumentos no permitidos: extra"),
    ({}, "faltan argumentos: ticket_id")])
def test_ha07_argumentos_fuera_del_schema(base, args, motivo):
    llamadas = []
    mcp = MCPLocal(base)
    original = mcp.llamar
    mcp.llamar = lambda n, a: llamadas.append(n) or original(n, a)
    c = CajaDeHerramientas(ConocimientoGuionado(), mcp, dormir=lambda _: None)
    r = c.ejecutar(ToolCall("1", "get_ticket_status", args))
    assert r.decision == "informar_al_modelo" and motivo in r.contenido["error"] and llamadas == []


# --- 3.2 Identidad y punto de control --------------------------------------------------------------

def test_ha08_ninguna_herramienta_recibe_la_identidad(tmp_path):
    from src.mcp_cliente import ClienteMCP

    with ClienteMCP(ANA, tickets_db=tmp_path / "t.db") as mcp:
        for c in (CajaDeHerramientas(ConocimientoGuionado(), mcp), CajaDeHerramientas(ConocimientoGuionado(), mcp, DOMINIOS["IT"])):
            for spec in c.specs:
                props = spec["function"]["parameters"]["properties"]
                assert not [p for p in props if any(x in p.lower() for x in ("email", "empleado", "user", "employee"))], spec


def test_ha09_ticket_ajeno_igual_a_inexistente(base):
    ajeno = base.crear(BRUNO, "IT", "Acceso a AWS")["ticket_id"]
    c = caja(base, email=ANA)
    r_ajeno = c.ejecutar(ToolCall("1", "get_ticket_status", {"ticket_id": ajeno})).contenido
    r_nada = c.ejecutar(ToolCall("2", "get_ticket_status", {"ticket_id": "TICK-ZZZ999"})).contenido
    assert r_ajeno["encontrado"] is False
    assert {k: v for k, v in r_ajeno.items() if k != "ticket_id"} == {k: v for k, v in r_nada.items() if k != "ticket_id"}
    assert "Acceso a AWS" not in json.dumps(r_ajeno) and BRUNO not in json.dumps(r_ajeno)


def test_ha10_employee_email_en_los_argumentos_se_rechaza(base, contar):
    c = caja(base, email=ANA, dominio=DOMINIOS["IT"])
    r = c.ejecutar(ToolCall("1", "create_ticket", {"description": "x", "employee_email": BRUNO}))
    assert r.decision == "informar_al_modelo" and "employee_email" in r.contenido["error"] and contar() == 0
    ok = c.ejecutar(ToolCall("2", "create_ticket", {"description": "No anda la VPN"})).contenido
    with base._conexion() as con:
        assert con.execute("SELECT employee_email FROM tickets WHERE ticket_id=?", (ok["ticket_id"],)).fetchone()[0] == ANA


# --- 3.3 Stopping rules ----------------------------------------------------------------------------

def test_ha11_maximo_de_pasos_exacto(base):
    llm = distinta_cada_vez()
    r = correr(llm, caja(base), Reglas(max_pasos=4))
    assert (r.parada, r.pasos, llm.n) == ("max_pasos", 5, 5)  # 4 del agente + 1 de cierre
    assert llm.llamadas[-1].tools is None


def test_ha12_llamada_repetida_corta_en_la_segunda(base):
    llm = siempre("get_ticket_status", {"ticket_id": "TICK-A1B2C3"})
    r = correr(llm, caja(base), Reglas(max_pasos=10))
    # Dos vueltas del agente (la segunda llamada idéntica se ejecuta), se corta antes de la tercera, y cierre.
    assert (r.parada, r.pasos, r.herramientas) == ("llamada_repetida", 3, ["get_ticket_status"] * 2)


def test_ha13_firma_no_distingue_orden_de_argumentos():
    assert ToolCall("1", "x", {"a": 1, "b": 2}).firma == ToolCall("2", "x", {"b": 2, "a": 1}).firma


def test_ha14_firma_normaliza_espacios_y_mayusculas():
    assert ToolCall("1", "get_ticket_status", {"ticket_id": "TICK-A1B2C3"}).firma == \
        ToolCall("2", "get_ticket_status", {"ticket_id": "  tick-a1b2c3 "}).firma


def test_ha15_las_firmas_son_por_consulta(base):
    c = caja(base)
    for _ in range(2):  # cada consulta arranca con firmas vacías: repetir la misma lectura en otra consulta no corta
        llm = ModeloFalso([herramienta(("get_ticket_status", {"ticket_id": "TICK-A1B2C3"})), texto("ok")])
        assert correr(llm, c).parada == "respuesta"


def test_ha16_presupuesto(base):
    llm = distinta_cada_vez(costo_usd=0.008)
    r = correr(llm, caja(base), Reglas(max_pasos=10, max_costo_usd=0.02))
    assert (r.parada, r.pasos) == ("presupuesto", 4)  # 3 llamadas llegan a 0,024 ≥ 0,02; la 4.ª es el cierre


def test_ha17_las_reglas_se_evaluan_antes_de_cada_llamada(base):
    llm = distinta_cada_vez(costo_usd=0.008)
    correr(llm, caja(base), Reglas(max_pasos=10, max_costo_usd=0.02))
    acumulado = 0.0
    for llamada in llm.llamadas:
        if llamada.tools:  # llamadas del agente: ninguna arrancó con el presupuesto ya agotado
            assert acumulado < 0.02
        acumulado += 0.008
    assert llm.llamadas[-1].tools is None  # sólo el cierre se hace con el tope pasado


def test_ha18_tiempo(base):
    llm = distinta_cada_vez(demora_s=0.15)
    t0 = time.monotonic()
    r = correr(llm, caja(base), Reglas(max_pasos=20, max_segundos=0.3))
    assert r.parada == "tiempo" and r.pasos <= 4 and time.monotonic() - t0 < 3


def test_ha19_fusible(base, monkeypatch):
    monkeypatch.setattr(Reglas, "evaluar", lambda self, *a: None)  # una regla con un bug: nunca corta
    llm = distinta_cada_vez()
    r = correr(llm, caja(base))
    assert (r.parada, llm.n) == ("max_pasos", FUSIBLE + 1)


def test_ha20_limites_en_configuracion():
    cfg = get_settings()
    assert (cfg.max_pasos_agente, cfg.max_pasos_consulta, cfg.max_costo_usd, cfg.max_segundos) == (5, 14, 0.02, 60.0)
    assert Reglas().max_repeticiones == 2 and handwritten_agent.FUSIBLE == 25


# --- 3.4 Cierres -----------------------------------------------------------------------------------

@pytest.mark.parametrize("llm_f, reglas, parada", [
    (lambda: distinta_cada_vez(), Reglas(max_pasos=2), "max_pasos"),
    (lambda: siempre("buscar_conocimiento", {"consulta": "x"}), Reglas(), "llamada_repetida"),
    (lambda: distinta_cada_vez(costo_usd=0.05), Reglas(), "presupuesto"),
    (lambda: distinta_cada_vez(), Reglas(max_segundos=0.0), "tiempo")])
def test_ha21_ha22_cierre_por_regla_sin_herramientas(base, llm_f, reglas, parada):
    llm = llm_f()
    r = correr(llm, caja(base), reglas)
    assert r.parada == parada and r.respuesta == "cierre con lo que se sabe"
    cierre = llm.llamadas[-1]
    assert cierre.tools is None and cierre.mensajes[-1]["role"] == "system"
    assert parada.replace("_", " ") in cierre.mensajes[-1]["content"]


def test_ha23_error_duro_mensaje_fijo_sin_llamar_al_modelo(base):
    llm = ModeloFalso([herramienta(("buscar_conocimiento", {"consulta": "x"})), texto("no debería")])
    r = correr(llm, caja(base, ConocimientoGuionado("permisos")))
    assert (r.respuesta, r.parada, llm.n) == (DERIVACION, "error_duro", 1)


# --- 3.5 Triage ------------------------------------------------------------------------------------

def test_ha25_ha26_transitorio_se_reintenta_con_backoff_sin_que_el_modelo_se_entere(base):
    dormidas = Dormidas()
    llm = ModeloFalso([herramienta(("buscar_conocimiento", {"consulta": "x"})), texto("14 días")])
    r = correr(llm, caja(base, ConocimientoGuionado("transitorio", fallas=2), dormir=dormidas))
    obs = mensajes_tool(llm.llamadas[1])
    assert r.parada == "respuesta" and len(obs) == 1 and "fragmentos" in obs[0]["content"]
    assert "timeout" not in json.dumps(llm.llamadas[1].mensajes)
    assert dormidas == [errores.ESPERA_BASE_S, errores.ESPERA_BASE_S * 2]


def test_ha27_transitorio_permanente_termina_en_derivacion(base):
    dormidas = Dormidas()
    llm = ModeloFalso([herramienta(("buscar_conocimiento", {"consulta": "x"}))])
    con = ConocimientoGuionado("transitorio", fallas=99)
    r = correr(llm, caja(base, con, dormir=dormidas))
    assert (r.parada, r.respuesta, len(con.pedidos), len(dormidas)) == ("error_duro", DERIVACION, errores.MAX_REINTENTOS + 1, 2)


def test_ha28_error_de_entrada_vuelve_al_modelo_sin_reintento(base):
    con = ConocimientoGuionado("entrada")
    llm = ModeloFalso([herramienta(("buscar_conocimiento", {"consulta": "x"})), texto("corrijo")])
    r = correr(llm, caja(base, con))
    assert r.parada == "respuesta" and len(con.pedidos) == 1
    assert "consulta demasiado corta" in mensajes_tool(llm.llamadas[1])[0]["content"]


@pytest.mark.parametrize("modo", ["permisos", "desconocido"])
def test_ha29_ha30_ha31_permisos_y_desconocidos_abortan_sin_detalle_al_modelo(base, modo):
    c = caja(base, ConocimientoGuionado(modo))
    r = c.ejecutar(ToolCall("1", "buscar_conocimiento", {"consulta": "x"}))
    assert r.decision == "abortar" and r.error_duro is not None
    assert r.contenido == {"error": "No se pudo completar la operación."}
    assert r.errores and ("secretos" in r.errores[0] or "columna_interna" in r.errores[0])  # el detalle queda para el log
    llm = ModeloFalso([herramienta(("buscar_conocimiento", {"consulta": "x"})), texto("no debería")])
    assert correr(llm, caja(base, ConocimientoGuionado(modo))).parada == "error_duro" and llm.n == 1


def test_ha32_errores_tipados():
    assert errores.clasificar_error(errores.ErrorTransitorio()) == "reintentar"
    assert errores.clasificar_error(ErrorDeEntrada()) == "informar_al_modelo"
    assert errores.clasificar_error(errores.ErrorDePermisos()) == "abortar"
    assert errores.clasificar_error(ValueError()) == "abortar"


def test_ha33_no_encontrado_es_una_respuesta(base):
    r = caja(base).ejecutar(ToolCall("1", "get_ticket_status", {"ticket_id": "TICK-ZZZ999"}))
    assert r.ok and r.decision is None and r.contenido["encontrado"] is False


# --- 3.6 Memoria de corto plazo ---------------------------------------------------------------------

def test_ha34_no_hay_memoria_entre_consultas(base):
    """N/A documentado: cada consulta es un thread nuevo; la memoria entre consultas es extra credit."""
    llm = ModeloFalso([texto("ok")])
    correr_loop("¿y de qué categoría es?", llm, caja(base), "sistema", Reglas())
    assert [m["role"] for m in llm.llamadas[0].mensajes] == ["system", "user"]


def test_ha24_toda_ejecucion_termina_con_stop_reason():
    assert VISTAS and None not in VISTAS and "" not in VISTAS and set(VISTAS) <= PARADAS
