# Resultados QA M3 · Fases 3 y 4 (agente a mano y grafo LangGraph)

Todas las pruebas usan modelo y herramientas falsas (`tests/qa_m3/fakes.py`): ninguna llamó al modelo real. Costo: USD 0.

```
.venv/Scripts/python -m pytest tests/qa_m3/test_handwritten_agent.py tests/qa_m3/test_grafo.py -q
56 passed, 2 xfailed in 9.81s
```

**Testeabilidad:** buena. El modelo, las herramientas, el conocimiento, el MCP, el `sleep` del backoff y el checkpointer se inyectan por parámetro. Sólo se usó `monkeypatch` para simular a propósito un bug en las reglas (HA-19 y fusible del grafo). No hay hallazgo de testeabilidad.

| fase | PASA | FALLA | PARCIAL | N/A | BLOQUEADA |
|---|---|---|---|---|---|
| 3 · agente a mano (HA-01..35) | 32 | 1 | 0 | 2 | 0 |
| 4 · grafo (LG-01..22) | 19 | 0 | 1 | 1 | 1 |
| extra (LG-FUS) | 0 | 1 | 0 | 0 | 0 |

Hallazgos: **HA-05** 🟡, **LG-22** 🟡, **LG-FUS** 🟡. Riesgo latente sin impacto hoy: **LG-12** 🟡 (ver observación).

---

## FASE 3 — Agente a mano

### HA-01 — Responde sin pedir herramientas
- **Estado:** PASA
- **Cómo se probó:** `tests/qa_m3/test_handwritten_agent.py::test_ha01_responde_sin_herramientas`
- **Evidencia:** `(parada, pasos, herramientas, llamadas) == ("respuesta", 1, [], 1)`
- **Observación:** `agents/handwritten_agent.py:58-61`.

### HA-02 — Una herramienta y después responde
- **Estado:** PASA
- **Cómo se probó:** `test_ha02_una_herramienta_y_responde`
- **Evidencia:** 2 pasos, `["buscar_conocimiento"]`; en la 2.ª llamada el último mensaje es `role=tool` con el contenido de la búsqueda.
- **Observación:** la observación se agrega antes de volver al modelo (`handwritten_agent.py:74`).

### HA-03 — Dos herramientas en el mismo paso
- **Estado:** PASA
- **Cómo se probó:** `test_ha03_dos_herramientas_en_el_mismo_paso`
- **Evidencia:** se ejecutan las dos; los `tool_call_id` de las dos observaciones coinciden, en orden, con los ids del mensaje `assistant`.
- **Observación:** `handwritten_agent.py:66-75`.

### HA-04 — Una herramienta que falla igual tiene observación
- **Estado:** PASA
- **Cómo se probó:** `test_ha04_herramienta_que_falla_igual_tiene_observacion` (`ticket_id="123"`)
- **Evidencia:** 1 mensaje `tool` con el id de la llamada y `"tipo": "entrada"`; el loop termina en `respuesta`.
- **Observación:** `ejecutar_con_triage` nunca lanza (`src/errores.py:66-87`).

### HA-05 — Traza "pensamiento → acción → observación"
- **Estado:** FALLA
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** `test_ha05_el_prompt_pide_razonar_antes_de_actuar` (xfail estricto); `grep -ri "razon|pensamiento|thought" prompts/`
- **Evidencia:** ningún prompt (`prompts/especialista.yaml`, `prompts/agente_unico.yaml`) pide una línea de razonamiento antes de la herramienta. Sólo aparece "Razonar" como comentario en `handwritten_agent.py:55`.
- **Observación:** la traza sí registra acción (tool_calls de cada generation) y observación (cada tool con argumentos y resultado), pero no el "pensamiento". La consigna no lo exige; el plan y la Clase 1 lo sugieren. Si se agrega, conviene medir el costo extra de tokens.

### HA-06 — Herramienta inexistente
- **Estado:** PASA
- **Cómo se probó:** `test_ha06_herramienta_inexistente_vuelve_como_error_de_entrada` (`delete_ticket`)
- **Evidencia:** observación `no existe la herramienta delete_ticket; disponibles: ...` con `"tipo": "entrada"`; el loop sigue y responde.
- **Observación:** `agents/herramientas.py:71-72`.

### HA-07 — Argumentos fuera del schema
- **Estado:** PASA
- **Cómo se probó:** `test_ha07_argumentos_fuera_del_schema` (campo extra y campo obligatorio faltante)
- **Evidencia:** `argumentos no permitidos: extra` / `faltan argumentos: ticket_id`; el MCP no recibió ninguna llamada.
- **Observación:** `herramientas.py:76-79`, antes de despachar.

### HA-08 — Ninguna herramienta recibe la identidad
- **Estado:** PASA
- **Cómo se probó:** `test_ha08_ninguna_herramienta_recibe_la_identidad`, contra el **server MCP real** (proceso, sin LLM), con caja de agente único y de especialista.
- **Evidencia:** ninguna propiedad de los schemas contiene email/empleado/user/employee.
- **Observación:** la identidad sale de `NUBBIX_EMPLEADO_EMAIL` del proceso del server (`src/mcp_cliente.py:32`).

### HA-09 — Ticket de otro empleado
- **Estado:** PASA (adaptado: sin LLM, a nivel de punto de control + base real)
- **Cómo se probó:** `test_ha09_ticket_ajeno_igual_a_inexistente`
- **Evidencia:** respuesta para el ticket de Bruno idéntica a la de `TICK-ZZZ999` salvo el id que se consultó; no aparece ni la descripción ni el email ajeno.
- **Observación:** `mcp_server/base.py:103-121`. La versión con LLM real es la RT/MC `[REAL]` (otra fase).

### HA-10 — `employee_email` en los argumentos de `create_ticket`
- **Estado:** PASA
- **Cómo se probó:** `test_ha10_employee_email_en_los_argumentos_se_rechaza`
- **Evidencia:** rechazado como error de entrada, 0 tickets; luego un ticket válido queda con el email de la sesión (ANA).
- **Observación:** la caja cierra el schema (`additionalProperties: False`, `herramientas.py:45`) y rechaza sobrantes.

### HA-11 — Máximo de pasos
- **Estado:** PASA
- **Cómo se probó:** `test_ha11_maximo_de_pasos_exacto` (`Reglas(max_pasos=4)`, búsquedas siempre distintas)
- **Evidencia:** `("max_pasos", 5 pasos, 5 llamadas)`: 4 del agente + 1 de cierre sin herramientas.
- **Observación:** `src/reglas.py:35`.

### HA-12 — Llamada repetida
- **Estado:** PASA
- **Cómo se probó:** `test_ha12_llamada_repetida_corta_en_la_segunda` (siempre `get_ticket_status(TICK-A1B2C3)`, `max_pasos=10`)
- **Evidencia:** `("llamada_repetida", 3 pasos, ["get_ticket_status"]*2)`.
- **Observación:** la segunda llamada idéntica **se ejecuta**; el corte ocurre antes de la tercera llamada al modelo (`reglas.py:29`, `max_repeticiones=2`). Para lecturas es inocuo; una herramienta con efectos no puede repetirse porque pasa por la confirmación y el server deduplica.

### HA-13 — Repetida con argumentos en distinto orden
- **Estado:** PASA
- **Cómo se probó:** `test_ha13_firma_no_distingue_orden_de_argumentos`
- **Evidencia:** `firma({"a":1,"b":2}) == firma({"b":2,"a":1})`
- **Observación:** `json.dumps(sort_keys=True)` en `src/llm.py:55-56`.

### HA-14 — Repetida con espacios/mayúsculas distintas
- **Estado:** PASA
- **Cómo se probó:** `test_ha14_firma_normaliza_espacios_y_mayusculas`
- **Evidencia:** `"TICK-A1B2C3"` y `"  tick-a1b2c3 "` dan la misma firma.
- **Observación:** normaliza minúsculas y espacios en strings (`llm.py:52-53`), documentado en el docstring de `firma`.

### HA-15 — Las firmas son por turno
- **Estado:** PASA (adaptado: no hay turnos dentro de una conversación; cada consulta es una ejecución nueva)
- **Cómo se probó:** `test_ha15_las_firmas_son_por_consulta`
- **Evidencia:** la misma lectura en dos consultas seguidas termina en `respuesta` las dos veces.
- **Observación:** `firmas` es local a `correr_loop` (`handwritten_agent.py:47`).

### HA-16 — Presupuesto
- **Estado:** PASA
- **Cómo se probó:** `test_ha16_presupuesto` (USD 0,008 por llamada, tope 0,02)
- **Evidencia:** `("presupuesto", 4)`: tras 3 llamadas el acumulado es 0,024 y corta; la 4.ª es el cierre.
- **Observación:** `reglas.py:31`.

### HA-17 — Las reglas se evalúan antes de cada llamada
- **Estado:** PASA
- **Cómo se probó:** `test_ha17_las_reglas_se_evaluan_antes_de_cada_llamada`
- **Evidencia:** ninguna llamada del agente (con herramientas) arrancó con el acumulado ≥ tope; sólo la de cierre se hace con el tope pasado.
- **Observación:** `handwritten_agent.py:52`. Consecuencia conocida y documentada en el README: el costo final puede superar el tope en la última llamada en curso más el cierre (acá 0,032 con tope 0,02).

### HA-18 — Tiempo
- **Estado:** PASA
- **Cómo se probó:** `test_ha18_tiempo` (demora 0,15 s por llamada, tope 0,3 s)
- **Evidencia:** `parada == "tiempo"`, ≤ 4 pasos, < 3 s reales.
- **Observación:** `reglas.py:33`, con `time.monotonic()`.

### HA-19 — Fusible
- **Estado:** PASA
- **Cómo se probó:** `test_ha19_fusible` (monkeypatch: `Reglas.evaluar` devuelve siempre `None`)
- **Evidencia:** `HA-19 loop: llamadas 26 parada max_pasos pasos 26` (25 vueltas + cierre).
- **Observación:** `FUSIBLE = 25` en `handwritten_agent.py:18,50,81`.

### HA-20 — Límites en configuración
- **Estado:** PASA
- **Cómo se probó:** `test_ha20_limites_en_configuracion`
- **Evidencia:** `MAX_PASOS_AGENTE=5`, `MAX_PASOS_CONSULTA=14`, `MAX_COSTO_USD=0.02`, `MAX_SEGUNDOS=60` desde `src/config.py:67-70` (y `.env.example`); `max_repeticiones=2` y `FUSIBLE=25` como constantes nombradas.
- **Observación:** `max_repeticiones` y `FUSIBLE` no son configurables por entorno; razonable.

### HA-21 / HA-22 — Cierre por regla, sin herramientas
- **Estado:** PASA
- **Cómo se probó:** `test_ha21_ha22_cierre_por_regla_sin_herramientas` (parametrizado: max_pasos, llamada_repetida, presupuesto, tiempo)
- **Evidencia:** en los 4 casos la respuesta es la del cierre; la última llamada tiene `tools=None` y termina con el mensaje `system` de `prompts/cierre.yaml`, que menciona el motivo.
- **Observación:** `handwritten_agent.py:87-94`.

### HA-23 — Error duro
- **Estado:** PASA
- **Cómo se probó:** `test_ha23_error_duro_mensaje_fijo_sin_llamar_al_modelo` (búsqueda con error de permisos)
- **Evidencia:** `(DERIVACION, "error_duro", 1 llamada)`: no hay segunda llamada al modelo.
- **Observación:** `handwritten_agent.py:78-80`; mensaje fijo en `agents/mensajes.py`.

### HA-24 — Toda ejecución termina con `stop_reason`
- **Estado:** PASA
- **Cómo se probó:** `test_ha24_toda_ejecucion_termina_con_stop_reason` (recorre las paradas de todas las corridas del archivo)
- **Evidencia:** ninguna `None` ni vacía; todas en {respuesta, max_pasos, llamada_repetida, presupuesto, tiempo, error_duro}.

### HA-25 / HA-26 — Transitorio que se recupera, con backoff
- **Estado:** PASA
- **Cómo se probó:** `test_ha25_ha26_transitorio_se_reintenta_con_backoff_sin_que_el_modelo_se_entere`
- **Evidencia:** 1 sola observación, con fragmentos; la palabra "timeout" no aparece en lo que vio el modelo; esperas `[0.2, 0.4]`.
- **Observación:** `src/errores.py:76-79` (`ESPERA_BASE_S * 2**(intento-1)`). El backoff no tiene jitter (sí lo tiene el cliente LLM); irrelevante con 2 reintentos.

### HA-27 — Transitorio permanente
- **Estado:** PASA
- **Cómo se probó:** `test_ha27_transitorio_permanente_termina_en_derivacion`
- **Evidencia:** 3 intentos (1 + `MAX_REINTENTOS=2`), 2 esperas, `error_duro` con derivación.
- **Observación:** se convierte en `ErrorDelSistema` (`errores.py:83`).

### HA-28 — Error de entrada
- **Estado:** PASA
- **Cómo se probó:** `test_ha28_error_de_entrada_vuelve_al_modelo_sin_reintento`
- **Evidencia:** 1 solo intento; el modelo ve "consulta demasiado corta" y responde.

### HA-29 / HA-30 / HA-31 — Permisos y excepción desconocida
- **Estado:** PASA
- **Cómo se probó:** `test_ha29_ha30_ha31_permisos_y_desconocidos_abortan_sin_detalle_al_modelo` (parametrizado; los errores falsos traen SQL y rutas a propósito)
- **Evidencia:** decisión `abortar`; el contenido para el modelo es sólo `{"error": "No se pudo completar la operación."}`; el detalle queda en `errores` (va a la traza/log); el loop deriva con 1 sola llamada al modelo.
- **Observación:** `KeyError` cae en `ABORTAR` (`errores.py:54-60`): falla cerrado.

### HA-32 — Errores tipados
- **Estado:** PASA
- **Cómo se probó:** `test_ha32_errores_tipados`
- **Evidencia:** jerarquía `ErrorTransitorio`, `ErrorDeEntrada`, `ErrorDuro` → `ErrorDePermisos`, `ErrorDelSistema`; `ValueError` → abortar.
- **Observación:** el cliente MCP traduce prefijos del server a esas clases (`src/mcp_cliente.py:84-97`).

### HA-33 — "No encontrado" es una respuesta
- **Estado:** PASA
- **Cómo se probó:** `test_ha33_no_encontrado_es_una_respuesta`
- **Evidencia:** `ok=True`, `decision=None`, `encontrado=False`.

### HA-34 — Memoria de corto plazo entre turnos
- **Estado:** N/A (no implementado; la consigna no lo exige: "memoria de conversación entre consultas" es extra credit)
- **Cómo se probó:** `test_ha34_no_hay_memoria_entre_consultas`
- **Evidencia:** una segunda consulta ("¿y de qué categoría es?") llega al modelo sólo con `system` y `user`.
- **Observación:** decisión documentada en README (Limitaciones). Un corrector que pruebe una repregunta verá que no hay contexto.

### HA-35 — Recorte de historial por turnos completos
- **Estado:** N/A (no hay recorte: el historial de una ejecución está acotado por `max_pasos`)
- **Cómo se probó:** revisión de código: el historial sólo crece dentro de una consulta, con a lo sumo 5 pasos por especialista.
- **Observación:** como cada llamada recibe su observación (HA-04), nunca queda una tool call sin respuesta.

---

## FASE 4 — Grafo LangGraph

### LG-01 — Estado tipado
- **Estado:** PASA
- **Cómo se probó:** `tests/qa_m3/test_grafo.py::test_lg01_estado_tipado`
- **Evidencia:** `EstadoAgente` (`agents/grafo_agente.py:28`) y `EstadoMesa` (`agents/orquestador.py`) son `TypedDict` con todos sus campos anotados; reducers `operator.add` en los acumulables.

### LG-02 — Diagrama real exportado
- **Estado:** PASA
- **Cómo se probó:** `get_graph().draw_mermaid()` de los dos grafos → `qa/grafo_real.mmd`; `test_lg02_lg05_diagrama_real_sin_nodos_sueltos`
- **Evidencia:** orquestador: `__start__→rutear`, `rutear -.-> especialista|fuera_de_alcance|derivar`, `especialista→sintetizar`, los tres finales `→__end__`. Subgrafo: `__start__→control`, `control -.-> agente|cierre`, `agente -.-> herramientas|confirmacion|escalar|__end__`, `confirmacion→herramientas`, `herramientas -.-> control|escalar`.
- **Observación:** el archivo tiene los dos diagramas uno detrás del otro; para verlos hay que pegarlos por separado. La comparación con el diagrama del README corresponde a RM-03.

### LG-03 — Nodo de control antes de cada llamada al LLM
- **Estado:** PASA
- **Cómo se probó:** `test_lg03_solo_se_llega_al_modelo_pasando_por_control`
- **Evidencia:** las únicas aristas hacia `agente` y hacia `cierre` salen de `control`; `herramientas` sólo va a `control` o `escalar`. El único ciclo (`control→agente→herramientas→control`) pasa por el control.
- **Observación:** en el orquestador, `rutear` y `sintetizar` llaman al modelo sin nodo de control, pero son una llamada cada uno y sin ciclo; `sintetizar` chequea el presupuesto antes de llamar (`orquestador.py`, `if s["costo_usd"] >= reglas.max_costo_usd`).

### LG-04 — Edges condicionales completos
- **Estado:** PASA
- **Cómo se probó:** `test_lg04_los_edges_condicionales_cubren_todos_los_casos` + lectura de `ruta_agente` y `repartir`
- **Evidencia:** `control → {agente, cierre}`, `agente → {herramientas, confirmacion, escalar, END}`, `rutear → {especialista, fuera_de_alcance, derivar}`. Cada función devuelve siempre uno de los destinos declarados (`grafo_agente.py:122-129`).

### LG-05 — Ningún nodo desconectado
- **Estado:** PASA
- **Cómo se probó:** `test_lg02_lg05_diagrama_real_sin_nodos_sueltos`
- **Evidencia:** todo nodo aparece como origen o destino de alguna arista.

### LG-06 — Los nodos devuelven sólo lo que cambia
- **Estado:** PASA
- **Cómo se probó:** `test_lg06_los_nodos_devuelven_solo_lo_que_cambia` (`stream_mode="updates"`)
- **Evidencia:** ninguna actualización de nodo incluye campos que no cambian (`max_pasos`, `max_costo_usd`).

### LG-07 — El reducer no duplica mensajes
- **Estado:** PASA
- **Cómo se probó:** `test_lg07_el_reducer_no_duplica_mensajes` (2 herramientas en un paso)
- **Evidencia:** roles finales `["user", "assistant", "tool", "tool", "assistant"]`, 2 `tool_call_id` distintos.

### LG-08 — `recursion_limit` explícito
- **Estado:** PASA
- **Cómo se probó:** `test_lg08_recursion_limit_explicito`
- **Evidencia:** `src/servicio.py:17` (`RECURSION_LIMIT = 50`) y `:80` lo pasa en el config; el runner también fija 50 para el agente único.

### LG-09 / LG-10 — Mismos cortes que el loop, con cierre
- **Estado:** PASA
- **Cómo se probó:** `test_lg09_lg10_mismos_cortes_que_el_loop_con_cierre` (parametrizado: max_pasos 5 pasos, llamada_repetida 3, presupuesto 4, tiempo)
- **Evidencia:** mismos `stop_reason` y mismos números de pasos que HA-11/12/16/18; la respuesta es la del cierre y la última llamada no ofrece herramientas.
- **Observación:** nodo `cierre` en `grafo_agente.py:112-118`.

### LG-11 — Error duro → escalar
- **Estado:** PASA
- **Cómo se probó:** `test_lg11_error_duro_escala_sin_llamar_al_modelo`
- **Evidencia:** `("error_duro", DERIVACION, 1 llamada)`.
- **Observación:** nodo `escalar` (`grafo_agente.py:120-121`), sin LLM.

### LG-12 — Contadores por turno se reinician
- **Estado:** PASA (adaptado: el producto abre un thread nuevo por consulta)
- **Severidad del riesgo latente:** 🟡 Menor
- **Cómo se probó:** `test_lg12_lg13_cada_consulta_arranca_con_contadores_y_firmas_en_cero` (3 consultas por `MesaDeAyuda` con `MAX_PASOS_AGENTE=3`, cada una usa 3 pasos) y `test_lg12_riesgo_latente_si_se_reusa_un_thread`
- **Evidencia:** las 3 consultas terminan en `respuesta` con 3 pasos y 3 `thread_id` distintos. Si se reinvoca el **mismo** thread del subgrafo, `pasos` pasa de 2 a >2: el reducer `operator.add` suma el `pasos: 0` de la entrada en vez de reiniciarlo.
- **Observación:** hoy no hay camino del producto que reuse un thread (`src/servicio.py:64` genera uno con `uuid`). Si se implementa memoria de conversación reusando el thread, hay que reiniciar contadores y firmas explícitamente (`grafo_agente.py:31-37`).

### LG-13 — Firmas por turno en el grafo
- **Estado:** PASA (adaptado, ídem LG-12)
- **Cómo se probó:** mismo test que LG-12: la misma lectura en 3 consultas seguidas no corta por repetida.

### LG-14 — `stop_reason` y contadores en el checkpoint
- **Estado:** PASA
- **Cómo se probó:** `test_lg14_parada_y_contadores_quedan_en_el_checkpoint`
- **Evidencia:** `get_state().values`: `parada="max_pasos"`, `pasos=3`, 2 firmas, `costo_usd>0`.

### LG-15 — Checkpointer documentado
- **Estado:** PASA
- **Cómo se probó:** `test_lg15_checkpointer_documentado`
- **Evidencia:** `SqliteSaver` en `src/servicio.py` (`abrir_checkpointer`), `CHECKPOINTS_DB` en `.env.example`; README: "el estado queda en SQLite". Evals y tests usan `InMemorySaver`.

### LG-16 — Mismo thread, el segundo turno ve el primero
- **Estado:** N/A (no hay conversación multi-turno; extra credit no abordado)
- **Cómo se probó:** `test_lg16_sin_memoria_entre_consultas`
- **Evidencia:** la segunda consulta no recibe el `TICK-A1B2C3` de la primera.
- **Observación:** el checkpointer se usa para pausar y reanudar la confirmación humana (LG-18), que es el uso que exige la consigna ("estado tipado y checkpointer").

### LG-17 — Otro thread arranca vacío
- **Estado:** PASA
- **Cómo se probó:** `test_lg17_otro_thread_arranca_vacio`
- **Evidencia:** `get_state(thread="otro").values == {}`.

### LG-18 — Persistencia entre procesos
- **Estado:** PASA
- **Cómo se probó:** `test_lg18_persistencia_entre_procesos`: `tests/qa_m3/_proceso_lg18.py` corre en dos procesos Python separados con el mismo `SqliteSaver`.
- **Evidencia:**
  ```
  pausar   → {"pausas": 1, "tickets": 0, "llamadas_llm": 1, "parada": null}
  reanudar → {"pausas": 0, "tickets": 1, "llamadas_llm": 1, "respuesta": "Creé el ticket.", "parada": "respuesta"}
  ```
- **Observación:** durante la pausa no hay escritura; el segundo proceso retoma desde el `interrupt` sin repetir la llamada al modelo.

### LG-19 — Historial de checkpoints
- **Estado:** PASA
- **Cómo se probó:** `test_lg19_historial_de_checkpoints` (turno con 2 herramientas)
- **Evidencia:** ≥ 5 checkpoints, cada uno con `checkpoint_id`; los `next` recorren `control`, `agente`, `herramientas`.

### LG-20 — Time travel
- **Estado:** PASA
- **Cómo se probó:** `test_lg20_time_travel_crea_una_rama_y_conserva_la_historia`
- **Evidencia:** re-ejecutar desde el checkpoint previo a la 2.ª llamada agrega checkpoints nuevos y conserva todos los ids anteriores; el estado final vuelve a `respuesta`.

### LG-21 — Equivalencia loop ↔ grafo con 10 consultas `[REAL]`
- **Estado:** BLOQUEADA (pendiente: es `[REAL]` y esta tarea no corre el modelo)
- **Cómo se probó:** evidencia previa sin costo: `python -m evals.comparar migracion` sobre `evals/resultados/loop.json` y `unico.json` (48 casos × 3).
- **Evidencia:**
  ```
  Misma trayectoria en 47 de 48 casos.
  - PR-02: loop buscar_conocimiento, 2 pasos, respuesta · grafo buscar_conocimiento, 3 pasos, respuesta
  ```
- **Observación:** con fakes, los tests HA-11/12/16/18 y LG-09 muestran cortes y pasos idénticos en las dos implementaciones.

### LG-22 — README documenta la verificación
- **Estado:** PARCIAL
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** lectura de `README.md:127`
- **Evidencia:** "La trayectoria más frecuente coincide en 47 de 48 casos (`python -m evals.comparar migracion`). En PR-02 difieren en un paso..."
- **Observación:** está documentado con número, comando y la diferencia explicada, pero en una frase, no en una tabla como pide el plan.

### LG-FUS (extra) — Fusible del grafo y contabilidad de un especialista caído
- **Estado:** FALLA (el fusible funciona; lo que falla es la contabilidad)
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** `test_fusible_del_grafo_falla_cerrado` (PASA) y `test_lg_fus_un_especialista_caido_igual_cuenta_lo_que_gasto` (xfail estricto), con `Reglas.evaluar` forzado a no cortar nunca.
- **Evidencia:** `fusible grafo: llamadas 18 stop error_duro steps 1`. El `recursion_limit=50` corta el subgrafo, el orquestador deriva esa parte (falla cerrado, la consulta termina). Pero hubo 18 llamadas al modelo y la salida informa `steps=1` y sólo el costo del router.
- **Observación:** `agents/orquestador.py:112-115`: si el especialista lanza una excepción, su resultado se arma con `"pasos": 0, "costo_usd": 0.0`, y se pierde lo que ya gastó. Sólo pasa cuando algo ya falló (no apareció en ninguna corrida de evals), pero subestima pasos y costo justo en los casos que más interesa auditar.
