# Atlas de arquitectura de crAIX

[Inicio](../README.md) · [Catálogo de código](catalogo-tecnico.md) · [Auditoría](auditoria-arquitectura.md) · [Antecedentes](arquitectura.md)

**Versión 0.4.2 · Rama interfaz-fase-1 · Base f9371f8**  
Guía de lectura del código. Las flechas indican flujo de datos o control. Las discontinuas marcan caminos opcionales. Los valores proceden de [settings.yaml](../config/settings.yaml) en esta revisión y pueden variar por instalación.

| Si quieres seguir… | Empieza aquí |
| --- | --- |
| Un archivo desde la tarjeta hasta el resultado | [1. Despliegue](#despliegue) · [2. Detección](#deteccion) · [3. Revisión](#revision) |
| Una especie sugerida y sus vecinos | [4. SpeciesNet](#especies) · [5. Memoria visual](#memoria) |
| Una pregunta o acción de INGA | [6. Canales](#inga) · [7. MCP](#mcp) · [8. Decisiones](#propuestas) |
| Un video o un indicador del informe | [9. Conducta](#conducta) · [10. Ecología](#ecologia) |
| Una escritura interrumpida y su recuperación | [11. Persistencia](#datos) · [12. Límites de confianza](#limites) |
| Un caso de punta a punta | [13. Ejemplo](#ejemplo) · [14. Mantenimiento](#mantenimiento) |

Despliega los apartados de detalle y sigue los enlaces al código. El [catálogo](catalogo-tecnico.md) permite pasar de una ruta HTTP o herramienta MCP a su función. GitHub presenta los diagramas con Mermaid sin ejecutar JavaScript del proyecto.

<a name="despliegue"></a>

## 1. Despliegue y ciclo de vida

```mermaid
flowchart TB
  UI["Navegador local"] -->|HTTP| API
  subgraph Core["Proceso Python de crAIX"]
    API["Uvicorn y FastAPI"] --> Jobs["JobManager"]
    API --> Rev["Revisión y especies"]
    API --> Eco["Analítica y exportación"]
    API --> Agent["AgentService y chat"]
    Jobs --> MD["MegaDetector"]
    Rev --> SN["SpeciesNet"]
    Agent --> Rev
    Agent --> Jobs
    Agent --> Eco
  end
  MD --> C[("Campaña")]
  Rev --> C
  C --> Eco
  SN --> L[("Memoria del usuario")]
  Agent -.-> V["llama-server local para conducta"]
  Agent -.-> AI["Proveedor de IA local o remoto"]
  Host["Cliente MCP"] -->|stdio| MCP["craix-mcp"]
  MCP -->|HTTP local| API
```

[Arranque](../src/craix/__main__.py) → [composición de servicios](../src/craix/api/server.py) → [registro del agente](../src/craix/agent/api.py). El lanzador inicia crAIX en el equipo. La configuración apunta a `127.0.0.1:8765`. La interfaz se sirve desde [api/static](../src/craix/api/static). El servidor comparte objetos entre rutas de interfaz y operaciones de agente. La precarga del detector usa un hilo si hay pesos, está habilitada y el arranque no es en modo `--agente`.

<details>
<summary>Procesos, señales y diagnóstico</summary>

| Canal | Qué transporta | Dónde seguirlo |
| --- | --- | --- |
| HTTP | Formularios, selección de carpeta, trabajos, revisión, resultados | [API principal](catalogo-tecnico.md#grupo-3) |
| MJPEG | Cuadros JPEG sucesivos del trabajo activo | `GET /api/jobs/current/stream` |
| SSE | Eventos de conversación con posibilidad de reanudar desde un evento | `GET /api/agent/chat/eventos` |
| WebSocket | Terminal interactiva de suscripción | `/api/agent/terminal` · [terminal.py](../src/craix/chat/terminal.py) |
| stdio | Solicitudes y respuestas del cliente MCP externo | [Punto de entrada](../src/craix/mcp_server/__main__.py) |
| HTTP de bucle local | Operaciones del puente MCP y, en otro puerto, inferencia de conducta | [Cliente](../src/craix/mcp_server/client.py) · [Motor](../src/craix/comportamiento/motor.py) |

La actividad de agente y la del navegador tienen plazos separados. El valor de cierre por inactividad de interfaz es 3 minutos. Para investigar rendimiento, distinguir [estado de trabajo](../src/craix/pipeline/state.py), [rendimiento](../src/craix/pipeline/rendimiento.py) y [registro opcional de recursos](../src/craix/pipeline/resources.py). El arranque sin consola escribe en `%LOCALAPPDATA%/crAIX/logs/crAIX.log`. Ver [entrega](entrega.md) y [diagnóstico](../src/craix/diagnostico.py).

</details>

<a name="deteccion"></a>

## 2. De la carpeta de campaña al individuo

```mermaid
flowchart TD
  A["Carpeta madre y cámaras"] --> B["Elegir cámaras y enumerar pendientes"]
  B --> C{"Tipo de medio"}
  C -->|Video| D["Lector y cola de cuadros"]
  C -->|Foto| E["Decodificar imagen"]
  D --> F["MegaDetector por cuadro muestreado"]
  E --> G["MegaDetector sobre foto"]
  F --> H["Filtrar cajas y asociar trayectorias"]
  H --> I["Confirmación y conteo simultáneo"]
  G --> J["Filtrar cajas y contar"]
  I --> K{"Resultado del archivo"}
  J --> K
  K -->|Fauna| L["Recortes ROI y registros por individuo"]
  K -->|Vacío o persona| M["Separación por tipo y estado"]
  K -->|Fallo de lectura| N["Incidencia de lectura"]
  L --> O["Finalizar movimiento y persistencia"]
  M --> O
  F -.-> P["Hilo de vista previa y MJPEG"]
  O --> Q["Actualizar progreso y continuar"]
```

1. [Importación](../src/craix/storage/importacion.py) y [carpetas](../src/craix/storage/folders.py) organizan la entrada. La selección se hace por cámara. El trabajo admite videos MP4, MOV y AVI e imágenes JPG, JPEG y PNG según configuración.
2. `POST /api/jobs` arranca [JobManager](../src/craix/pipeline/jobs.py). [Stage1Runner](../src/craix/pipeline/stage1.py) procesa archivos y mantiene la vista previa separada del hilo de inferencia. El cliente lee `GET /api/jobs/current` y puede pedir `POST /api/jobs/current/cancel`. Si se cancela el análisis del video en curso, queda sin mover.
3. [MegaDetector](../src/craix/detection/megadetector.py) distingue animal, persona y vehículo. Se configura `md_v5a.0.0.pt`, umbral 0,5 y preferencia FP16. El dispositivo y la precisión efectiva dependen del equipo. [modelos.py](../src/craix/modelos.py) interviene en la validación de pesos.
4. [VideoAnalyzer](../src/craix/detection/video_analyzer.py) usa cola de 16, salto inicial 3 y máximo 15. La confirmación está configurada en 2 detecciones. Con conteo activo se sigue buscando a lo largo del video. La salida temprana tras 3 segundos de gracia corresponde al modo sin conteo. Se conservan señales débiles para revisión.
5. [Seguimiento](../src/craix/detection/tracking.py) asocia cajas por solapamiento, cercanía y movimiento. Parámetros del perfil actual incluyen separación máxima de 1,5 s, 2 aciertos mínimos y contención 0,9 para duplicados. Se estima el máximo simultáneo con soporte temporal. Una trayectoria fragmentada puede producir más recorridos que individuos.
6. Para cada trayectoria candidata se favorece confianza por área y se amplía la región de interés (ROI) por 1,5. [Metadatos](../src/craix/storage/metadata.py), [ROI](../src/craix/storage/roi.py) y [rutas](../src/craix/storage/rutas.py) conectan el recorte al original. La vista previa tiene ancho máximo configurado de 960 y JPEG de calidad 75. Esos parámetros afectan la presentación.

<details>
<summary>Salidas de la primera etapa y casos límite</summary>

- Los originales clasificados cambian de ubicación. `detected_videos` y `detected_images` contienen fauna. `no_animals_videos` y `no_animals_images` separan vacíos. Las personas tienen carpetas específicas. Una escena mixta puede conservarse como fauna con marca de persona.
- `ROI_animal_images` contiene evidencia derivada. `resumen_etapa1.csv` resume el procesamiento. La base de campaña conserva también traslados e ilegibles.
- Una caja contenida en la detección de una persona puede corresponder a equipo que lleva encima. Conviene consultar el original si la evidencia es ambigua.
- Para verificar cambios de conteo, contrastar [pruebas de conteo](../tests/test_counting.py), [etapa 1](../tests/test_stage1.py) y [recorridos](../src/craix/pipeline/tracks.py).

</details>

<a name="revision"></a>

## 3. Revisión de detecciones y acceso a especies

```mermaid
sequenceDiagram
  actor B as Biólogo
  participant U as Interfaz
  participant R as ReviewService
  participant D as Campaña
  participant S as Stage3Runner
  U->>R: Pedir archivos procesados
  R->>D: Leer registros y decisiones
  R-->>U: Estado y versión observada
  B->>U: Aprobar o corregir evidencia
  U->>R: Enviar decisión y seen
  alt El registro cambió
    R-->>U: Conflicto y estado actualizado
  else La decisión sigue vigente
    R->>D: Aplicar y anotar revisión
    S->>D: Consultar pendientes y recortes por cámara
    S-->>U: Cámaras elegibles para clasificar
  end
```

[ReviewService](../src/craix/review/service.py) trabaja sobre lo ya separado. `POST /api/review/items` lista, `/api/review/decision` aplica y `/api/review/undo` y `/api/review/redo` permiten revisar la secuencia. Corregir un falso positivo puede retirar ROI a `ROI_descartados`. Recuperar un falso negativo requiere evidencia del cuadro elegido. [Impacto](../src/craix/review/impact.py) y [traza](../src/craix/review/trace.py) ayudan a seguir las consecuencias.

**La barrera se evalúa por cámara.** En [cameras_status y start](../src/craix/pipeline/stage3.py), `lista` exige cero pendientes de revisión y al menos un recorte. El inicio selecciona cámaras listas con recortes sin identificar o, con `redo`, resultados de otro método que deban revisitarse. El nombre interno `Stage3Runner` explica el salto de numeración después de la revisión humana.

<a name="especies"></a>

## 4. Clasificación multivista

```mermaid
flowchart TD
  A["ROI principal"] --> G["Grupo de vistas por animal"]
  B["Cuadros adicionales del recorrido"] -.-> G
  G --> C["RGB de 480 por 480 y escala de 0 a 1"]
  C --> D["Aplanar grupos y formar lotes"]
  D --> E["SpeciesNet en PyTorch"]
  E --> F["Softmax por vista"]
  F --> H["Promedio por grupo y filtro de clases"]
  H --> I["Renormalizar y seleccionar cinco etiquetas"]
  I --> J["Geocerca y resolución taxonómica"]
  J --> K["Sugerencia y revisión de especie"]
  E -.-> L["Activación de la vista principal"]
  L --> M[("Memoria visual")]
  K --> N["Guardar decisión y procedencia"]
  N --> M
```

[Stage3Runner](../src/craix/pipeline/stage3.py) prepara el trabajo con `POST /api/species/start`. [vistas.py](../src/craix/species/vistas.py) busca momentos adicionales en video. El perfil usa SpeciesNet v4.0.3a, país COL, umbral 0,5, cinco vistas adicionales solicitadas y lotes de 16. El número efectivo depende de la evidencia disponible. Una foto puede aportar únicamente el ROI.

En [SpeciesClassifier.predict_views](../src/craix/species/classifier.py) se conservan los límites de cada grupo al concatenar lotes. Se calcula la media de las probabilidades por clase, se separa la masa de clases `NOT_ANIMAL` salvo `HUMAN`, se normaliza y se ordena. El top 5 representa el grupo. La activación para similitud corresponde al recorte principal.

[Taxonomía](../src/craix/species/taxonomy.py) resuelve etiquetas, geocerca y niveles superiores cuando la evidencia no alcanza para especie. El país y el umbral afectan la interpretación. `POST /api/species/apply` permite reaplicar criterios. [SpeciesReview](../src/craix/review/species_review.py) registra aprobaciones y correcciones. Al cambiar el protocolo de vistas, distinguir recalcular con probabilidades almacenadas de repetir inferencia sobre otras imágenes.

<a name="memoria"></a>

## 5. Embeddings y memoria entre campañas

```mermaid
flowchart LR
  A["Gancho en avg_pool"] --> B["Vector de 1280 componentes"]
  B --> D[("memoria.db")]
  C["Decisión y procedencia"] --> D
  D --> E["Misma versión y etiquetas admisibles"]
  E --> F["Muestra por especie"]
  F --> G["Vectores unitarios"]
  Q["Vector de consulta"] --> H["Distancia coseno"]
  G --> H
  H --> I["Excluir coincidencias y aplicar geocerca"]
  I --> J["Hasta tres especies con evidencia"]
```

**Qué aprende el lector.** El gancho temporal sobre `SpeciesNet/efficientnetv2-m/avg_pool/Mean_Squeeze__3825` captura la representación anterior a la capa final durante la misma inferencia. Si esa capa falta, el clasificador puede entregar predicciones sin vector. Un error al guardar embeddings se registra sin invalidar el resultado taxonómico. Los pesos permanecen intactos.

[Memoria](../src/craix/lector/memoria.py) enlaza campaña, recorte, huella, cámara, momento, versión, vector, etiqueta y procedencia. Una fila puede quedar vigente, archivada o sin etiqueta. Reiniciar una campaña puede conservar referencias archivadas en `%USERPROFILE%/.craix/lector/memoria.db`. Deshacer una confirmación puede retirar la etiqueta utilizable.

<details>
<summary>Algoritmo de búsqueda, distancias y evaluación</summary>

1. [Book y find](../src/craix/lector/parecidos.py) restringen la comparación a la versión compatible. Se seleccionan ejemplos confirmados individualmente, eliminando duplicados y evitando etiquetas automáticas o aprobaciones masivas. La muestra privilegia encuentros variados hasta 500 recortes por especie.
2. Un vector float32 ocupa 1280 × 4 = 5120 bytes antes de metadatos. El bloque rápido usa hasta 256 MB. El excedente se conserva en media precisión y se convierte por bloques de 4096 para comparar.
3. Para vectores unitarios, `d = 1 - u · v`. Menor distancia implica mayor similitud. El límite de sugerencia es 0,35 y el parecido alto llega a 0,25. Una distancia de 0,2 no equivale a una probabilidad del 80 %.
4. Se excluyen las huellas iguales y las referencias de la misma cámara con diferencia de hasta 30 minutos. Para reconocer el mismo video se compara su nombre normalizado y una diferencia temporal inferior a un segundo, o la misma cámara si falta el tiempo. Esta heurística puede perder copias renombradas. Se filtra por país y se muestran como máximo tres especies. Si falta la fotografía de referencia, el resultado puede carecer de miniatura.
5. `POST /api/species/similar` expone la búsqueda. `pista_parecidos` está desactivada en la configuración de referencia. Al activarla puede aportar texto a la revisión de cerca de INGA.
6. `python -m craix.lector --medir` evalúa separando cámaras y consulta el historial de sugerencias. `--completar` permite recuperar vectores faltantes. Ver [guía del lector](lector.md) y [pruebas de similitud](../tests/test_parecidos.py).

La consulta es una comparación matricial local con NumPy. El historial de conversaciones y el contexto del modelo de lenguaje siguen otra ruta.

</details>

<a name="inga"></a>

## 6. INGA y los canales de asistencia

INGA es el rol de auxiliar biológico. Su comportamiento combina instrucciones, herramientas, evidencia de campaña, políticas locales y el modelo seleccionado. Los modelos de detección y clasificación se pueden ejecutar sin iniciar una conversación.

```mermaid
flowchart TB
  U["Persona"] --> Chat["Chat integrado"]
  U --> Direct["Revisión directa"]
  U --> Term["Terminal de suscripción"]
  U --> Desk["Aplicación MCP externa"]
  Chat --> T["Toolbox y cliente local"]
  T --> Ops["svc.operate y AgentOps"]
  Chat --> P{"Proveedor elegido"}
  P --> O["Ollama configurado"]
  P --> Cloud["Claude o ChatGPT"]
  Direct --> M["Mosaico con pistas"]
  M --> JSON["Respuesta estructurada del modelo"]
  JSON --> Rules["Reglas de resolución"]
  Term --> CLI["Claude Code"]
  CLI --> Bridge["Puente MCP"]
  Desk --> Bridge
  Bridge --> Ops
  Ops --> Rules
  Rules --> R["Aceptación según reglas o propuesta"]
```

| Camino | Orquestación | Evidencia y contexto |
| --- | --- | --- |
| Chat integrado | [service.py](../src/craix/chat/service.py), [tools.py](../src/craix/chat/tools.py), [providers.py](../src/craix/chat/providers.py) | Conversación, adjuntos, llamadas a herramientas, resultados y eventos. `Toolbox` oculta o sustituye parte del catálogo. |
| Revisión directa | [direct.py](../src/craix/chat/direct.py) | crAIX elige casos y forma mosaicos. Cada petición contiene imagen y pistas, con respuesta JSON independiente del historial. |
| ChatGPT | [chatgpt.py](../src/craix/chat/chatgpt.py) | Flujo de autorización de cuenta y solicitudes a Responses. |
| Suscripción de Claude Code | [claude_cli.py](../src/craix/chat/claude_cli.py), [terminal.py](../src/craix/chat/terminal.py), [revisor.py](../src/craix/chat/revisor.py) | ConPTY y terminal web. Puede delegar mosaicos al revisor separado. |
| Aplicaciones de escritorio | [conexiones.py](../src/craix/chat/conexiones.py), [claude_app.py](../src/craix/chat/claude_app.py) | Registro del servidor MCP en un cliente externo. El cliente decide qué envía a su proveedor. |
| Voz | [voz.py](../src/craix/chat/voz.py) | Transcripción local con faster-whisper. El texto puede incorporarse a la conversación elegida. |

<details>
<summary>Continuidad del chat, contexto y costos</summary>

[Sesiones](../src/craix/chat/sessions.py), [historial](../src/craix/chat/history.py) y [transcripción](../src/craix/chat/transcript.py) cubren continuidad y lectura de conversaciones. [Consumo](../src/craix/chat/consumo.py) y [monitor](../src/craix/chat/monitor.py) permiten seguir el uso. Los parámetros del agente incluyen presupuestos de imágenes y llamadas. Revisar un mosaico con contexto acumulado puede tener un costo diferente a una petición directa. Ver [chat](chat.md) e [INGA](inga.md).

</details>

<a name="mcp"></a>

## 7. MCP de extremo a extremo

```mermaid
sequenceDiagram
  participant H as Cliente MCP
  participant M as FastMCP
  participant C as CraixClient
  participant A as API local
  participant S as AgentOps
  participant D as Servicios de campaña
  H->>M: Invocar herramienta por stdio
  M->>C: Preparar operación y argumentos
  C->>A: POST /api/agent/op/{name}
  A->>A: Comprobar host, nombre y firma
  A->>A: Resolver carpeta autorizada y actividad
  A->>S: Despachar operación
  S->>D: Aplicar controles de la operación
  D-->>S: Estado, evidencia o referencia de trabajo
  S-->>A: Resultado
  A-->>C: datos e imágenes cuando corresponda
  C-->>M: Respuesta local
  M-->>H: Resultado de herramienta
```

**Puente externo.** El ejecutable `craix-mcp` entra por [mcp_server](../src/craix/mcp_server/__main__.py). [server.py](../src/craix/mcp_server/server.py) define herramientas, instrucciones y adaptación a MCP. [client.py](../src/craix/mcp_server/client.py) usa HTTP sin proxy. Los servicios de crAIX conservan el acceso de negocio a la campaña y los modelos.

**Atajo interno.** `chat/tools.py::_Local.op` invoca `svc.operate` en el proceso de la interfaz. Comparte la resolución de carpeta y el despacho. La validación de solicitud HTTP pertenece al camino externo. `_Local.human` rechaza decisiones reservadas a una persona.

**Descubrimiento.** `GET /api/agent/ping` devuelve versión, modo, operaciones y límites. `agent/api.py` arma la tabla mediante introspección de métodos públicos de `AgentOps`. Un método auxiliar público también podría incorporarse a la tabla. Revisar las altas al modificar esa clase.

<details>
<summary>Secuencias de herramientas y correspondencia de contratos</summary>

| Objetivo | Herramientas representativas |
| --- | --- |
| Contexto | `open_project` → `list_cameras` → `get_pending_files` → `get_processing_configuration` |
| Procesar | `start_detection` → `get_job_status` → `validate_stage_completion`. Si falla, `get_processing_errors` y `retry_failed_files` |
| Controlar un trabajo | `pause_processing`, `resume_processing`, `cancel_processing`. [campaign.py](../src/craix/agent/campaign.py) coordina los trabajos persistentes. |
| Revisar | `plan_review` → `get_review_mosaic` → `resolve_review_mosaic`. Para investigar, `get_video_frames`, `get_animal_crop` y `detect_animals_in_frame` |
| Identificar | `start_species_classification` → `get_species_predictions` → `search_species_taxonomy` |
| Decidir | `list_review_proposals` → `get_review_proposal` → `request_human_approval` → `apply_review_proposal` cuando procede |
| Verificar | `get_review_history`, `get_traceability`, `start_audit`, `answer_audit`, `audit_status` |
| Comunicar | `query_campaign_data`, `generate_chart`, `create_report`, `export_results`, `list_generated_files` |

Las 80 [herramientas](catalogo-tecnico.md#grupo-6) y las 77 [operaciones](catalogo-tecnico.md#grupo-1) pertenecen a capas diferentes. Algunas herramientas coordinan solicitudes o decisiones humanas. Los trabajos largos devuelven estado y referencias. Usar `esperar_con` cuando lo facilite la respuesta para evitar consultas continuas. Ver [manual MCP](mcp.md).

</details>

<a name="propuestas"></a>

## 8. Evidencia, política y trazabilidad

```mermaid
stateDiagram-v2
  [*] --> Pendiente
  Pendiente --> Aprobada: Persona o política habilitada
  Pendiente --> Rechazada: Descartar
  Pendiente --> Retirada: Retirar
  Aprobada --> Obsoleta: Evidencia cambió
  Aprobada --> Aplicada: Huella vigente
  Aplicada --> Deshecha: Deshacer
```

Diagrama simplificado del ciclo de una [propuesta](../src/craix/agent/proposals.py). No todos los trabajos generan propuestas.

1. [Triaje](../src/craix/agent/triage.py) y [mosaicos](../src/craix/agent/mosaics.py) priorizan incertidumbre, señales débiles y muestras de control. El perfil incluye una fracción aleatoria de 0,05 y un umbral de reanálisis de 0,15. Estos valores cumplen fines distintos al umbral de detección ordinaria.
2. [Evidencia](../src/craix/agent/evidence.py) prepara recortes, cuadros y láminas. Las reglas de revisión pueden aceptar coincidencias. Un desacuerdo puede originar una propuesta con motivo, autor y evidencia.
3. [Policy](../src/craix/agent/policy.py) contempla `consulta`, `propuesta` y `ejecucion`. La configuración inicial es propuesta. `auto_approves` exige ejecución, caso no crítico y tipo incluido en `auto_aprobar`, que aquí comienza vacío. El umbral masivo configurado es 20. La aceptación de coincidencias de la revisión directa tiene su propio flujo.
4. Al aplicar, se contrasta la huella con el estado vigente. Una propuesta obsoleta exige volver a revisar la evidencia. Una válida pasa por los servicios de revisión. La atribución distingue la persona que aprueba del revisor identificado como `IA · modelo`.
5. [Auditoría de acierto](../src/craix/agent/audit.py) compara a ciegas contra decisiones humanas individuales. Excluye etiquetas de IA, aprobaciones en bloque y propuestas que harían circular la evaluación. Ver [trazabilidad](trazabilidad.md).

**Dos sentidos de similitud.** `get_similar_records` en [AgentOps](../src/craix/agent/api.py) recibe etiqueta taxonómica y busca referencias verificadas del grupo. `POST /api/species/similar` consulta vecinos por embedding. Encontrar un registro del mismo género no demuestra parecido visual.

<a name="conducta"></a>

## 9. Comportamiento en video

```mermaid
flowchart TD
  A["Video y especies"] --> B{"Tipo de revisión"}
  B -->|Lote| C["Comprobar confirmación humana"]
  B -->|Individual| D["Comprobar verificación"]
  C --> E["Elegir cuadros y preparar evidencia"]
  D --> E
  E --> F{"Motor elegido"}
  F -->|Local| G["Qwen3.5 4B y llama.cpp"]
  F -->|Proveedor| H["Claude o ChatGPT"]
  F -->|Plan| I["Claude Code y revisores"]
  D -.-> J["Revisión detallada por INGA"]
  G --> K["Interpretar respuesta"]
  H --> K
  I --> K
  J --> L["Sugerencia por momentos"]
  K --> M["Tarjeta de comportamiento"]
  L --> M
  M --> N["Confirmar, corregir o eliminar"]
```

[Servicio](../src/craix/comportamiento/servicio.py) decide elegibilidad, opción, trabajo y progreso. El lote comprueba que todos los animales tengan especie aceptada o corregida y revisor sin prefijo de IA. La vía individual admite el estado verificado. [Análisis](../src/craix/comportamiento/analisis.py) selecciona cuadros, prepara imágenes, interpreta la respuesta y normaliza conductas. El resultado queda como sugerencia. Las fotos quedan fuera de este flujo.

El [motor local](../src/craix/comportamiento/motor.py) gestiona descarga de componentes, espacio en disco, memoria y ejecución de `llama-server` con modelo GGUF y proyector visual. Usa un puerto libre en `127.0.0.1`, clave de sesión y conexión sin proxy. Se cierra al terminar. La descarga inicial requiere conectividad. El análisis detallado por chat puede terminar en `propose_behavior`. Ver [guía de conducta](comportamiento.md).

<a name="ecologia"></a>

## 10. Del registro al indicador ecológico

```mermaid
flowchart TD
  A["Originales y estados"] --> M["Manifiesto MED"]
  B["Recortes y decisiones"] --> R["Recortes REC"]
  M --> O["Observaciones OBS por archivo y taxón"]
  R --> O
  U["Estaciones, despliegues y fallas"] --> E["Intervalos activos válidos"]
  U --> P["Política de independencia"]
  P --> I["Episodios por taxón y estación"]
  O --> I
  E --> T["Esfuerzo de cámara y de estación"]
  I --> K["Métricas y matrices"]
  T --> K
  O --> V["Actividad y contexto solar"]
  K --> X["Tablas, mapas, informes y exportaciones"]
  V --> X
```

| Unidad | Regla de construcción | Riesgo de interpretación |
| --- | --- | --- |
| Medio `MED-` | Cámara y archivo original, incluidos vacíos, pendientes e incidencias | Contar ROI como originales infla el volumen. |
| Recorte `REC-` | Archivo, recorrido y recorte | El identificador del recorrido pertenece al archivo. |
| Observación `OBS-` | Archivo y taxón con recortes verificados | En un video multiespecie, repartir el conteo total a cada taxón duplica individuos. |
| Episodio | Observaciones del mismo taxón y estación o despliegue, según política | Otra especie intercalada no cierra por sí sola el episodio. |
| Día-cámara | Suma de horas activas válidas de los despliegues dividida por 24 | Hay que descontar fallas confirmadas y limitar al intervalo evaluado. |
| Día-estación | Duración de la unión de intervalos activos por estación dividida por 24 | Las cámaras pareadas pueden cubrir las mismas horas. |

[Dataset](../src/craix/ecology/dataset.py) marca como verificados los estados `aceptado` y `corregido`. Para un análisis que exija verificación exclusivamente humana también importa quién confirmó. Ver [hallazgos de auditoría](auditoria-arquitectura.md).

<details>
<summary>Reproducir un informe y seguir las exportaciones</summary>

- Documentar campañas, estaciones, fechas, zona horaria, instalaciones, fallas, criterios de independencia y filtros. [Servicio](../src/craix/ecology/service.py) reúne [esfuerzo](../src/craix/ecology/effort.py), [episodios](../src/craix/ecology/episodes.py), [métricas](../src/craix/ecology/metrics.py) y [cálculo solar](../src/craix/ecology/solar.py).
- Registrar las fuentes taxonómicas y sus versiones. [taxa.py](../src/craix/ecology/taxa.py) y [catálogos](../src/craix/ecology/catalogs.py) permiten interpretar nombres y categorías. Una actualización de fuentes puede necesitar internet.
- Seguir [tablas](../src/craix/ecology/tablas.py), [exportación](../src/craix/ecology/export.py), [informe](../src/craix/ecology/report.py) y [plantilla SiB](plantilla_sib.md). Para archivos multimedia están [anotaciones](../src/craix/exports/annotate.py) y [Timelapse](../src/craix/exports/timelapse.py).
- [analytics](../src/craix/analytics) incluye estimación de ahorro y tiempo humano. [ecology](../src/craix/ecology) calcula los resultados biológicos. Los informes del agente tienen [su propia composición](../src/craix/agent/reports.py). Ver [metodología](analitica.md).

</details>

<a name="datos"></a>

## 11. Persistencia, concurrencia y recuperación

```mermaid
flowchart TB
  UI["Cambio solicitado"] --> LOCK["Comprobar escritor y versión"]
  LOCK --> J["Diario de la decisión"]
  J --> FS["Mover originales o recortes"]
  FS --> TX["Transacción de registros e identificador"]
  TX --> DB[("_craix_datos.db")]
  TX --> LOG["Completar trazabilidad"]
  LOG --> OK["Retirar diario"]
  DB -.-> COPY["Copia JSON diferida"]
  STOP["Reapertura con diario"] --> CH{"Operación en SQLite"}
  CH -->|Sí| LOG
  CH -->|No| R["Revertir cambios de archivos"]
  R --> OK
```

El diagrama representa decisiones cubiertas por [operaciones.py](../src/craix/storage/operaciones.py). Una transacción SQLite no abarca por sí sola archivos del sistema. El diario permite determinar qué hacer tras una interrupción.

| Alcance | Soporte | Papel |
| --- | --- | --- |
| Campaña | `_craix_datos.db` | SQLite. `registros` contiene posición, archivo y datos. `traslados` relaciona origen y destino. `ilegibles` conserva incidencias. `estado` guarda claves de control. |
| Campaña | `video_detections.json` | Copia diferida de intercambio y vía de importación para campañas anteriores o modificaciones externas. Puede estar retrasada respecto de SQLite. |
| Campaña | `_craix_operacion.jsonl`, `revision_humana.csv` | Diario temporal y traza de decisiones respectivamente. |
| Campaña | `_craix_agente/` | [Propuestas, bitácora, evidencia, señales y revisados](../src/craix/agent/store.py). Contiene material sensible y contexto de auditoría. |
| Analítica | `proyecto.json` | [Ficha y revisión](../src/craix/ecology/store.py). [cambios.py](../src/craix/ecology/cambios.py) compara campos al guardar. |
| Usuario | `.craix/lector/` | Memoria visual e historial de sugerencias. Pueden sobrevivir al reinicio de una campaña. |
| Instalación | `config/` y `models/` | Preferencias, catálogos y artefactos de inferencia. Revisar [rutas](../src/craix/paths.py) al cambiar entre entorno de desarrollo y distribución. |

<details>
<summary>Qué ocurre cuando dos personas editan o se corta la energía</summary>

- [escritor.py](../src/craix/storage/escritor.py) gestiona la exclusión local. [compartida.py](../src/craix/storage/compartida.py) añade avisos por equipo en `_craix_en_uso/`. En una carpeta sincronizada, la llegada del aviso depende del servicio de sincronización. Un aviso no equivale a una transacción distribuida.
- [detections_json.py](../src/craix/storage/detections_json.py) conserva la interfaz histórica de registros. `update` toma una transacción `BEGIN IMMEDIATE`. Los cambios largos pueden leer `versioned` y guardar con `expected`. Una versión desactualizada puede producir `Conflict`.
- Las vistas de revisión envían `seen`. Un cambio incompatible puede generar `Stale` y HTTP 409. Algunas rutas adaptan errores a 400. Si hay discrepancia, refrescar la evidencia antes de decidir otra vez.
- Ante una interrupción, `settle` consulta el identificador persistido. Si falta, revierte los pasos de archivos. Si existe, completa la traza usando el tamaño y contenido anotados. El orden es importante para recuperar filas incompletas.
- Ver [integridad](integridad.md), [pruebas de cortes](../tests/test_decisiones_cortadas.py), [concurrencia](../tests/test_concurrencia.py) y [carpetas compartidas](../tests/test_carpeta_compartida.py).

</details>

<a name="limites"></a>

## 12. Límites de confianza y salida de información

```mermaid
flowchart TB
  subgraph PC["Equipo del usuario"]
    U["Interfaz y servicios"] --> V["Detección y especies"]
    V --> DB[("Campaña y memoria")]
    U --> Q["Conducta local"]
    U --> A["Agente y cliente MCP"]
  end
  A -.->|Texto e imágenes según tarea| EXT["Proveedor remoto"]
  U -.->|Consulta o descarga| NET["Modelos y fuentes externas"]
  U -.->|Conducta remota| EXT
  DB -.->|Si la carpeta se sincroniza| SYNC["Almacenamiento compartido"]
```

| Decisión de despliegue | Qué comprobar antes de procesar datos sensibles |
| --- | --- |
| Procesar sin conexión | Disponibilidad de modelos, etiquetas, geocerca y dependencias. La adquisición de pesos y la actualización de fuentes son operaciones separadas. |
| Usar IA local | Confirmar el destino efectivo del proveedor, incluidos servidor Ollama y conexiones del cliente externo. Un puente MCP local puede pertenecer a un cliente conectado a la nube. |
| Usar proveedor remoto | Revisar adjuntos, cuadros, metadatos y mosaicos que necesita la tarea. El filtrado automático de personas o coordenadas no garantiza anonimización. |
| Conservar evidencia | Revisar permisos y retención de originales, ROI, bitácoras, informes y memoria entre campañas. La sincronización de la carpeta es independiente de crAIX. |
| Autorizar acciones | Distinguir autorización de carpeta, modo de operación, aprobación y aplicación. El host local restringe el destino de la solicitud. La atribución de la persona requiere confiar en el entorno local. |

<a name="ejemplo"></a>

## 13. Ejemplo trazable de punta a punta

Ejemplo ilustrativo sin datos de campo. Una cámara registra un video con dos animales visibles a la vez. Uno sale del encuadre y reaparece.

| Paso | Evidencia que buscar | Pregunta de auditoría |
| --- | --- | --- |
| 1. Procesar | Estado del trabajo, ubicación del original, marcas de tiempo | ¿Terminó la lectura o quedó una incidencia? |
| 2. Contar | Cajas, recorridos y máximo simultáneo | ¿Se confundió una reaparición con un tercer individuo? |
| 3. Revisar | ROI, cuadro original, versión y decisión | ¿Hay que retirar un duplicado antes de identificar? |
| 4. Identificar | Top 5, vistas efectivas, versión y país | ¿La sugerencia depende de una vista borrosa o del filtro geográfico? |
| 5. Consultar memoria | Distancia y procedencia del vecino | ¿Es una confirmación independiente? |
| 6. Consultar INGA | Mosaico, motivo, modelo y estado de propuesta | ¿Quién aceptó la decisión y sigue vigente la evidencia? |
| 7. Observar conducta | Cuadros seleccionados y sugerencia | ¿La persona confirmó la interpretación? |
| 8. Analizar | Medio, recortes, taxones, estación y episodio | Si los dos son del mismo taxón, hay una observación archivo–taxón. Si son de taxones diferentes, puede haber dos. |
| 9. Informar | Filtros, despliegues, esfuerzo y versión del informe | ¿Se puede reconstruir el denominador del indicador? |

<a name="mantenimiento"></a>

## 14. Cómo mantener esta documentación

Desde la raíz del repositorio con Python 3.10 a 3.12 y el entorno de desarrollo activo, ejecutar según corresponda.

```powershell
python scripts/generar_atlas.py
python scripts/generar_atlas.py --check
python -m pytest -q
git diff --check
```

El generador inspecciona el árbol sintáctico de Python y enumera archivos de interfaz y pruebas. No importa modelos ni abre campañas. Cubre decoradores literales `app` y `router`, métodos públicos de `AgentOps` y funciones con `@tool`. Revisar el extractor si aparecen otros mecanismos de registro.

El catálogo se regenera automáticamente al ejecutar el primer comando. Los diagramas y hallazgos se mantienen a mano. Al cambiar una frontera de proceso, un contrato o una decisión científica, actualizar el diagrama correspondiente, revisar los enlaces y previsualizar en GitHub.

[Volver al inicio del proyecto](../README.md) · [Consultar el inventario](catalogo-tecnico.md) · [Ver auditoría](auditoria-arquitectura.md)
