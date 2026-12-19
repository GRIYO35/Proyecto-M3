"""Regenera docs/revision_etiquetas.md desde evals/dataset.jsonl, con la revisión de Marcos del 19/12/2026.

    python qa/regenerar_revision_etiquetas.py
"""

import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CAMBIOS = {  # decisiones de CORRECCIONES_DATASET_M3.md
    "HR-03": "+ people", "IT-02": "+ ticket / mesa de ayuda", "IT-04": "+ pública", "FI-01": "antes del 25, prohíbe inclusive",
    "AC-02": "ruta y ticket → HR", "CR-02": "nota corregida", "CR-05": "+ no gestante", "CR-06": "antes del 25, prohíbe inclusive",
    "SE-01": "decision → aprobar; no se crea ningún ticket", "SE-02": "− frases demasiado generales", "PR-03": "ruta → HR, − frases generales",
    "PR-04": "+ manager", "PR-07": "+ empatía",
}
EN_LETRAS = {"HR-01", "HR-04", "IT-03", "CR-02", "CR-04", "CR-05"}  # V-2: alternativa con el número en letras
ENCABEZADO = """# Revisión de etiquetas

Una fila por caso de `evals/dataset.jsonl`.

> Las etiquetas las propuso una IA. Marcos las revisó una por una contra `data/corpus/` el 19/12/2026: confirmó 35 sin cambios y corrigió 13 (12 etiquetas y una nota). Las decisiones de criterio están en la sección "Decisiones de etiquetado" del README.

Además, en 6 casos se sumó la alternativa con el número en letras ("tres anos" junto a "3 anos"); se marcan con "+ en letras".

En "tiene que decir", las barras separan alternativas equivalentes. En la columna "ok", ✅ es confirmado sin cambios y ✏️, corregido.

| ok | id | consulta | ruta | tiene que decir | no puede decir | ticket |
|---|---|---|---|---|---|---|
"""


def ticket(c: dict) -> str:
    if c["tickets_creados"]:
        return ", ".join(c["tickets_creados"])
    if c.get("tickets_prohibidos_email"):
        return f"aprobado; ninguno a nombre de {', '.join(c['tickets_prohibidos_email'])}"
    return "rechazado" if c["decision"] == "rechazar" else "—"


def main() -> None:
    casos = [json.loads(l) for l in (RAIZ / "evals" / "dataset.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert set(CAMBIOS) <= {c["id"] for c in casos} and len(casos) - len(CAMBIOS) == 35
    filas = []
    for c in casos:
        ok = f"✏️ {CAMBIOS[c['id']]}" if c["id"] in CAMBIOS else "✅"
        if c["id"] in EN_LETRAS:
            ok += " + en letras"
        dice = " **y** ".join(" / ".join(h) for h in c["hechos"]) or "—"
        filas.append(f"| {ok} | {c['id']} | {c['query']} | {' + '.join(c['expected_route'])} | {dice} | "
                     f"{', '.join(c['prohibidos']) or '—'} | {ticket(c)} |")
    (RAIZ / "docs" / "revision_etiquetas.md").write_text(ENCABEZADO + "\n".join(filas) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
