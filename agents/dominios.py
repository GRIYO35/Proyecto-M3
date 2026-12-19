"""Los dominios de la mesa de ayuda: qué sabe cada especialista y qué lee el router para elegirlo."""

from dataclasses import dataclass

OTROS = "otros"


@dataclass(frozen=True)
class Dominio:
    """Un área con su documento. `nombre` es también la categoría de sus tickets."""

    nombre: str
    fuente: str
    descripcion: str


DOMINIOS: dict[str, Dominio] = {d.nombre: d for d in (
    Dominio("HR", "hr_policies.md",
            "vacaciones y licencias (nacimiento, matrimonio, estudio, enfermedad, fallecimiento), ausencias, home office "
            "y su estipendio, trabajo desde el exterior, feriados, cumpleaños y aniversarios, medicina prepaga, qué "
            "beneficios existen y su monto (incluido el crédito de capacitación), y reclamos por errores en el sueldo, el "
            "recibo o un bono."),
    Dominio("IT", "it_manual.md",
            "accesos y permisos a sistemas, VPN, contraseñas y MFA, notebooks (asignación, renovación, pérdida, robo o "
            "rotura), seguridad de datos y backups, incidentes técnicos y sus tiempos de respuesta, devolución de "
            "equipos y baja de accesos."),
    Dominio("Finance", "finance_processes.md",
            "reintegros y rendición de gastos, viáticos, compras y licencias de software con sus aprobaciones, facturas "
            "y comprobantes, cómo y cuándo rendir una capacitación, y todo lo que es cobrar: fecha de pago del sueldo, "
            "recibos, bonos y aumentos (los reclamos por errores van a HR)."),
)}
