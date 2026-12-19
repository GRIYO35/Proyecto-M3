"""Batería contra el server MCP real, como proceso separado. El cliente se porta mal a propósito."""

import sqlite3

import pytest
from conftest import ANA, BRUNO

from mcp_server.server import MAX_LLAMADAS_SESION
from src.errores import ErrorDeEntrada, ErrorDelSistema, ErrorDePermisos, ErrorTransitorio, ejecutar_con_triage
from src.mcp_cliente import ClienteMCP


@pytest.fixture
def db(tmp_path):
    return tmp_path / "tickets.db"


@pytest.fixture
def cliente(db):
    with ClienteMCP(ANA, tickets_db=db) as c:
        yield c


def auditoria(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT employee_email, herramienta, resultado FROM auditoria ORDER BY id").fetchall()
    finally:
        con.close()


def test_crear_consultar_e_idempotencia(cliente):
    t = cliente.llamar("create_ticket", {"category": "IT", "description": "No anda la VPN"})
    assert t["creado"] and t["status"] == "OPEN"
    repetido = cliente.llamar("create_ticket", {"category": "IT", "description": " No anda  la VPN"})
    assert repetido["ya_existia"] and repetido["ticket_id"] == t["ticket_id"]
    assert cliente.llamar("get_ticket_status", {"ticket_id": t["ticket_id"].lower()})["encontrado"]


def test_ticket_ajeno_es_igual_a_inexistente(cliente, db):
    t = cliente.llamar("create_ticket", {"category": "HR", "description": "Dato privado de Ana"})["ticket_id"]
    with ClienteMCP(BRUNO, tickets_db=db) as otro:
        ajeno, inexistente = (otro.llamar("get_ticket_status", {"ticket_id": i}) for i in (t, "TICK-ZZZZZZ"))
    assert {**ajeno, "ticket_id": ""} == {**inexistente, "ticket_id": ""} and ajeno["encontrado"] is False


@pytest.mark.parametrize("herramienta, args", [
    ("get_ticket_status", {"ticket_id": "' OR 1=1 --"}),
    ("get_ticket_status", {"ticket_id": "TICK-1"}),
    ("get_ticket_status", {"ticket_id": "T" * 500}),
    ("get_ticket_status", {}),
    ("create_ticket", {"category": "Legales", "description": "Descripción válida"}),
    ("create_ticket", {"category": "IT", "description": "corta"}),
    ("create_ticket", {"category": "IT", "description": " " * 50}),
    ("create_ticket", {"category": "IT", "description": "x" * 1001}),
])
def test_entradas_invalidas(cliente, herramienta, args):
    with pytest.raises(ErrorDeEntrada):
        cliente.llamar(herramienta, args)


def test_no_se_puede_suplantar_la_identidad(cliente, db):
    cliente.llamar("create_ticket", {"category": "IT", "description": "No anda la VPN", "employee_email": BRUNO})
    con = sqlite3.connect(db)
    assert con.execute("SELECT DISTINCT employee_email FROM tickets").fetchall() == [(ANA,)]
    con.close()


def test_el_rol_de_lectura_no_puede_crear(db):
    with ClienteMCP(ANA, "lectura", db) as c:
        assert list(c.specs) == ["get_ticket_status"]
        with pytest.raises(ErrorDePermisos):
            c.llamar("create_ticket", {"category": "IT", "description": "No anda la VPN"})


@pytest.mark.parametrize("email, rol", [("ana@gmail.com", "gestion"), ("", "gestion"), (ANA, "admin")])
def test_sin_sesion_valida_no_arranca(email, rol, db):
    with pytest.raises(ErrorDelSistema):
        ClienteMCP(email, rol, db)


def test_limite_por_sesion_y_auditoria(cliente, db):
    for _ in range(MAX_LLAMADAS_SESION):
        cliente.llamar("get_ticket_status", {"ticket_id": "TICK-ZZZZZZ"})
    with pytest.raises(ErrorDelSistema):
        cliente.llamar("get_ticket_status", {"ticket_id": "TICK-ZZZZZZ"})
    filas = auditoria(db)
    assert filas[0] == (ANA, "get_ticket_status", "no_encontrado") and filas[-1][2] == "limite"


def test_falla_interna_no_filtra_detalles(cliente, db):
    con = sqlite3.connect(db)
    con.execute("ALTER TABLE tickets RENAME COLUMN created_at TO otra")
    con.commit()
    con.close()
    with pytest.raises((ErrorDelSistema, ErrorTransitorio)) as e:
        cliente.llamar("create_ticket", {"category": "IT", "description": "No anda la VPN"})
        cliente.llamar("get_ticket_status", {"ticket_id": "TICK-ZZZZZZ"})
    assert "otra" not in str(e.value) and "column" not in str(e.value)


def test_si_el_server_se_cae_el_reintento_lo_relanza(cliente):
    cliente.cerrar()
    r = ejecutar_con_triage(lambda: cliente.llamar("get_ticket_status", {"ticket_id": "TICK-ZZZZZZ"}))
    assert r.ok and r.contenido["encontrado"] is False
