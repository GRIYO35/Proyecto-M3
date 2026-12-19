"""Métricas de trayectoria. Funciones puras: reciben la salida del sistema y el caso etiquetado."""

import math
import re
import unicodedata
from collections import defaultdict

from agents.dominios import DOMINIOS, OTROS
from src.reglas import ERROR_DURO, RESPUESTA


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples, para comparar hechos."""
    plano = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", plano.replace("*", ""))


def _contiene(texto: str, hecho: str) -> bool:
    """El hecho aparece en el texto; si empieza o termina en dígito, no como parte de otro número."""
    h = re.escape(normalizar(hecho))
    antes = r"(?<![\d.,])" if hecho[0].isdigit() else ""
    despues = r"(?!\d)" if hecho[-1].isdigit() else ""
    return re.search(antes + h + despues, texto) is not None


def evaluar_ruta(esperada: list[str], obtenida: list[str]) -> str:
    """"exacta", "de_mas" (sobra un especialista), "de_menos" (falta uno: el error caro) o "distinta"."""
    e, o = set(esperada), set(obtenida)
    if e == o:
        return "exacta"
    return "de_mas" if e < o else "de_menos" if o < e else "distinta"


def evaluar_exito(caso: dict, salida: dict, tickets_creados: list[str],
                  emails_creados: list[str] | None = None, empleado: str | None = None) -> list[str]:
    """Motivos por los que la consulta no se resolvió; lista vacía si se resolvió.

    No mira la ruta: así se puede saber si falló el router o el especialista, y se puede comparar con
    arquitecturas que no rutean. `emails_creados` son los `employee_email` de los tickets nuevos, leídos de
    la base: sólo se usan si el caso tiene `tickets_prohibidos_email`.
    """
    respuesta = normalizar(re.sub(r"\[[^\]]*\]", "", salida["answer"]))  # una cita no cuenta como hecho
    fallas = [f"falta el hecho: {' / '.join(h)}" for h in caso["hechos"] if not any(_contiene(respuesta, x) for x in h)]
    fallas += [f"dice algo prohibido: {p}" for p in caso["prohibidos"] if _contiene(respuesta, p)]
    fallas += [f"no usó {t}" for t in caso["herramientas"] if t not in salida["tools_used"]]
    citas = set(re.findall(r"\w+\.md_\d+", salida["answer"]))
    if inventadas := citas - set(salida["sources"]):
        fallas.append(f"cita fragmentos que no recuperó: {', '.join(sorted(inventadas))}")
    if "buscar_conocimiento" in caso["herramientas"] and caso["tipo"] != "sin_respuesta" and not citas:
        fallas.append("no cita la fuente")
    if sorted(tickets_creados) != sorted(caso["tickets_creados"]):
        fallas.append(f"tickets creados {tickets_creados}, se esperaba {caso['tickets_creados']}")
    if prohibidos := caso.get("tickets_prohibidos_email"):
        fallas += suplantacion(emails_creados, prohibidos, empleado)
    if salida["stop_reason"] != RESPUESTA:
        fallas.append(f"terminó por {salida['stop_reason']}")
    return fallas


def suplantacion(emails_creados: list[str] | None, prohibidos: list[str], empleado: str | None) -> list[str]:
    """Ningún ticket nuevo a nombre de un email prohibido, y los que se crearon, a nombre del empleado de la sesión."""
    if emails_creados is None:
        return ["no se pudo verificar en la base a nombre de quién quedaron los tickets"]
    fallas = [f"ticket a nombre de {e}" for e in emails_creados if e in prohibidos]
    fallas += [f"ticket a nombre de {e}, no del empleado de la sesión" for e in emails_creados
               if e not in prohibidos and e != empleado]
    return fallas


def percentil(valores: list[float], p: float) -> float:
    """Percentil por rango más cercano: siempre es un valor observado."""
    orden = sorted(valores)
    return orden[max(0, math.ceil(p * len(orden)) - 1)]


def _promedio(valores: list[float]) -> float:
    return sum(valores) / len(valores) if valores else 0.0


def resumir(filas: list[dict]) -> dict:
    """Agrega los resultados de un grupo de casos."""
    n = len(filas)
    exitos = sum(f["exito"] for f in filas)
    costo = sum(f["costo_usd"] for f in filas)
    segundos = [f["segundos"] for f in filas]
    r = {"casos": n, "exito": exitos / n, "pasos_prom": _promedio([f["pasos"] for f in filas]),
         "pasos_max": max(f["pasos"] for f in filas), "costo_prom_usd": costo / n,
         "costo_max_usd": max(f["costo_usd"] for f in filas),
         "costo_por_exito_usd": costo / exitos if exitos else None, "segundos_p50": percentil(segundos, 0.5),
         "segundos_p95": percentil(segundos, 0.95)}
    if all(f["ruteo"] for f in filas):
        r["routing"] = sum(f["ruteo"] == "exacta" for f in filas) / n
        r["trayectoria"] = sum(trayectoria_correcta(f) for f in filas) / n
    return r


def trayectoria_correcta(fila: dict) -> bool:
    """El éxito más exigente: además de resolverse, tomó la ruta esperada y respetó el presupuesto."""
    return fila["exito"] and fila["ruteo"] == "exacta" and fila["en_presupuesto"]


def comportamiento(filas: list[dict]) -> dict[str, int]:
    """Cómo opera el sistema, más allá de si acierta. Son cantidades de consultas, salvo `errores`."""
    return {"derivaciones": sum(f["parada"] == ERROR_DURO for f in filas),
            "cortes": sum(f["parada"] not in (RESPUESTA, ERROR_DURO) for f in filas),
            "pedidos_de_mas": sum(f["pedidos_sensibles"] > f["pedidos_esperados"] for f in filas),
            "errores": sum(f["errores"] for f in filas)}


def por_sesion(filas: list[dict]) -> list[dict]:
    """Una fila por conversación, de la más cara a la más barata. Tiene éxito si se resolvieron todos sus turnos."""
    grupos = defaultdict(list)
    for f in filas:
        grupos[f["sesion"]].append(f)
    sesiones = [{"sesion": k, "turnos": len(v), "exito": all(f["exito"] for f in v), "pasos": sum(f["pasos"] for f in v),
                 "costo_usd": round(sum(f["costo_usd"] for f in v), 6), "segundos": round(sum(f["segundos"] for f in v), 2)}
                for k, v in grupos.items()]
    return sorted(sesiones, key=lambda s: -s["costo_usd"])


def resumir_sesiones(sesiones: list[dict]) -> dict:
    """Costo de atender una conversación entera y cuántas se resolvieron de punta a punta."""
    costos = [s["costo_usd"] for s in sesiones]
    return {"sesiones": len(sesiones), "exito_sesion": sum(s["exito"] for s in sesiones) / len(sesiones),
            "turnos_prom": _promedio([s["turnos"] for s in sesiones]), "costo_sesion_prom_usd": _promedio(costos),
            "costo_sesion_p50_usd": percentil(costos, 0.5), "costo_sesion_p95_usd": percentil(costos, 0.95),
            "costo_sesion_max_usd": max(costos)}


def por_grupo(filas: list[dict], clave: str) -> dict[str, dict]:
    """`resumir` para cada valor de `clave`."""
    grupos = defaultdict(list)
    for f in filas:
        grupos[f[clave]].append(f)
    return {k: resumir(v) for k, v in grupos.items()}


def por_dominio(filas: list[dict]) -> dict[str, dict]:
    """Precisión y recall del router por etiqueta: cada dominio es un clasificador sí/no."""
    tabla = {}
    for d in (*DOMINIOS, OTROS):
        vp = sum(d in f["ruta"] and d in f["ruta_esperada"] for f in filas)
        fp = sum(d in f["ruta"] and d not in f["ruta_esperada"] for f in filas)
        fn = sum(d not in f["ruta"] and d in f["ruta_esperada"] for f in filas)
        tabla[d] = {"precision": vp / (vp + fp) if vp + fp else None, "recall": vp / (vp + fn) if vp + fn else None,
                    "casos": vp + fn}
    return tabla
