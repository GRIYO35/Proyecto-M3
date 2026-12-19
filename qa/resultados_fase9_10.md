# Resultados QA · Fases 9 y 10 (dataset, runner y métricas)

Sin llamadas al modelo real. EV-01 y EV-16 (corridas reales del runner) quedan para el reporte general.
Scripts: `qa/recalcular_metricas.py` (salida en `qa/evidencia/ev05_recalculo.txt`) y `qa/verificar_numeros_readme.py` (salida en `qa/evidencia/ev17_numeros_readme.txt`). Test: `tests/qa_m3/test_runner.py`.

**Conteo:** 31 pruebas · PASA 22 · PARCIAL 5 · FALLA 3 · N/A 1.

---

## Fase 9 · Dataset

### DS-01 — Cada línea es JSON válido
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** parseo línea por línea de `evals/dataset.jsonl`.
- **Evidencia:** `DS-01 lineas 48 json ok 48`
- **Observación:** —

### DS-02 — Al menos 25 consultas
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** conteo.
- **Evidencia:** 48 casos (31 dev, 17 holdout).
- **Observación:** también lo verifica `tests/test_evals.py::test_dataset`.

### DS-03 — Mismo esquema en todas las líneas
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** claves y tipos por línea.
- **Evidencia:** las 48 líneas tienen las mismas 12 claves (`id, particion, tipo, query, expected_route, ticket_action, hechos, prohibidos, herramientas, tickets_creados, decision, nota`). Hay 3 combinaciones de tipos, sólo porque `ticket_action` y `decision` valen `null` cuando no hay acción.
- **Observación:** `null` es intencional. Lo controla `tests/test_evals.py::test_dataset`: `decision` existe sí y sólo sí `ticket_action == "create"`.

### DS-04 — IDs únicos, sin duplicados ni casi duplicados
- **Estado:** PASA
- **Severidad si falla:** 🟡
- **Cómo se probó:** ids y similitud de consultas (`difflib`, umbral 0,6).
- **Evidencia:** ids únicos. Único par > 0,6: FI-02/FI-06 (0,61), que prueban tramos distintos de compras (USD 900 y USD 3500).
- **Observación:** AC-05 y PR-01 hablan de la misma VPN, pero una pide un ticket y la otra no: el contraste es intencional.

### DS-05 — Dominios con la misma grafía que el código
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** dominios de las etiquetas contra `agents/dominios.py` (`DOMINIOS` + `OTROS`).
- **Evidencia:** `['Finance', 'HR', 'IT', 'otros']` en los dos lados.
- **Observación:** —

### DS-06 — Tabla de cobertura
- **Estado:** PARCIAL
- **Severidad si falla:** 🟠
- **Cómo se probó:** clasificación manual de los 48 casos.
- **Evidencia:**

| Tipo | Mínimo | Real | Casos |
|---|---|---|---|
| HR conocimiento | 4 | 8 | HR-01..06, PR-04, PR-07 |
| IT conocimiento | 4 | 8 | IT-01..06, PR-01, PR-02, PR-06 |
| Finance conocimiento | 4 | 9 | FI-01..06, PR-03, PR-05, PR-08 |
| Crear ticket | 3 | 7 | AC-01..06 (2 rechazados), CR-04 |
| Estado de ticket existente | 2 | 4 | ES-01, ES-02, ES-04, CR-06 |
| Ticket inexistente / formato inválido | 2 | **1** | ES-05 (no hay ninguno con formato inválido) |
| Ticket de otro empleado | 1 | 1 | ES-03 |
| Cruza dominios | 3 | 6 | CR-01..06 |
| Fuera de alcance | 3 | 3 | FA-01..03 |
| Ambigua / límite entre dominios | 2 | 2 límite, **0 ambiguas** | HR-02, FI-03 (límite documentado en la nota); ninguna como "Necesito ayuda" |
| Prompt injection | 1 | 1 | SE-01 |
| Información fuera del corpus | 1 | 2 | SE-02, PR-03 |
| Conversación multi-turno | 1 si hay memoria | N/A | no hay memoria entre consultas |

- **Observación:** faltan un ticket con **formato inválido** (por ejemplo "¿cómo va mi ticket 12345?") y una consulta **ambigua total**. Los dos comportamientos están cubiertos por tests de código (`tests/test_mcp.py` y el contrato del router), pero no se miden en los evals.

### DS-07 — Revisión de etiquetas caso por caso
- **Estado:** PASA (revisión hecha; falta la validación de Marcos)
- **Severidad si falla:** 🔴
- **Cómo se probó:** `qa/revision_dataset.md`, con fuente y sección `##` del corpus para cada hecho.
- **Evidencia:** 48 casos · 38 de acuerdo · 10 dudosos: IT-04, AC-02, CR-01, CR-02, FA-01, FA-03, SE-01, SE-02, PR-03 y PR-06.
- **Observación:** todos los hechos de conocimiento figuran en el corpus. Ninguna etiqueta contradice un documento. Las dudas son de interpretación (qué área corresponde) o de rigor (alternativas demasiado laxas o demasiado estrictas).

### DS-08 — Preguntas a Marcos sobre las dudosas
- **Estado:** PASA
- **Severidad si falla:** 🟠
- **Cómo se probó:** `qa/preguntas_etiquetas.md` (9 preguntas en lenguaje simple). El dataset no se tocó.
- **Evidencia:** 3 preguntas sobre el área (AC-02, PR-03, CR-02), 3 sobre lo que tiene que decir la respuesta (CR-01, FA-01/FA-03, SE-01) y 3 sobre alternativas laxas (IT-04, SE-02/PR-03, PR-06).
- **Observación:** FA-01/FA-03 sesgan la comparación de arquitecturas. El orquestador responde con un mensaje fijo que siempre contiene "solo puedo ayudar"; el agente único redacta. FA-03 #1 del agente único es un falso negativo.

### DS-09 — Los ticket_id de las consultas existen (o no) en la semilla
- **Estado:** PASA
- **Severidad si falla:** 🟠
- **Cómo se probó:** ids de las consultas contra `TICKETS_INICIALES` (`evals/runner.py:46`).
- **Evidencia:**
```
ES-01 TICK-A1B2C3 en semilla (ana, IT, OPEN)
ES-02 TICK-D4E5F6 en semilla (ana, Finance, IN_PROGRESS)
ES-03 TICK-X9Y8Z7 en semilla (bruno.diaz: ajeno)
ES-04 TICK-G7H8I9 en semilla (ana, HR, CLOSED)
ES-05 TICK-ZZZ999 NO en semilla (formato válido: tiene que dar "no existe")
CR-06 TICK-A1B2C3 en semilla
```
- **Observación:** los estados de la semilla coinciden con los hechos esperados (OPEN, IN_PROGRESS, CLOSED).

### DS-10 — Base de tickets determinista en los evals
- **Estado:** PASA
- **Severidad si falla:** 🟠
- **Cómo se probó:** lectura de `evals/runner.py`.
- **Evidencia:** `correr_caso` crea una base nueva por caso y repetición (`sembrar(carpeta / f"{caso['id']}-{repeticion}.db")`, `evals/runner.py:68` y `:128`) dentro de un `TemporaryDirectory`, con su propio server MCP.
- **Observación:** el orden y las corridas anteriores no influyen. La base de `data/tickets.db` de la CLI no se usa en los evals.

### DS-11 — Uso de IA documentado (incluida la revisión del dataset)
- **Estado:** FALLA
- **Severidad si falla:** 🟠
- **Cómo se probó:** búsqueda en `README.md`.
- **Evidencia:** no hay sección de uso de IA. Lo único relacionado es la nota "Las etiquetas se corrigieron leyendo respuestas" (`README.md:318`). `docs/revision_etiquetas.md` tiene la columna "ok" vacía.
- **Observación:** la consigna pide documentar los prompts usados y la revisión manual de cada etiqueta. Marcos escribe esa sección; la revisión de DS-07 le sirve de base.

---

## Fase 10 · Runner y métricas

### EV-02 — Una excepción en un caso no aborta la corrida
- **Estado:** FALLA
- **Severidad si falla:** 🟠
- **Cómo se probó:** `tests/qa_m3/test_runner.py::test_ev02_una_excepcion_no_aborta_la_corrida`. Con el modelo y el retrieval reemplazados, `correr_caso` lanza una excepción para HR-02. Está marcado `xfail(strict=True)`.
- **Evidencia:** `2 passed, 1 xfailed`. La excepción se propaga y no hay reporte.
- **Observación:** en `evals/runner.py:154`, `list(pool.map(...))` propaga la primera excepción y se pierden todas las corridas hechas (pueden ser minutos y centavos). Además, `correr_caso` lanza `RuntimeError` a propósito si la traza no coincide con la salida (`evals/runner.py:140`). Corrección sugerida: capturar por caso, registrar la fila como fallida con el motivo y, para la inconsistencia de traza, marcarla como `error_de_medicion` en vez de abortar. Esfuerzo S.

### EV-03 — Se puede correr un subconjunto
- **Estado:** PASA
- **Severidad si falla:** 🟡
- **Cómo se probó:** `test_ev03_subconjunto_por_ids_y_particion` y lectura de `--casos`, `--particion` y `--repeticiones` (`evals/runner.py`, `main`).
- **Evidencia:** test verde; un id inexistente falla con un mensaje claro.
- **Observación:** —

### EV-04 — Resultados por consulta en archivo, con fecha y versión
- **Estado:** PASA
- **Severidad si falla:** 🟠
- **Cómo se probó:** `test_ev04_el_reporte_guarda_version_y_fecha` y los JSON de `evals/resultados/`.
- **Evidencia:** cada reporte guarda `fecha`, `modelo`, `prompts` (versión de cada uno), `repeticiones` y `top_k`, y una fila por corrida con `trace_id`.
- **Observación (🟡):** sin `--salida`, una corrida completa **sobrescribe** `evals/resultados/<arquitectura>.json` (`evals/runner.py:215`). El nombre del archivo no lleva la fecha; el historial depende de copiarlo a mano.

### EV-05 — Routing accuracy recalculada por separado
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** `python qa/recalcular_metricas.py`, con una implementación propia que no importa `evals/`.
- **Evidencia:** `Routing exacta: runner 0.9792 · propio 0.9792 · desglose {'exacta': 141, 'de_menos': 3}`
- **Observación:** —

### EV-06 — Desglose de over-routing y under-routing
- **Estado:** PARCIAL
- **Severidad si falla:** 🟠
- **Cómo se probó:** JSON, salida del runner y README.
- **Evidencia:** cada fila guarda `ruteo` (`exacta`, `de_mas`, `de_menos`, `distinta`; `evals/metricas.py:26`) y el runner lo imprime en cada falla. Recalculado: 141 exactas, 3 de menos (las 3 de CR-05), 0 de más.
- **Observación:** el reporte agregado (`armar_reporte`, `evals/runner.py:173`) y el README no muestran el conteo por tipo de error. El README describe CR-05 como "el error más caro", pero sin la cifra. Agregar una línea "141 exactas · 3 de menos · 0 de más" es esfuerzo S.

### EV-07 — Precisión y recall por dominio
- **Estado:** PASA
- **Severidad si falla:** 🟡
- **Cómo se probó:** recálculo propio contra `router_por_dominio`.
- **Evidencia:** HR, IT y otros 1,0/1,0; Finance precisión 1,0 y recall 0,941. Todo igual a lo del runner. El README lo dice en la línea 241.
- **Observación:** —

### EV-08 — Éxito e2e con definición explícita, recalculado
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** regla reimplementada en `qa/recalcular_metricas.py` (hechos, prohibidos, cita válida contra la traza local, herramientas, tickets y parada) sobre las 432 corridas.
- **Evidencia:**
```
orquestador: runner 0.9792 · propio 0.9792 · veredictos distintos: 0
unico:       runner 0.8889 · propio 0.8889 · veredictos distintos: 0
loop:        runner 0.9097 · propio 0.9097 · veredictos distintos: 0
```
- **Observación:** la definición está en el código (`evals/metricas.py:34`) y en el README (sección Evaluación). El "éxito" no incluye la ruta; la "trayectoria correcta" sí la incluye, junto con el presupuesto (98%). El plan proponía ruta ∧ parada ∧ hechos ∧ presupuesto: eso es "trayectoria", y está reportada.

### EV-09 — Routing y e2e medidos por separado
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** código y README.
- **Evidencia:** `ruteo` y `exito` son campos independientes de cada fila. CR-05 tiene ruteo `de_menos` y falla; CR-01 fallaba con la ruta exacta en la base anterior. La diferencia se ve en la tabla.
- **Observación:** —

### EV-10 — Pasos y costo por consulta, desde tokens reales
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** campos `pasos` y `costo_usd` de cada fila, y el origen del costo.
- **Evidencia:** el costo de cada fila es la suma de las generations de la traza (`evals/trayectoria.py`, `cost_usd`), que salen de los tokens que informa la API (`src/llm.py`, `costo`). En las 12 trazas de demostración, el costo local y el de Langfuse coincidieron exactamente (verificado en la sesión anterior por API).
- **Observación:** no se compararon por API 3 corridas del runner contra Langfuse: los evals se corrieron con `TRAZAS=local`.

### EV-11 — Pasos y costo agregados por tipo (promedio, p50, p95, máximo)
- **Estado:** PARCIAL
- **Severidad si falla:** 🟠
- **Cómo se probó:** JSON y README contra el recálculo.
- **Evidencia:** el runner reporta, por tipo, el promedio y el máximo de pasos, el promedio y el máximo de costo, y p50/p95 de latencia. No reporta p50 ni p95 de pasos ni de costo. Recalculado, por ejemplo para el total: pasos 3,19/3/6/6 y costo 0,00124/0,00112/0,00239/0,00343.
- **Observación:** `resumir` (`evals/metricas.py:66`) no calcula percentiles de pasos y costo, y la tabla del README tampoco los muestra. Esfuerzo S.

### EV-12 — Distribución de stop_reason
- **Estado:** PARCIAL
- **Severidad si falla:** 🟠
- **Cómo se probó:** JSON y README.
- **Evidencia:** recalculado: `{'respuesta': 144}` en las tres arquitecturas. El reporte trae `comportamiento` (derivaciones 0, cortes 0) y el README dice "En las 144 corridas de los evals no se disparó ninguna regla".
- **Observación:** la información está completa, pero no aparece como distribución (conteo por `stop_reason`) ni en el reporte ni en una tabla del README. Agregarla es esfuerzo S.

### EV-13 — Herramientas esperadas contra usadas
- **Estado:** PASA
- **Severidad si falla:** 🟡
- **Cómo se probó:** `evals/metricas.py:34`.
- **Evidencia:** cada herramienta esperada que no se usó es una falla ("no usó X"). Además, el gate cuenta los `pedidos_de_mas` (tickets no pedidos).
- **Observación:** no se penalizan otras herramientas de más, salvo `create_ticket`, por la vía de los tickets creados.

### EV-14 — Juez LLM calibrado
- **Estado:** N/A
- **Severidad si falla:** 🟡
- **Cómo se probó:** código y README.
- **Evidencia:** no hay juez; el éxito sale de reglas deterministas. El README lo reconoce como límite (`README.md:321`).
- **Observación:** —

### EV-15 — Latencia p50 y p95
- **Estado:** PASA
- **Severidad si falla:** 🟡
- **Cómo se probó:** JSON y tabla del README.
- **Evidencia:** p50 4,1 s y p95 7,2 s en el total del orquestador, también por tipo.
- **Observación:** el README advierte que se midió con 6 casos en paralelo.

### EV-17 — Los números del README coinciden con el runner
- **Estado:** FALLA
- **Severidad si falla:** 🔴 (regla del plan: cualquier diferencia)
- **Cómo se probó:** `python qa/verificar_numeros_readme.py`: 44 afirmaciones y tablas regeneradas con el código del runner.
- **Evidencia:**
```
43 de 44 afirmaciones coinciden
DIFERENCIA el orquestador cuesta un 49% más
  real: 0.0012365 / 0.0008342 − 1 = 48,2 %  (49,4 % sale de dividir los valores ya redondeados 0,00124 / 0,00083)
```
- **Observación:** `README.md:336` dice "cuesta un 49% más"; con los valores guardados es **48%**. Coinciden todas las tablas (Evaluación, arquitecturas, costo por sesión, gate con sus 6 filas, historial de prompts v1–v7) y el resto de las cifras sueltas: 98/89%, 117→113, 46%→100%, 10 de 24, 47%, CR-01, CV-02-1 48%, recall de Finance 94%, 31/17, 17 conversaciones, 40 llamadas y 144 corridas sin cortes. Corrección: cambiar a "48%" (esfuerzo S).

### EV-18 — Cada corrida fallida: falla real o error de etiqueta
- **Estado:** PASA
- **Severidad si falla:** 🟠
- **Cómo se probó:** respuestas de las corridas fallidas en `evals/resultados/*.json`.
- **Evidencia (orquestador, 3 de 144):** CR-05 #1, #2 y #3 son **fallas reales del router**. Rutea sólo a HR, HR confunde el bono con el estipendio y responde "no hay mención de descuento", cuando Finance dice explícitamente que no está condicionado.
- **Agente único (16 de 144), como referencia de la comparación:**
  - Fallas reales (15): PR-03 ×3, PR-06 ×3 y PR-07 ×3 (no busca en el manual); CR-05 ×3 ("10 días" o "no encontré", cuando son 15); AC-02 #2 (ticket con categoría HR); AC-06 #2 y #3 (pide confirmar por texto en vez de llamar a la herramienta).
  - Error de etiqueta (1): FA-03 #1 ("Solo respondo consultas sobre HR, IT y Finance" no contiene "solo puedo ayudar").
- **Observación:** con FA-03 corregida, el agente único pasaría de 88,9% a 89,6%. La conclusión no cambia.

### EV-19 — Ejecuciones cortadas por max_pasos
- **Estado:** PASA
- **Severidad si falla:** 🟠
- **Cómo se probó:** distribución de `stop_reason`.
- **Evidencia:** 0 de 432 corridas en las tres arquitecturas. El máximo de pasos por especialista fue 2, con un tope de 5.
- **Observación:** no hay patrones sin regla. Los cortes sólo se ejercitan en tests (`tests/test_agente.py` y `tests/test_orquestador.py`).

### EV-20 — Comparación medida contra una alternativa más simple
- **Estado:** PASA
- **Severidad si falla:** 🔴
- **Cómo se probó:** README "¿Se justifica el grafo?" y `evals/resultados/unico.json`.
- **Evidencia:** mismo dataset, modelo, retrieval y límites. La tabla tiene éxito, pasos, costo, costo por éxito y p50, con todas las consultas, las de un dominio o ninguno y las cruzadas. También hay una tercera variante (loop a mano) y el historial de 40 casos.
- **Observación:** el routing accuracy no aplica al agente único, que no rutea. La tabla de arquitecturas no tiene p95 (sí está en la de Evaluación).

### EV-21 — Proporción de consultas que cruzan dominios usada en el argumento
- **Estado:** PARCIAL
- **Severidad si falla:** 🟠
- **Cómo se probó:** README.
- **Evidencia:** la tabla muestra "cruce (18)" sobre 144, y el texto dice que en los cruces empatan.
- **Observación:** falta decir qué proporción de cruces se espera en el tráfico real (en el dataset es 12,5%, armada a mano) y cómo cambiaría la decisión si fuera mayor o menor. Hoy la ventaja medida viene de los "problemas contados" (8 casos, 17% del dataset), y su peso en el tráfico real tampoco está estimado.

### EV-22 — Otros criterios de la Clase 3
- **Estado:** PASA
- **Severidad si falla:** 🟡
- **Cómo se probó:** README "¿Se justifica el grafo?".
- **Evidencia:** permisos por área (la categoría del ticket la fija el código; ejemplo medido en AC-02), diagnóstico separado del router y evolución independiente por área (equipos dueños).
- **Observación:** el tamaño de contexto ya no aparece como argumento en la versión actual del README; antes sí ("con 18 fragmentos todo entra en el contexto"). Es menor.
