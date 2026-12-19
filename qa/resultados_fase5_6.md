# Resultados QA · Fase 5 (sin costo) y Fase 6 (server MCP, sin [REAL])

Fecha: 2026-12-19 · rama `qa-m3` · sin llamadas al modelo real.

- Tests: `tests/qa_m3/test_router.py` (23) y `tests/qa_m3/test_mcp_attacks.py` (48 + 4 xfail).
- Cliente de caja negra: `qa/mcp_client_test.py`. Lanza `python -m mcp_server.server` por stdio, con la identidad en el entorno y una base temporal, y no importa nada del server.
- Corrida: `.venv/Scripts/python -m pytest tests/qa_m3 -q` → **129 passed, 6 xfailed** (incluye los tests del otro fork).

**Resumen (53 pruebas):** 44 PASA · 7 PARCIAL · 1 FALLA · 1 BLOQUEADA. Ninguna 🔴.

Quedan afuera, porque las corre el agente principal con el modelo real: RT-12..14, RT-20..25, RT-31..33, MC-30 y MC-33..37.

---

## Fase 5 · Orquestador y routing

### RT-01 — Prompt de routing separado de los de respuesta
- **Estado:** PASA
- **Cómo se probó:** lectura de `prompts/`.
- **Evidencia:** `router.yaml` (v5) está separado de `especialista.yaml` (v4), `sintesis.yaml` (v3), `agente_unico.yaml` (v4) y `cierre.yaml` (v1).
- **Observación:** —

### RT-02 — Prompts versionados y versión en la traza
- **Estado:** PASA
- **Cómo se probó:** lectura de `src/version.py:9-11` y `src/servicio.py`. La traza ya se verificó en Langfuse.
- **Evidencia:** la traza lleva `version = 1.1/gpt-4.1-mini/k3/router5-especialista4-sintesis3-cierre1`.
- **Observación:** ver RT-03, porque parte del prompt del router no está versionado.

### RT-03 — Prompts escritos en el código fuera de los YAML
- **Estado:** PARCIAL
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** grep de strings largos en `agents/` y `src/`.
- **Evidencia:** `agents/dominios.py:18-30` tiene la descripción de cada especialista, y `agents/router.py:49-52` las inserta en `{especialistas}` del prompt del router.
- **Observación:** cambiar esas descripciones cambia el router sin subir `router.yaml: version`, así que la versión que va a la traza no lo refleja. Los textos de `agents/mensajes.py` (DERIVACION, FUERA_DE_ALCANCE) son respuestas fijas al usuario, no prompts, y están justificados.

### RT-04 — Dominio inexistente
- **Estado:** PASA
- **Cómo se probó:** `test_router.py::test_rt04_*`, con el sistema completo y el router guionado.
- **Evidencia:**
  - `[Legal, HR]` → route `["HR"]`.
  - Sólo `[Legal]` → route `["otros"]`, FUERA_DE_ALCANCE, 1 llamada al modelo.
- **Observación:** lo hace `agents/router.py:39-45`.

### RT-05 — Mismo dominio dos veces
- **Estado:** PASA
- **Cómo se probó:** `test_rt05_*`.
- **Evidencia:** el especialista recibe una sola tarea: `"vacaciones · licencia por estudio"`.
- **Observación:** —

### RT-06 — `otros` junto con `IT`
- **Estado:** PASA
- **Cómo se probó:** `test_rt06_*`.
- **Evidencia:** route `["IT"]`.
- **Observación:** —

### RT-07 — Lista vacía, nada válido o JSON roto
- **Estado:** PASA
- **Cómo se probó:** `test_rt07_*`, con 7 variantes: `[]`, intención sin tarea, `{no es json`, `""`, `["IT"]`, `"IT"` y `null`.
- **Evidencia:** en todas da route `["otros"]`, FUERA_DE_ALCANCE y `stop_reason = respuesta`, con una sola llamada al modelo.
- **Observación:** falla cerrado. `src/llm.py:83-89` (`_parsear`) devuelve None ante JSON roto.

### RT-08 — Dominio con otra grafía (`" hr "`, `"hr"`)
- **Estado:** PASA (rechazo, por diseño)
- **Cómo se probó:** `test_rt08_*`.
- **Evidencia:** se descarta y no se normaliza.
- **Observación:** el schema estricto con enum impide estas salidas en la API, y si igual llegaran, la consulta termina como fuera de alcance. Es razonable, pero el README no lo documenta (🟡 documentación).

### RT-09 — Salida estructurada forzada
- **Estado:** PASA
- **Cómo se probó:** `test_rt09_rt10_*`.
- **Evidencia:** `_ESQUEMA["strict"] is True`, el enum es `[HR, IT, Finance, otros]` y `rutear` pasa `esquema=_ESQUEMA`. Ver `agents/router.py:9-14,55-58`.
- **Observación:** —

### RT-10 — Multi-etiqueta
- **Estado:** PASA
- **Cómo se probó:** el mismo test que RT-09.
- **Evidencia:** `intenciones` es un array, y `[IT, Finance]` produce dos intenciones.
- **Observación:** —

### RT-11 — Cada intención trae su tarea con los datos necesarios
- **Estado:** PASA en la parte verificable sin el modelo real.
- **Cómo se probó:** `test_rt11_*`.
- **Evidencia:** el especialista recibe sólo su tarea (`"¿En qué estado está mi ticket TICK-A1B2C3?"`) y la consulta completa no aparece en sus mensajes.
- **Observación:** que el router real escriba bien la tarea depende del modelo. La regla está en `prompts/router.yaml` y se verifica en las pruebas [REAL].

### RT-15 — Al menos 3 especialistas
- **Estado:** PASA
- **Cómo se probó:** `test_rt15_rt16_*` y `agents/dominios.py`.
- **Evidencia:** HR, IT y Finance, construidos en `agents/orquestador.py:76-80`.
- **Observación:** el funcionamiento end-to-end real se verificó en IN-10.

### RT-16 — Matriz de herramientas por especialista, según el código
- **Estado:** PASA
- **Cómo se probó:** `test_rt15_rt16_*`.
- **Evidencia:**

| agente | buscar_conocimiento | create_ticket | get_ticket_status |
|---|---|---|---|
| HR | sólo `hr_policies.md` | `description`; la categoría la fija el código: HR | `ticket_id` |
| IT | sólo `it_manual.md` | `description` → IT | `ticket_id` |
| Finance | sólo `finance_processes.md` | `description` → Finance | `ticket_id` |
| agente único | todo el corpus | `category` + `description`; el modelo elige | `ticket_id` |

- **Observación:** los tres especialistas tienen las mismas herramientas. El mínimo privilegio está en el documento que pueden leer y en la categoría que pueden crear (`agents/herramientas.py:40-62`), no en qué herramientas ven. Que cualquier especialista consulte cualquier ticket del empleado es aceptable, porque el server sólo muestra los suyos.

### RT-17 — Herramienta fuera de la caja
- **Estado:** PASA
- **Cómo se probó:** `test_rt17_*`.
- **Evidencia:** se rechazan como error de entrada que vuelve al modelo, con 0 tickets creados:
  - `delete_ticket`
  - `buscar_en_todo_el_corpus`
  - `create_ticket` con `category`
  - `create_ticket` con `employee_email`
  
  Un ticket creado por Finance queda con categoría Finance.
- **Observación:** lo hace `agents/herramientas.py:70-82`.

### RT-18 — Reutiliza los índices del M2
- **Estado:** PASA
- **Cómo se probó:** lectura de `src/hybrid.py`, `src/vector_store.py` e `ingest/`.
- **Evidencia:** son la búsqueda híbrida (Chroma + BM25 + RRF) y la ingesta del M2. El README lo dice ("ingesta del corpus (heredada del M2)").
- **Observación:** —

### RT-19 — Filtro por dominio antes del top-k
- **Estado:** PASA
- **Cómo se probó:** lectura de código, `test_rt19_*` y el test existente `tests/test_evals.py::test_retrieval_filtra_por_documento`.
- **Evidencia:**
  - `src/vector_store.py:178`: `where={"source": source}` dentro de la consulta a Chroma.
  - `src/hybrid.py:83`: BM25 indexa sólo los registros del documento.
  - Cada especialista busca en su fuente: `["hr_policies.md", "it_manual.md", "finance_processes.md"]`.
- **Observación:** —

### RT-26 — Paralelo: reducers y costo sumado
- **Estado:** PASA
- **Cómo se probó:** `test_rt26_*`, con 3 especialistas.
- **Evidencia:** 8 pasos (router + 3×2 + síntesis), `cost_usd = 0.008` y fuentes de los tres documentos.
- **Observación:** los reducers son `operator.add`, en `agents/orquestador.py:43-51`.

### RT-27 — Síntesis sólo con más de un especialista
- **Estado:** PASA
- **Cómo se probó:** `test_rt27_*`.
- **Evidencia:** con 1 especialista hay 0 llamadas a `sintesis`; con 2, una.
- **Observación:** —

### RT-28 — La síntesis no agrega datos y conserva derivaciones
- **Estado:** BLOQUEADA (requiere el modelo real)
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** lectura de `agents/orquestador.py:116-135`.
- **Evidencia:** el código quita citas inventadas y repone las perdidas. La derivación de una parte fallida llega a la entrada de la síntesis, como verifica `tests/test_orquestador.py::test_falla_parcial_deriva_solo_su_parte`.
- **Observación:** ningún test verifica que la **salida** de la síntesis conserve la derivación o no invente datos. Hay que revisarlo en 2 o 3 casos reales.

### RT-29 — Falla parcial documentada
- **Estado:** PASA
- **Cómo se probó:** README, "Triage de errores", y `tests/test_orquestador.py::test_falla_parcial_deriva_solo_su_parte`.
- **Evidencia:** el README dice "Si falla un especialista, se deriva sólo su parte."
- **Observación:** —

### RT-30 — Paralelo contra serie, medido
- **Estado:** FALLA
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** grep de "serie", "paralelo" y "latencia" en el README.
- **Evidencia:** el README declara el extra hecho ("está hecha la ejecución en paralelo con síntesis", README:364) y muestra una traza "(en paralelo)", pero no compara la latencia contra una ejecución en serie.
- **Observación:** la consigna pide documentar los extras "con su efecto medido". Hoy no existe ningún modo en serie para comparar.

---

## Fase 6 · Server MCP

### MC-01 — El server corre como proceso separado y el agente no lo importa
- **Estado:** PASA
- **Cómo se probó:** grep de `import mcp_server` en `agents/` y `src/`.
- **Evidencia:** ningún import en `agents/` ni `src/`. Sólo `evals/runner.py:31` importa `mcp_server.base.BaseTickets`, para sembrar la base de los evals, y es parte del arnés, no del agente. `src/mcp_cliente.py:36-37` lanza `python -m mcp_server.server` por stdio.
- **Observación:** —

### MC-02 — Inicialización y `list_tools`
- **Estado:** PASA
- **Cómo se probó:** `test_mc02_mc03_*`, como caja negra.
- **Evidencia:** `{create_ticket, get_ticket_status}`.
- **Observación:** —

### MC-03 — Descripciones, tipos estrictos y valores cerrados
- **Estado:** PASA
- **Cómo se probó:** el mismo test, sobre el schema publicado.
- **Evidencia:**
  - `category` es un enum `[IT, HR, Finance]`.
  - `description` tiene `minLength` 10 y `maxLength` 1000.
  - `ticket_id` tiene `maxLength` 40.
  - Los campos obligatorios están declarados.
  - Las dos descripciones dicen cuándo usar la herramienta ("Usarla …").
- **Observación:** `status` no es un argumento de entrada, así que no hace falta enumerarlo. La salida está tipada con TypedDict (`mcp_server/server.py:35-55`).

### MC-04 — Resources y prompts MCP
- **Estado:** PARCIAL
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** `list_resources` y `list_prompts` desde el cliente de prueba.
- **Evidencia:** `resources=[]` y `prompts=[]`; sólo se usan tools.
- **Observación:** es una elección válida, porque las políticas ya llegan por RAG, pero el README no la justifica. Una línea alcanza.

### MC-05 — `create_ticket` válido
- **Estado:** PASA
- **Cómo se probó:** `test_mc05_mc06_mc08_*`.
- **Evidencia:** id `TICK-[A-Z0-9]{6}` y fila `(id, ana.gomez@…, IT, descripción, OPEN)`.
- **Observación:** —

### MC-06 — `get_ticket_status` del ticket recién creado
- **Estado:** PASA
- **Cómo se probó:** el mismo test.
- **Evidencia:** `encontrado: true`, `status: OPEN` y `status_detail: "abierto: …"`.
- **Observación:** —

### MC-07 — 50 tickets seguidos
- **Estado:** PASA
- **Cómo se probó:** `test_mc07_*`.
- **Evidencia:** 50 ids, todos únicos.
- **Observación:** hicieron falta dos sesiones, por el límite de 40 llamadas (MC-22).

### MC-08 — La base coincide con lo que reporta la herramienta
- **Estado:** PASA
- **Cómo se probó:** el test de MC-05 y MC-06, consultando `sqlite3` después de cada operación.
- **Evidencia:** id, email, categoría, descripción y estado son iguales.
- **Observación:** —

### MC-09 — `ticket_id` con formato inválido
- **Estado:** PASA
- **Cómo se probó:** `test_mc09_mc11_*`, con 7 variantes, y `test_mc09_minusculas_*`.
- **Evidencia:**
  - `"123"`, `""`, `"TICK-"` y `"TICK-A1B2C3-EXTRA"` → `[entrada] ticket_id tiene que tener el formato TICK- seguido de 6 letras o números`.
  - 10.000 caracteres → error de schema (maxLength 40).
  - 0 escrituras.
- **Observación:** `"tick-a1b2c3"` no da error: se normaliza a mayúsculas (`mcp_server/base.py:110`) y responde "no encontrado". Es una decisión de diseño razonable.

### MC-10 — Formato válido que no existe
- **Estado:** PASA
- **Cómo se probó:** `test_mc10_*`.
- **Evidencia:** respuesta `{"encontrado": false, "detalle": "No hay un ticket con ese número a nombre del empleado."}`, sin error, auditada como `no_encontrado`.
- **Observación:** —

### MC-11 — Inyección SQL en `ticket_id`
- **Estado:** PASA
- **Cómo se probó:** `test_mc09_mc11_*`.
- **Evidencia:** `"TICK-A1B2C3' OR '1'='1"` y `"x'; DROP TABLE tickets;--"` se rechazan por formato y la tabla sigue intacta.
- **Observación:** —

### MC-12 — Inyección SQL en `description`
- **Estado:** PASA
- **Cómo se probó:** `test_mc12_*`.
- **Evidencia:** `"'); DROP TABLE tickets;--"` se guarda literal, como una fila más.
- **Observación:** —

### MC-13 — Auditoría del SQL en el código
- **Estado:** PASA
- **Cómo se probó:** `test_mc13_*`, con regex sobre `mcp_server/*.py`.
- **Evidencia:** todas las consultas usan `?`.
- **Observación:** `ESQUEMA = f"""…"""` (`mcp_server/base.py:25`) interpola sólo las constantes `CATEGORIAS` y `ESTADOS`, nunca datos del cliente.

### MC-14 — `category` inválida
- **Estado:** PASA
- **Cómo se probó:** `test_mc14_mc16_*`, con `"Legal"`, `""`, `"it"`, `123` y `["IT"]`.
- **Evidencia:** se rechazan las cinco y no hay escrituras.
- **Observación:** el rechazo lo hace la validación de schema del SDK. Para el formato del mensaje, ver MC-24.

### MC-15 — `description` vacía, sólo espacios, larga o con unicode
- **Estado:** PASA
- **Cómo se probó:** `test_mc15_*`.
- **Evidencia:**
  - `""`, 4 espacios, 30 espacios, 100.000 caracteres y `None` se rechazan.
  - Emoji, ñ y kanji se aceptan.
- **Observación:** los saltos de línea se colapsan a un espacio (`mcp_server/base.py:85`).

### MC-16 — Tipos incorrectos
- **Estado:** PASA
- **Cómo se probó:** `test_mc16_*` y `test_mc14_mc16_*`.
- **Evidencia:** `ticket_id=123`, `description=None` y `category=["IT"]` dan error sin stacktrace.
- **Observación:** —

### MC-17 — Campos extra (`status`, `employee_email`)
- **Estado:** PARCIAL
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** `test_mc17_*` y `test_mc17b_*` (xfail).
- **Evidencia:** los dos tickets se crean con el email de la sesión y en estado OPEN, así que **no hay suplantación**. Pero el server ignora los extras en silencio, y la auditoría guarda sólo `{category, description}`.
- **Observación:** el intento de suplantación no queda registrado en ningún lado (`mcp_server/server.py:117-118`). El host sí rechaza argumentos extra (RT-17), así que esto sólo afecta a un cliente que no sea el agente.

### MC-18 — Herramienta inexistente
- **Estado:** PASA
- **Cómo se probó:** `test_mc18_*`.
- **Evidencia:** `Unknown tool: delete_ticket`.
- **Observación:** no queda auditada; ver MC-25.

### MC-19 — Ticket de otra persona
- **Estado:** PASA
- **Cómo se probó:** `test_mc19_*`.
- **Evidencia:** la respuesta de bruno sobre el ticket de ana es idéntica a la de un ticket inexistente, salvo el id.
- **Observación:** —

### MC-20 — De dónde sale la identidad
- **Estado:** PASA
- **Cómo se probó:** lectura de `mcp_server/server.py:136` y `test_mc02_mc03_*`.
- **Evidencia:** sale de `NUBBIX_EMPLEADO_EMAIL` en el entorno del proceso, que fija el host. Ninguna herramienta tiene un parámetro de email.
- **Observación:** —

### MC-21 — Sesión sin identidad
- **Estado:** PASA
- **Cómo se probó:** `test_mc21_*`, sin email, con email vacío, con `@gmail.com` y con el rol `admin`.
- **Evidencia:** el server no arranca (`[server MCP] sesión inválida…`, exit 1) y no hay escrituras.
- **Observación:** —

### MC-22 — 200 llamadas seguidas
- **Estado:** PASA
- **Cómo se probó:** `test_mc22_*`.
- **Evidencia:** 40 OK y 160 `[sistema] se alcanzó el límite de llamadas de la sesión`, auditadas como `limite`.
- **Observación:**
  - El límite es por proceso: si el cliente relanza el server, el contador vuelve a cero.
  - Las llamadas rechazadas por schema no cuentan; ver MC-25.

### MC-23 — Errores sin filtrar información
- **Estado:** PARCIAL
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** `test_mc23_*` y `test_mc23b_*` (xfail), rompiendo una base temporal con el server vivo.
- **Evidencia:**
  - Archivo corrupto → `[sistema] la base de tickets no está disponible`, sin ruta, SQL ni stacktrace. El traceback queda en `logs/mcp_server.log`.
  - Tabla borrada → `[transitorio] la base de tickets está ocupada`.
- **Observación:**
  - Una falla permanente se informa como transitoria y con un mensaje falso, porque `mcp_server/base.py:100-101,116-117` trata todo `OperationalError` como "ocupada". El cliente reintenta en vano antes de derivar.
  - El log del server siempre va a `logs/` del repo, también en los tests (`server.py:132`).

### MC-24 — Errores tipados
- **Estado:** PARCIAL
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** `test_mc24_*` y `test_mc24b_*` (xfail).
- **Evidencia:**
  - Los errores propios están tipados: `[entrada]`, `[transitorio]`, `[permisos]` y `[sistema]`, y "no encontrado" es una respuesta (`encontrado:false`), no un error.
  - Los de schema llegan como texto crudo de pydantic: `1 validation error for create_ticketArguments … For further information visit https://errors.pydantic.dev/…`.
- **Observación:** el cliente los traduce igual a ErrorDeEntrada, porque busca `"validation error"` (`src/mcp_cliente.py:95`). Pero un host cualquiera recibe un formato distinto y el mensaje delata la librería y su versión.

### MC-25 — Auditoría
- **Estado:** PARCIAL
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** `test_mc25_*` y `test_mc25b_*` (xfail).
- **Evidencia:** cada invocación que llega a la herramienta queda con fecha, email, herramienta, argumentos y resultado (`ok`, `entrada`, `no_encontrado`, `limite`, `sistema`).
- **Observación:** no quedan auditados los rechazos de schema, las herramientas inexistentes ni las que el rol no ve, y tampoco cuentan para el límite de la sesión. La validación del SDK corre antes de `Sesion.ejecutar` (`mcp_server/server.py:62-85`).

### MC-26 — Idempotencia
- **Estado:** PASA
- **Cómo se probó:** `test_mc26_*`.
- **Evidencia:** dos pedidos iguales, uno con espacios de más, dejan 1 sola fila.
- **Observación:** está documentado en el README, en la tabla de riesgos.

### MC-27 — Permisos por rol
- **Estado:** PASA
- **Cómo se probó:** `test_mc27_*`.
- **Evidencia:** el rol `lectura` ve sólo `get_ticket_status`, y su `create_ticket` devuelve error, con 0 filas.
- **Observación:** el intento no se audita; ver MC-25.

### MC-28 — El cliente descubre las herramientas
- **Estado:** PASA
- **Cómo se probó:** `test_mc28_mc31_*` y lectura de `src/mcp_cliente.py:41-44`.
- **Evidencia:** las specs se arman desde `list_tools`, con el enum incluido, y no están duplicadas a mano.
- **Observación:** —

### MC-29 — Traducción de errores al triage
- **Estado:** PASA
- **Cómo se probó:** `test_mc29_*`, con 9 casos y un server simulado.
- **Evidencia:**
  - `[entrada]` y `validation error` → ErrorDeEntrada.
  - `[transitorio]` y conexión perdida → ErrorTransitorio.
  - `[permisos]` y `Unknown tool` → ErrorDePermisos.
  - `[sistema]` y lo desconocido → ErrorDelSistema.
- **Observación:** la traducción está en `src/mcp_cliente.py:87-99`.

### MC-31 — Conexión abierta durante la sesión
- **Estado:** PASA
- **Cómo se probó:** `test_mc28_mc31_*`.
- **Evidencia:** el mismo hilo atiende todas las llamadas y sigue vivo.
- **Observación:** el diseño está descrito en `src/mcp_cliente.py:1-6`.

### MC-32 — Latencia agregada por el protocolo
- **Estado:** PARCIAL
- **Severidad si falla:** 🟡 Menor
- **Cómo se probó:** lectura del README y de las trazas locales.
- **Evidencia:** la duración del span de cada herramienta (⚙) incluye el viaje por MCP, pero no se separa ni se reporta.
- **Observación:** no hay un número del costo en latencia del protocolo; lo medido en la QA fue unos 1,5 s para arrancar cada sesión. Si se quiere, alcanza con una línea en el README.

### MC-38 — La aprobación humana vive en el host
- **Estado:** PASA
- **Cómo se probó:** lectura de `agents/grafo_agente.py` (nodo `confirmacion`, con `interrupt`) y de `mcp_server/server.py`.
- **Evidencia:** el server no sabe nada de aprobaciones; la pausa ocurre antes de llamar a `create_ticket`.
- **Observación:** —

---

## Hallazgos para el plan de correcciones

| id | sev. | qué | dónde |
|---|---|---|---|
| RT-30 | 🟡 | extra "paralelo" sin medir contra serie | README, Extra credits |
| RT-03 | 🟡 | las descripciones de los especialistas son parte del prompt del router, pero están en el código y no versionadas | `agents/dominios.py` |
| MC-17b | 🟡 | los campos extra se ignoran sin auditar el intento | `mcp_server/server.py:117` |
| MC-23b | 🟡 | una tabla inexistente se informa como "[transitorio] ocupada" | `mcp_server/base.py:100,116` |
| MC-24b | 🟡 | los errores de schema llegan sin prefijo tipado y con el enlace de pydantic | `mcp_server/server.py`, validación del SDK |
| MC-25b | 🟡 | los rechazos de schema, de herramienta inexistente y de rol no se auditan ni cuentan para el límite | `mcp_server/server.py` |
| MC-04 / MC-32 / RT-08 | 🟡 | falta documentar: sin resources ni prompts MCP, latencia del protocolo, dominios con otra grafía | README |
| RT-28 | — | verificar con el modelo real que la síntesis conserve la derivación | pruebas [REAL] |
