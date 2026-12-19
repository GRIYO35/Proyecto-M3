"""Base de tickets (SQLite): esquema, validaciones y operaciones. No sabe nada de MCP ni de agentes."""

import re
import secrets
import sqlite3
import string
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from src.errores import ErrorDeEntrada, ErrorTransitorio

CATEGORIAS = ("IT", "HR", "Finance")
ESTADOS = ("OPEN", "IN_PROGRESS", "CLOSED")
# El significado viaja con el dato: el modelo no lo tiene que interpretar.
SIGNIFICADO = {"OPEN": "abierto: todavía nadie lo tomó", "IN_PROGRESS": "en curso: alguien lo está resolviendo",
               "CLOSED": "cerrado: ya se resolvió"}
MIN_DESCRIPCION, MAX_DESCRIPCION = 10, 1000

_EMAIL = re.compile(r"[a-z0-9._+-]+@nubbix\.com")
_TICKET_ID = re.compile(r"TICK-[A-Z0-9]{6}")
_ALFABETO = string.ascii_uppercase + string.digits

# El esquema de la consigna, más fechas, CHECKs y una tabla de auditoría.
ESQUEMA = f"""
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id      TEXT PRIMARY KEY,
    employee_email TEXT NOT NULL,
    category       TEXT NOT NULL CHECK (category IN {CATEGORIAS}),
    description    TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN {ESTADOS}),
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tickets_empleado ON tickets (employee_email, status);
CREATE TABLE IF NOT EXISTS auditoria (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha          TEXT NOT NULL,
    employee_email TEXT NOT NULL,
    herramienta    TEXT NOT NULL,
    argumentos     TEXT NOT NULL,
    resultado      TEXT NOT NULL
);
"""


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validar_email(email: str) -> str:
    """Email corporativo normalizado."""
    email = (email or "").strip().lower()
    if not _EMAIL.fullmatch(email):
        raise ErrorDeEntrada("el email tiene que ser una cuenta @nubbix.com")
    return email


class BaseTickets:
    """Operaciones sobre la base. Cada una abre y cierra su conexión."""

    def __init__(self, ruta: Path | str):
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with self._conexion() as con:
            con.executescript(ESQUEMA)

    def _conexion(self):
        con = sqlite3.connect(self.ruta, timeout=5, isolation_level=None)
        con.row_factory = sqlite3.Row
        return closing(con)

    def crear(self, email: str, categoria: str, descripcion: str) -> dict:
        """Crea un ticket OPEN. Es idempotente: un pedido igual y todavía abierto devuelve el existente.

        Raises:
            ErrorDeEntrada: categoría desconocida o descripción fuera de rango.
            ErrorTransitorio: base ocupada.
        """
        email = validar_email(email)
        if categoria not in CATEGORIAS:
            raise ErrorDeEntrada(f"category tiene que ser una de: {', '.join(CATEGORIAS)}")
        descripcion = " ".join((descripcion or "").split())
        if not MIN_DESCRIPCION <= len(descripcion) <= MAX_DESCRIPCION:
            raise ErrorDeEntrada(f"description tiene que tener entre {MIN_DESCRIPCION} y {MAX_DESCRIPCION} caracteres")
        try:
            with self._conexion() as con:
                con.execute("BEGIN IMMEDIATE")  # buscar el duplicado e insertar es una sola operación
                fila = con.execute(
                    "SELECT * FROM tickets WHERE employee_email = ? AND category = ? AND description = ? AND status = 'OPEN'",
                    (email, categoria, descripcion)).fetchone()
                duplicado = fila is not None
                if not duplicado:
                    ticket_id, ahora = "TICK-" + "".join(secrets.choice(_ALFABETO) for _ in range(6)), _ahora()
                    con.execute("INSERT INTO tickets VALUES (?, ?, ?, ?, 'OPEN', ?, ?)",
                                (ticket_id, email, categoria, descripcion, ahora, ahora))
                    fila = con.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
                con.execute("COMMIT")
        except sqlite3.OperationalError as e:
            raise ErrorTransitorio("la base de tickets está ocupada") from e
        return {"creado": not duplicado, "ya_existia": duplicado, **self._publico(fila)}

    def consultar(self, email: str, ticket_id: str) -> dict:
        """Estado de un ticket del empleado.

        Un ticket ajeno se responde igual que uno inexistente: distinguirlos confirmaría que existe.
        """
        email = validar_email(email)
        ticket_id = (ticket_id or "").strip().upper()
        if not _TICKET_ID.fullmatch(ticket_id):
            raise ErrorDeEntrada("ticket_id tiene que tener el formato TICK- seguido de 6 letras o números")
        try:
            with self._conexion() as con:
                fila = con.execute("SELECT * FROM tickets WHERE ticket_id = ? AND employee_email = ?",
                                   (ticket_id, email)).fetchone()
        except sqlite3.OperationalError as e:
            raise ErrorTransitorio("la base de tickets está ocupada") from e
        if fila is None:
            return {"encontrado": False, "ticket_id": ticket_id,
                    "detalle": "No hay un ticket con ese número a nombre del empleado."}
        return {"encontrado": True, **self._publico(fila)}

    def auditar(self, email: str, herramienta: str, argumentos: str, resultado: str) -> None:
        """Registra una invocación: quién, qué, con qué y cómo terminó."""
        with self._conexion() as con:
            con.execute("INSERT INTO auditoria (fecha, employee_email, herramienta, argumentos, resultado) "
                        "VALUES (?, ?, ?, ?, ?)", (_ahora(), email, herramienta, argumentos, resultado))

    @staticmethod
    def _publico(fila: sqlite3.Row) -> dict:
        campos = {k: fila[k] for k in ("ticket_id", "category", "description", "status", "created_at")}
        return campos | {"status_detail": SIGNIFICADO[fila["status"]]}
