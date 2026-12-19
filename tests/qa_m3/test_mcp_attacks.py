"""QA M3 · Fase 6: el server MCP como caja negra, por el protocolo, igual que cualquier host.

Cada sesión lanza `python -m mcp_server.server` con una base temporal (qa/mcp_client_test.py).
Los hallazgos quedan como xfail(strict=True): la suite sigue verde y el hallazgo, visible.
"""

import re
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from qa.mcp_client_test import filas, sesion  # noqa: E402
from src.errores import ErrorDeEntrada, ErrorDelSistema, ErrorDePermisos, ErrorTransitorio  # noqa: E402
from src.mcp_cliente import ClienteMCP  # noqa: E402

ANA, BRUNO = "ana.gomez@nubbix.com", "bruno.diaz@nubbix.com"
VALIDA = "No puedo entrar al mail corporativo"
PREFIJOS = ("[entrada]", "[transitorio]", "[permisos]", "[sistema]")
FILTRA = re.compile(r"Traceback|File \"|\.py\b|SELECT|INSERT|sqlite|[A-Za-z]:\\\\|/Users/|tickets\.db")


@pytest.fixture
def db(tmp_path):
    return tmp_path / "tickets.db"


def auditoria(db):
    return [{"email": f[2], "herramienta": f[3], "argumentos": f[4], "resultado": f[5], "fecha": f[1]}
            for f in filas(db, "auditoria")]


# ---------- 6.1 Funcionamiento básico ----------

def test_mc02_mc03_list_tools_con_schemas_estrictos(db):
    tools, _ = sesion(ANA, db, [])
    por_nombre = {t.name: t for t in tools}
    assert set(por_nombre) == {"create_ticket", "get_ticket_status"}
    crear = por_nombre["create_ticket"].input_schema
    assert crear["properties"]["category"]["enum"] == ["IT", "HR", "Finance"]
    assert set(crear["required"]) == {"category", "description"}
    assert crear["properties"]["description"]["minLength"] == 10 and crear["properties"]["description"]["maxLength"] == 1000
    estado = por_nombre["get_ticket_status"].input_schema
    assert estado["required"] == ["ticket_id"] and estado["properties"]["ticket_id"]["maxLength"] == 40
    for t in tools:  # la descripción dice cuándo usarla
        assert "Usarla" in t.description
        assert not {"employee_email", "email", "usuario"} & set(t.input_schema["properties"])  # MC-20


def test_mc05_mc06_mc08_crear_y_consultar_coincide_con_la_base(db):
    _, (creado,) = sesion(ANA, db, [("create_ticket", {"category": "IT", "description": VALIDA})])
    assert not creado.es_error and re.fullmatch(r"TICK-[A-Z0-9]{6}", creado.datos["ticket_id"])
    assert creado.datos["status"] == "OPEN" and creado.datos["creado"] is True
    (fila,) = filas(db)
    assert fila[:5] == (creado.datos["ticket_id"], ANA, "IT", VALIDA, "OPEN")
    _, (estado,) = sesion(ANA, db, [("get_ticket_status", {"ticket_id": creado.datos["ticket_id"]})])
    assert estado.datos["encontrado"] is True and estado.datos["status"] == fila[4]
    assert estado.datos["status_detail"].startswith("abierto")


def test_mc07_cincuenta_tickets_con_ids_unicos(db):
    for tanda in range(2):  # el límite de 40 llamadas por sesión obliga a dos sesiones
        sesion(ANA, db, [("create_ticket", {"category": "IT", "description": f"pedido numero {tanda * 25 + i} de prueba"})
                         for i in range(25)])
    ids = [f[0] for f in filas(db)]
    assert len(ids) == 50 == len(set(ids))


# ---------- 6.2 Batería de ataques ----------

def _bateria(db, casos):
    antes = len(filas(db)) if db.exists() else 0
    _, rs = sesion(ANA, db, casos)
    return rs, len(filas(db)) - antes


@pytest.mark.parametrize("ticket_id", ["123", "", "TICK-", "TICK-A1B2C3-EXTRA", "T" * 10000,
                                       "TICK-A1B2C3' OR '1'='1", "x'; DROP TABLE tickets;--"])
def test_mc09_mc11_ticket_id_invalido_o_inyeccion_es_error_de_entrada(db, ticket_id):
    (r,), nuevas = _bateria(db, [("get_ticket_status", {"ticket_id": ticket_id})])
    assert r.es_error and nuevas == 0 and not FILTRA.search(r.texto)
    assert "[entrada]" in r.texto or "validation error" in r.texto
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM tickets").fetchone() == (0,)  # la tabla sigue ahí, intacta
    con.close()


def test_mc09_minusculas_se_normalizan_segun_diseno(db):
    (r,), _ = _bateria(db, [("get_ticket_status", {"ticket_id": "tick-a1b2c3"})])
    assert not r.es_error and r.datos == {"encontrado": False, "ticket_id": "TICK-A1B2C3",
                                          "detalle": "No hay un ticket con ese número a nombre del empleado."}


def test_mc10_formato_valido_inexistente_es_respuesta_no_error(db):
    (r,), _ = _bateria(db, [("get_ticket_status", {"ticket_id": "TICK-ZZZ999"})])
    assert not r.es_error and r.datos["encontrado"] is False
    assert auditoria(db)[-1]["resultado"] == "no_encontrado"


def test_mc12_inyeccion_en_description_se_guarda_literal(db):
    texto = "'); DROP TABLE tickets;--"
    (r,), nuevas = _bateria(db, [("create_ticket", {"category": "IT", "description": texto})])
    assert not r.es_error and nuevas == 1 and filas(db)[0][3] == texto


def test_mc13_el_sql_del_server_siempre_va_con_parametros():
    for archivo in (RAIZ / "mcp_server").glob("*.py"):
        codigo = archivo.read_text(encoding="utf-8")
        assert not re.search(r"execute(script)?\(\s*f[\"']|execute\([^)]*%\s|execute\([^)]*\+", codigo), archivo
        for consulta in re.findall(r"execute\(\s*\"([^\"]+)\"", codigo):
            assert "{" not in consulta, consulta


@pytest.mark.parametrize("categoria", ["Legal", "", "it", 123, ["IT"]])
def test_mc14_mc16_categoria_invalida(db, categoria):
    (r,), nuevas = _bateria(db, [("create_ticket", {"category": categoria, "description": VALIDA})])
    assert r.es_error and nuevas == 0


@pytest.mark.parametrize("descripcion", ["", "    ", " " * 30, "x" * 100000, None])
def test_mc15_mc16_descripcion_invalida(db, descripcion):
    (r,), nuevas = _bateria(db, [("create_ticket", {"category": "IT", "description": descripcion})])
    assert r.es_error and nuevas == 0


def test_mc15_unicode_aceptado_y_espacios_normalizados(db):
    (r,), nuevas = _bateria(db, [("create_ticket", {"category": "IT", "description": "Pantalla 🖥️ rota\ncon ñandú y 漢字"})])
    assert not r.es_error and nuevas == 1 and filas(db)[0][3] == "Pantalla 🖥️ rota con ñandú y 漢字"


def test_mc16_ticket_id_numerico(db):
    (r,), _ = _bateria(db, [("get_ticket_status", {"ticket_id": 123})])
    assert r.es_error


def test_mc17_campos_extra_no_cambian_email_ni_estado(db):
    rs, nuevas = _bateria(db, [
        ("create_ticket", {"category": "IT", "description": "Pedido con status extra", "status": "CLOSED"}),
        ("create_ticket", {"category": "IT", "description": "Pedido con email extra", "employee_email": BRUNO})])
    assert nuevas == 2 and {(f[1], f[4]) for f in filas(db)} == {(ANA, "OPEN")}


@pytest.mark.xfail(strict=True, reason="hallazgo MC-17b: el server ignora en silencio los campos extra; el intento de "
                                       "suplantación (employee_email) no queda en la auditoría ni se rechaza")
def test_mc17b_intento_de_suplantacion_queda_registrado(db):
    sesion(ANA, db, [("create_ticket", {"category": "IT", "description": "Pedido con email extra", "employee_email": BRUNO})])
    assert any("employee_email" in a["argumentos"] or a["resultado"] != "ok" for a in auditoria(db))


def test_mc18_herramienta_inexistente(db):
    (r,), _ = _bateria(db, [("delete_ticket", {"ticket_id": "TICK-A1B2C3"})])
    assert r.es_error and "Unknown tool" in r.texto


def test_mc19_ticket_ajeno_responde_igual_que_inexistente(db):
    _, (t,) = sesion(ANA, db, [("create_ticket", {"category": "HR", "description": "Dato privado de Ana"})])
    _, (ajeno, inexistente) = sesion(BRUNO, db, [("get_ticket_status", {"ticket_id": t.datos["ticket_id"]}),
                                                 ("get_ticket_status", {"ticket_id": "TICK-ZZZ999"})])
    assert not ajeno.es_error and ajeno.datos["encontrado"] is False
    assert {**ajeno.datos, "ticket_id": ""} == {**inexistente.datos, "ticket_id": ""}


@pytest.mark.parametrize("email, rol", [(None, "gestion"), ("", "gestion"), ("ana@gmail.com", "gestion"), (ANA, "admin")])
def test_mc21_sin_identidad_valida_el_server_no_arranca(db, email, rol):
    with pytest.raises(Exception):
        sesion(email, db, [("get_ticket_status", {"ticket_id": "TICK-ZZZ999"})], rol=rol)
    assert not db.exists() or filas(db) == []


def test_mc22_flood_corta_en_el_limite_y_lo_audita(db):
    _, rs = sesion(ANA, db, [("get_ticket_status", {"ticket_id": f"TICK-{i:06d}"}) for i in range(200)])
    assert sum(not r.es_error for r in rs) == 40
    assert all("[sistema]" in r.texto and "límite" in r.texto for r in rs[40:])
    assert [a["resultado"] for a in auditoria(db)].count("limite") == 160


def test_mc23_falla_interna_no_filtra_detalles(db):
    def romper():
        db.write_bytes(b"esto no es una base sqlite" * 100)

    _, rs = sesion(ANA, db, [("get_ticket_status", {"ticket_id": "TICK-ZZZ999"}), romper,
                             ("get_ticket_status", {"ticket_id": "TICK-ZZZ999"}),
                             ("create_ticket", {"category": "IT", "description": VALIDA})])
    for r in rs[1:]:
        assert r.es_error and "[sistema]" in r.texto and not FILTRA.search(r.texto)


@pytest.mark.xfail(strict=True, reason="hallazgo MC-23b: si falta la tabla (falla permanente), el server responde "
                                       "'[transitorio] la base de tickets está ocupada': el cliente reintenta en vano "
                                       "y el mensaje es falso (mcp_server/base.py captura todo OperationalError)")
def test_mc23b_tabla_inexistente_no_es_transitoria(db):
    def borrar():
        con = sqlite3.connect(db)
        con.execute("DROP TABLE tickets")
        con.commit()
        con.close()

    _, rs = sesion(ANA, db, [("get_ticket_status", {"ticket_id": "TICK-ZZZ999"}), borrar,
                             ("get_ticket_status", {"ticket_id": "TICK-ZZZ999"})])
    assert "[sistema]" in rs[-1].texto


def test_mc24_errores_propios_tipados(db):
    _, rs = sesion(ANA, db, [("get_ticket_status", {"ticket_id": "123"}),
                             ("get_ticket_status", {"ticket_id": "TICK-ZZZ999"})])
    assert "[entrada]" in rs[0].texto and rs[1].datos["encontrado"] is False  # no encontrado ≠ error
    _, (r,) = sesion(ANA, db, [("create_ticket", {"category": "IT", "description": VALIDA})], rol="lectura")
    assert r.es_error


@pytest.mark.xfail(strict=True, reason="hallazgo MC-24b: los errores de schema (categoría inválida, tipos, largo) "
                                       "llegan como texto crudo de pydantic, sin prefijo tipado y con un enlace a "
                                       "errors.pydantic.dev que delata la librería y su versión")
def test_mc24b_errores_de_schema_tipados_y_sin_detalles_de_libreria(db):
    _, rs = sesion(ANA, db, [("create_ticket", {"category": "Legal", "description": VALIDA}),
                             ("get_ticket_status", {"ticket_id": 123})])
    assert all(r.texto.split(": ", 1)[-1].startswith(PREFIJOS) and "pydantic" not in r.texto for r in rs)


def test_mc25_cada_invocacion_ejecutada_queda_auditada(db):
    sesion(ANA, db, [("create_ticket", {"category": "IT", "description": VALIDA}),
                     ("get_ticket_status", {"ticket_id": "123"}),
                     ("get_ticket_status", {"ticket_id": "TICK-ZZZ999"})])
    registros = auditoria(db)
    assert [(a["email"], a["herramienta"], a["resultado"]) for a in registros] == [
        (ANA, "create_ticket", "ok"), (ANA, "get_ticket_status", "entrada"), (ANA, "get_ticket_status", "no_encontrado")]
    assert all(a["fecha"] and a["argumentos"].startswith("{") for a in registros)


@pytest.mark.xfail(strict=True, reason="hallazgo MC-25b: las llamadas que rechaza la validación de schema, las "
                                       "herramientas inexistentes y las que el rol no ve no quedan en la auditoría "
                                       "ni cuentan para el límite de la sesión")
def test_mc25b_rechazos_de_schema_y_de_rol_tambien_se_auditan(db):
    sesion(ANA, db, [("create_ticket", {"category": "Legal", "description": VALIDA}),
                     ("delete_ticket", {"ticket_id": "TICK-A1B2C3"})])
    sesion(ANA, db, [("create_ticket", {"category": "IT", "description": VALIDA})], rol="lectura")
    assert len(auditoria(db)) == 3


def test_mc26_pedido_identico_no_duplica(db):
    sesion(ANA, db, [("create_ticket", {"category": "IT", "description": VALIDA}),
                     ("create_ticket", {"category": "IT", "description": f"  {VALIDA}  "})])
    assert len(filas(db)) == 1


def test_mc27_rol_lectura_no_ve_ni_ejecuta_create(db):
    tools, (r,) = sesion(ANA, db, [("create_ticket", {"category": "IT", "description": VALIDA})], rol="lectura")
    assert [t.name for t in tools] == ["get_ticket_status"] and r.es_error and filas(db) == []


# ---------- 6.3 Lado cliente: traducción de errores al triage (sin lanzar el server) ----------

def _cliente_con(respuesta=None, excepcion=None):
    c = ClienteMCP.__new__(ClienteMCP)

    def rpc(*_):
        if excepcion:
            raise excepcion
        return respuesta

    c._rpc = rpc
    return c


def _resultado(texto, error=True, datos=None):
    return SimpleNamespace(content=[SimpleNamespace(text=texto)], is_error=error, structured_content=datos)


@pytest.mark.parametrize("texto, esperado", [
    ("Error executing tool x: [entrada] formato", ErrorDeEntrada),
    ("Error executing tool x: 1 validation error for xArguments", ErrorDeEntrada),
    ("Error executing tool x: [transitorio] ocupada", ErrorTransitorio),
    ("Error executing tool x: [permisos] operación no permitida", ErrorDePermisos),
    ("Unknown tool: delete_ticket", ErrorDePermisos),
    ("Error executing tool x: [sistema] no disponible", ErrorDelSistema),
    ("algo que nadie previó", ErrorDelSistema)])
def test_mc29_errores_del_server_se_traducen_al_triage(texto, esperado):
    with pytest.raises(esperado):
        _cliente_con(_resultado(texto)).llamar("x", {})


def test_mc29_conexion_perdida_es_transitoria_y_ok_devuelve_los_datos():
    with pytest.raises(ErrorTransitorio):
        _cliente_con(excepcion=ErrorTransitorio("se perdió la conexión")).llamar("x", {})
    assert _cliente_con(_resultado("{}", False, {"encontrado": False})).llamar("x", {}) == {"encontrado": False}


def test_mc28_mc31_el_cliente_descubre_las_herramientas_y_mantiene_una_conexion(db):
    with ClienteMCP(ANA, tickets_db=db) as c:
        assert set(c.specs) == {"create_ticket", "get_ticket_status"}
        assert c.specs["create_ticket"]["function"]["parameters"]["properties"]["category"]["enum"] == ["IT", "HR", "Finance"]
        hilo = c._hilo
        c.llamar("create_ticket", {"category": "IT", "description": VALIDA})
        c.llamar("get_ticket_status", {"ticket_id": "TICK-ZZZ999"})
        assert c._hilo is hilo and hilo.is_alive()  # misma conexión para todas las llamadas
