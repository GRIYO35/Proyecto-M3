# Reporte de QA · Proyecto M3 (Nubbix Desk)

Rama `qa-m3`, sobre el commit `e470325` de `main`. Fecha: 19/12/2026. Plan seguido: `PLAN_DE_PRUEBAS_M3.md` (fases 0 a 14). Durante la auditoría no se modificó código de producción, ni el dataset, ni los prompts, ni el README.

> **Actualización:** las correcciones aprobadas se aplicaron en la rama `correcciones-qa`. El antes / después está en la sección 8. Los conteos de abajo corresponden a la auditoría original, salvo RT-33, que se reclasificó.

## 1. Resumen ejecutivo

**Todavía no está listo para entregar, pero lo que falta es poco y casi todo es documentación y publicación, no código.** Funciona lo central:
- instala desde cero siguiendo el README;
- responde los tres dominios y crea y consulta tickets por MCP;
- la seguridad del server aguanta toda la batería de ataques;
- las stopping rules cortan en el paso exacto;
- la confirmación humana se reanuda desde otro proceso sin duplicar tickets;
- las trazas llegan completas a Langfuse, con un costo idéntico al local;
- el recálculo independiente de las métricas coincide con el runner en las 432 corridas.

**Bloqueantes 🔴 (5):**
1. No hay repo en GitHub (RC-06).
2. El corrector no tiene cómo ver Langfuse (LF-16 y RM-11 son el mismo problema).
3. Un comando del README apunta a una ruta vieja (RM-16).
4. Una cifra del README dice 49% donde corresponde 48% (EV-17; se corrige cambiando un número).

**El riesgo más serio de fondo 🟠 es EV-16.** Al repetir la suite completa, el éxito dio 93,8%, no el 97,9% del README. La corrección del router para PR-02 no es estable. (RT-33, horas extra, se marcó primero como invento; al revisarlo resultó una lectura defendible de "haberes" y se reclasificó como 🟡).

**Conteo:** 243 registros que cubren los 250 IDs del plan (algunos se registran juntos). 198 PASA · 25 PARCIAL · 13 FALLA · 7 N/A · 0 BLOQUEADA. Entre FALLA y PARCIAL: 🔴 5 · 🟠 11 · 🟡 22.

**Suite:** `pytest -q` da 215 passed y 7 xfailed; `pytest tests/qa_m3 -q -m real` da 3 passed. Los 7 xfail son hallazgos documentados a propósito: pasan a "passed" cuando se corrijan. **Costo de la QA:** USD 0,24.

## 2. Riesgo por categoría de la rúbrica

| Categoría de la rúbrica | Pruebas relacionadas | 🔴 abiertos | Nivel estimado hoy | Qué falta para Excelente |
|---|---|---|---|---|
| Routing accuracy | RT-*, DS-*, EV-05..07 | 0 | Excelente (con reparo) | Informar el resultado de varias corridas (EV-16: PR-02 vuelve a fallar). Agregar el desglose de over-routing y under-routing al README (EV-06). Sumar al dataset un caso ambiguo y un ticket con formato inválido (DS-06). Cerrar las 10 etiquetas dudosas. |
| Éxito e2e y control del loop | HA-*, LG-*, EV-08..19 | 1 (EV-17) | Satisfactorio → Excelente | Corregir el 49% → 48%. Reportar el éxito como rango de dos corridas (93,8–97,9%). Agregar al README p50/p95 por tipo y la tabla de `stop_reason` (EV-11, EV-12). Que una excepción no aborte la corrida (EV-02). Que el especialista caído conserve sus pasos y su costo (LG-FUS). |
| Server MCP propio | MC-* | 0 | Excelente | Opcional: auditar los rechazos, prefijar los errores de schema y no informar una tabla borrada como "transitorio" (MC-23/24/25). |
| Trazabilidad | LF-* | 1 (LF-16) | Insuficiente hasta dar acceso; con acceso, Excelente | Invitar al corrector o exportar las trazas, y explicarlo en el README. Agregar a la lista de demostración una traza de corte por stopping rule (LF-15). |
| Justificación de arquitectura | EV-20..22, RM-06 | 0 | Satisfactorio → Excelente | Estimar qué proporción de cruces y de "problemas contados" habría en el tráfico real y usarla en el argumento (EV-21). Mencionar que el resultado varía entre corridas. |
| Código y README | IN-*, HG-*, RM-* | 3 (RC-06, RM-11, RM-16) | Satisfactorio | Subir el repo. Corregir la ruta del gate. Agregar la sección "Uso de IA" (RM-15, DS-11) y el acceso a Langfuse. Detalles: declarar `pydantic`, el tiempo de ingesta y la lista de `stop_reason`. |
| Bonus HITL | HL-* | 0 | Excelente | Opcional: documentar que reanudar con otro mensaje cuenta como rechazo (HL-08). |
| Extra credits | XC-* | 0 | Parcial | Llevar al README el efecto medido del paralelo: 2,9 s menos por consulta cruzada, un 27% (RT-30, RM-13, XC-01). Memoria y escalador no están hechos. |

## 3. Checklist de entrega de la consigna

| Ítem | Estado | Prueba |
|---|---|---|
| Claves por variable de entorno, nunca en el código | ✅ | HG-01, HG-02, HG-03, LF-01, IN-07 |
| Responde por comando al menos una consulta de cada dominio y una con MCP | ✅ | IN-10, IN-11, RT-21..23, MC-33, MC-34 |
| Server MCP como proceso separado y valida entradas | ✅ | IN-12, MC-05..29 (batería de ataques sin 🔴) |
| Suite de evals por comando y resultados reflejados en el README | ⚠️ corre (IN-13, EV-01) y las tablas coinciden, salvo una cifra (EV-17). El resultado es de una sola corrida (EV-16) | EV-01, EV-05, EV-16, EV-17 |
| Trazas de demostración disponibles en Langfuse | ❌ las trazas existen (LF-03: 29 de 29) pero el corrector no puede verlas | LF-15, LF-16 |
| README y código consistentes; instalable sin preguntar nada | ⚠️ instala sin preguntar (IN-02). Un comando del README falla por una ruta vieja | IN-01..16, RM-16, RM-17 |
| Enlace a un repo público de GitHub | ❌ no existe todavía | RC-06 |

## 4. Detalle de todas las pruebas

Formato del §0.3. Las fuentes de cada bloque son:
- `qa/resultados_fase3_4.md` y `qa/resultados_fase5_6.md`: fases sin costo, con fakes y cliente MCP de prueba.
- `qa/resultados_fase9_10.md`: fases 9 y 10 sin costo.
- `qa/resultados_fases_0_1_2_reales_11_12_13.md`: fases 0 a 2, todo lo `[REAL]` y fases 11 a 13.

Cuando una prueba quedó BLOQUEADA en la parte sin costo y después se corrió con el modelo real (RT-28, RT-30, LG-21), figura la versión real. Este detalle se arma con `python qa/armar_reporte.py`.
