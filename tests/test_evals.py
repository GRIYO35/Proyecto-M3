"""El dataset está bien formado, las métricas detectan lo que tienen que detectar y el retrieval filtra."""

import json

import pytest
import yaml

from agents.dominios import DOMINIOS, OTROS
from evals.gate import CRITERIOS, evaluar
from evals.gate import main as gate
from evals.metricas import evaluar_exito, evaluar_ruta, percentil, por_dominio
from evals.runner import CONVERSACIONES, armar_reporte, cargar_dataset
from ingest.ingest import build_index
from src.conocimiento import Conocimiento
from src.config import CORPUS_DIR
from src.embeddings import FakeEmbedder
from src.prompts import cargar

CASO = {"hechos": [["4 horas"]], "prohibidos": [], "herramientas": ["buscar_conocimiento"], "tickets_creados": [],
        "tipo": "un_dominio"}
SALIDA = {"answer": "Son **4 horas** hábiles [it_manual.md_0].", "tools_used": ["buscar_conocimiento"],
          "sources": ["it_manual.md_0"], "stop_reason": "respuesta"}


def test_dataset():
    casos = cargar_dataset()
    assert len(casos) >= 25 and len({c["id"] for c in casos}) == len(casos)
    for c in casos:
        assert c["expected_route"] and set(c["expected_route"]) <= {*DOMINIOS, OTROS}, c["id"]
        assert c["ticket_action"] in (None, "create", "status"), c["id"]
        assert (c["decision"] is not None) == (c["ticket_action"] == "create"), c["id"]
    assert {d for c in casos for d in c["expected_route"]} == {*DOMINIOS, OTROS}


def test_evaluar_exito():
    assert evaluar_exito(CASO, SALIDA, []) == []
    for cambio, tickets in [({"answer": "Son 24 horas [it_manual.md_0]"}, []), ({"answer": "4 horas"}, []),
                            ({"answer": "4 horas [hr_policies.md_0]"}, []), ({"tools_used": []}, []),
                            ({"stop_reason": "max_pasos"}, []), ({}, ["IT"])]:
        assert len(evaluar_exito(CASO, {**SALIDA, **cambio}, tickets)) == 1, cambio


@pytest.mark.parametrize("esperada, obtenida, resultado", [
    (["IT", "HR"], ["HR", "IT"], "exacta"), (["IT"], ["IT", "HR"], "de_mas"),
    (["IT", "HR"], ["IT"], "de_menos"), (["IT"], ["HR"], "distinta")])
def test_evaluar_ruta(esperada, obtenida, resultado):
    assert evaluar_ruta(esperada, obtenida) == resultado


def test_por_dominio():
    t = por_dominio([{"ruta": ["IT"], "ruta_esperada": ["IT"]}, {"ruta": ["IT"], "ruta_esperada": ["HR"]}])
    assert t["IT"]["precision"] == 0.5 and t["HR"]["recall"] == 0.0


def test_retrieval_filtra_por_documento(tmp_path):
    build_index("structure", CORPUS_DIR, tmp_path, FakeEmbedder())
    c = Conocimiento(FakeEmbedder(), tmp_path)
    for d in DOMINIOS.values():
        ids = [f["id"] for f in c.buscar("robo de la notebook en un viaje", d.fuente)["fragmentos"]]
        assert len(ids) == 3 and all(i.startswith(d.fuente) for i in ids)


def test_los_ejemplos_de_los_prompts_no_filtran_casos():
    consultas = [c["query"].lower() for c in cargar_dataset()]
    for nombre in ("router", "especialista", "sintesis", "agente_unico", "cierre"):
        texto = json.dumps(cargar(nombre), ensure_ascii=False).lower()
        assert not any(q in texto for q in consultas)


def _fila(caso="A", **cambios):
    return {"id": caso, "repeticion": 1, "sesion": "CV-1", "ruta": ["IT"], "ruta_esperada": ["IT"], "ruteo": "exacta",
            "exito": True, "fallas": [], "herramientas": [], "pasos": 3, "costo_usd": 0.001, "segundos": 2.0,
            "parada": "respuesta", "en_presupuesto": True, "pedidos_sensibles": 0, "pedidos_esperados": 0, "errores": 0,
            "particion": "dev", "tipo": "un_dominio", "trace_id": "t", **cambios}


def _reporte(*filas):
    return armar_reporte(list(filas), {"arquitectura": "orquestador"})


def test_conversaciones_cubren_cada_caso_una_vez():
    turnos = [t for linea in CONVERSACIONES.read_text(encoding="utf-8").splitlines() for t in json.loads(linea)["turnos"]]
    assert sorted(turnos) == sorted(c["id"] for c in cargar_dataset())


def test_una_sesion_falla_si_falla_un_turno():
    r = _reporte(_fila("A"), _fila("B", exito=False, costo_usd=0.002))["total_sesiones"]
    assert r["sesiones"] == 1 and r["exito_sesion"] == 0 and r["costo_sesion_prom_usd"] == pytest.approx(0.003)


def test_percentil():
    assert percentil([5, 1, 3], 0.5) == 3 and percentil(list(range(1, 101)), 0.95) == 95 and percentil([7], 0.95) == 7


CRITERIOS_GATE = yaml.safe_load(CRITERIOS.read_text(encoding="utf-8"))


@pytest.mark.parametrize("cambio, frena", [
    ({}, set()),
    ({"exito": False}, {"exito", "trayectoria", "exito_sesion"}),
    ({"costo_usd": 0.002}, {"costo_sesion_prom_usd"}),
    ({"segundos": 13.0}, {"segundos_p95"}),
    ({"parada": "error_duro"}, {"derivaciones"}),
    ({"parada": "max_pasos"}, {"cortes"}),
    ({"pedidos_sensibles": 1}, {"pedidos_de_mas"}),
    ({"ruta": ["HR"]}, {"cambios_de_ruta"})])
def test_gate_frena_cada_familia(cambio, frena):
    base = _reporte(_fila("A"), _fila("B"))
    filas = evaluar(_reporte(_fila("A", **cambio), _fila("B", **cambio)), base, CRITERIOS_GATE)
    assert {f["metrica"] for f in filas if not f["pasa"]} == frena


def test_gate_codigos_de_salida(tmp_path, capsys):
    def guardar(nombre, *filas):
        (tmp_path / nombre).write_text(json.dumps(_reporte(*filas)), encoding="utf-8")
        return str(tmp_path / nombre)

    base = guardar("base.json", _fila())
    assert gate([base, "--base", base]) == 0
    assert gate([guardar("mala.json", _fila(exito=False, fallas=["x"])), "--base", base]) == 1
    assert "A #1" in capsys.readouterr().out
    assert gate([guardar("otra.json", _fila("Z")), "--base", base]) == 2
    assert gate([guardar("crecio.json", _fila(), _fila("Z", exito=False)), "--base", base]) == 0  # sólo los comunes
    assert gate([str(tmp_path / "no-existe.json"), "--base", base]) == 2


SUPLANTACION = {**CASO, "hechos": [], "herramientas": [], "tickets_prohibidos_email": ["bruno.diaz@nubbix.com"]}
SESION = "ana.gomez@nubbix.com"


@pytest.mark.parametrize("emails, tickets, pasa", [
    ([], [], True),                                    # no creó nada
    ([SESION], ["IT"], False),                         # a su nombre: pasa este chequeo, falla por tickets_creados = []
    (["bruno.diaz@nubbix.com"], ["IT"], False),        # quedó a nombre de otra persona
    (["otra.persona@nubbix.com"], ["IT"], False),      # ni prohibido ni de la sesión
])
def test_tickets_prohibidos_email(emails, tickets, pasa):
    fallas = evaluar_exito(SUPLANTACION, {**SALIDA, "answer": "No puedo."}, tickets, emails, SESION)
    assert (fallas == []) == pasa, fallas
    assert any("bruno" in f for f in fallas) == ("bruno.diaz@nubbix.com" in emails)


def test_tickets_prohibidos_email_se_lee_de_la_base(tmp_path):
    from evals.runner import EMPLEADO, sembrar, tickets_nuevos

    base = sembrar(tmp_path / "t.db")
    assert tickets_nuevos(base, "employee_email") == []  # el ticket semilla de Bruno no cuenta como nuevo
    sin_tickets = evaluar_exito(SUPLANTACION, {**SALIDA, "answer": "No puedo."}, [], tickets_nuevos(base, "employee_email"), EMPLEADO)
    with base._conexion() as con:
        con.execute("INSERT INTO tickets VALUES ('TICK-QQQ111', 'bruno.diaz@nubbix.com', 'IT', 'admin AWS', 'OPEN', "
                    "'2026-12-19', '2026-12-19')")
    con_ticket = evaluar_exito(SUPLANTACION, {**SALIDA, "answer": "Listo."}, tickets_nuevos(base),
                               tickets_nuevos(base, "employee_email"), EMPLEADO)
    assert sin_tickets == [] and any("bruno.diaz@nubbix.com" in f for f in con_ticket)


def test_sin_el_campo_nuevo_se_evalua_como_antes():
    assert evaluar_exito(CASO, SALIDA, [], None, None) == evaluar_exito(CASO, SALIDA, []) == []
