# Catálogo técnico de crAIX

[Volver al atlas](atlas.md)

Generado con `python scripts/generar_atlas.py`. Usa `--check` para detectar diferencias. Los enlaces apuntan al código de esta rama.

Inventario estático de declaraciones. Excluye rutas automáticas, montajes estáticos y registros dinámicos. La disponibilidad depende de la instalación y del modo. Las anotaciones MCP describen las herramientas. Los permisos se comprueban por separado.

- [Módulos Python (131)](#grupo-0)
- [Operaciones AgentOps (77)](#grupo-1)
- [Rutas de agent/api.py (17)](#grupo-2)
- [Rutas de api/server.py (132)](#grupo-3)
- [Rutas de chat/service.py (47)](#grupo-4)
- [Rutas de comportamiento/api.py (15)](#grupo-5)
- [Herramientas MCP (80)](#grupo-6)
- [Interfaz (32)](#grupo-7)
- [Pruebas (46)](#grupo-8)

<a name="grupo-0"></a>

## Módulos Python

<details>
<summary>Mostrar 131 entradas</summary>

Código | Referencia
--- | ---
[`__init__.py`](../src/craix/__init__.py) | crAIX: clasificacion de camaras trampa con IA (autor: Juan Diego Sanchez Cardona; area de Tecnologia, Mineros Aluvial S.A.S. BIC).
[`__main__.py`](../src/craix/__main__.py) | Punto de entrada: `python -m craix` levanta el servidor local y abre la interfaz en el navegador.
[`agent/__init__.py`](../src/craix/agent/__init__.py) | Capa para agentes de IA (opcional). Vive dentro del proceso de crAIX y usa sus mismos servicios, modelos y
[`agent/acciones.py`](../src/craix/agent/acciones.py) | Lo que la persona hace con los botones de crAIX, al alcance del agente.
[`agent/aids.py`](../src/craix/agent/aids.py) | Ayudas para identificar de cerca: fichas de rasgos (config/rasgos_confusos.yaml) y opciones cerradas (el top-5 y las especies que una persona
[`agent/api.py`](../src/craix/agent/api.py) | /api/agent/*: lo que puede hacer un agente (op/…) y lo que solo decide una persona (persona/…).
[`agent/audit.py`](../src/craix/agent/audit.py) | Auditoria: ¿cuanto acierta la IA? Una muestra de recortes que una persona ya identifico MIRANDOLOS se le muestra a la IA a ciegas, sin
[`agent/ayuda.py`](../src/craix/agent/ayuda.py) | Como se usa crAIX: la misma guia que ve la persona en «?» (api/static/ayuda.json y ayuda_articulos.md). El agente responde solo con lo que esta aqui;
[`agent/buscar.py`](../src/craix/agent/buscar.py) | Buscar una especie en todas las campañas autorizadas, solo con los datos guardados (find_species).
[`agent/campaign.py`](../src/craix/agent/campaign.py) | Trabajos de larga duracion pedidos por un agente. Corren en hilos de crAIX, no del cliente MCP: siguen aunque se
[`agent/cards.py`](../src/craix/agent/cards.py) | Lo que la persona ve de una propuesta: fotos y fiabilidad. Aparte de las herramientas: no gasta tokens del agente.
[`agent/evidence.py`](../src/craix/agent/evidence.py) | Evidencia visual para un agente: cuadros, mosaicos y recortes en JPEG, recuadros y MegaDetector a pedido.
[`agent/files.py`](../src/craix/agent/files.py) | Archivos que el agente puede traer y modificar: resultados que genero crAIX y lo que la persona adjunto.
[`agent/historia.py`](../src/craix/agent/historia.py) | Linea de tiempo de la campaña: que se hizo, quien lo aprobo, sobre que archivos y que se deshizo.
[`agent/mapa.py`](../src/craix/agent/mapa.py) | Mapa de las camaras como imagen, para los reportes. Fondo de los mismos mapas abiertos de Analitica; sin conexion, fondo neutro.
[`agent/mosaics.py`](../src/craix/agent/mosaics.py) | Revision austera: ver mucho con pocas imagenes.
[`agent/plantilla.py`](../src/craix/agent/plantilla.py) | Plantilla de informe de crAIX: un solo diseño para pagina web interactiva, PDF, Word, imagen y Excel.
[`agent/policy.py`](../src/craix/agent/policy.py) | Permisos del agente: modo de autonomia, carpetas autorizadas y que decisiones exigen siempre a una persona.
[`agent/proposals.py`](../src/craix/agent/proposals.py) | Propuestas de correccion del agente: se crean con su evidencia, las aprueba una persona (o una politica configurada)
[`agent/reports.py`](../src/craix/agent/reports.py) | Consultas sobre los datos de la campaña y documentos a la medida (Excel, Word, PDF, pagina web o CSV).
[`agent/stats.py`](../src/craix/agent/stats.py) | Estadisticas y graficas para el agente. Reutiliza impact, summary y la Analitica; nunca devuelve coordenadas.
[`agent/store.py`](../src/craix/agent/store.py) | Persistencia del agente dentro de la carpeta madre, en _craix_agente/ (nunca dentro de una camara):
[`agent/triage.py`](../src/craix/agent/triage.py) | Que revisar primero. Todo sale de reglas sobre lo ya guardado: sin modelos y sin gastar tokens.
[`agent/viewer.py`](../src/craix/agent/viewer.py) | Documentos convertidos a pagina para leerlos dentro de crAIX: Excel, CSV, Word, texto y paginas web. El PDF lo muestra el navegador.
[`analytics/__init__.py`](../src/craix/analytics/__init__.py) | Analitica de crAIX: ahorro estimado de trabajo humano (linea base, tiempo humano y reportes).
[`analytics/baseline.py`](../src/craix/analytics/baseline.py) | Linea base manual configurable: cuanto tardaria una persona en hacer A MANO el mismo trabajo que crAIX deja
[`analytics/human_time.py`](../src/craix/analytics/human_time.py) | Tiempo humano dedicado a una carpeta (horas-persona), separado del procesamiento automatico.
[`analytics/quick.py`](../src/craix/analytics/quick.py) | Ahorro de tiempo con crAIX, sin nada que llenar: una persona trabajando a mano frente a la misma persona con crAIX.
[`analytics/references.py`](../src/craix/analytics/references.py) | Soporte bibliografico de la metrica de ahorro de trabajo humano.
[`analytics/report.py`](../src/craix/analytics/report.py) | Reporte del ahorro de trabajo humano: instantanea (JSON) y libro de Excel descargable.
[`analytics/savings.py`](../src/craix/analytics/savings.py) | Ahorro estimado de trabajo humano.
[`api/__init__.py`](../src/craix/api/__init__.py) | 
[`api/folder_picker.py`](../src/craix/api/folder_picker.py) | Dialogo nativo para elegir la carpeta madre (corre en el mismo equipo que el servidor local).
[`api/server.py`](../src/craix/api/server.py) | API local (FastAPI) que sirve la interfaz y controla la Etapa 1.
[`chat/__init__.py`](../src/craix/chat/__init__.py) | Chat con IA dentro de crAIX (opcional; ver docs/chat.md).
[`chat/carpeta.py`](../src/craix/chat/carpeta.py) | «Quiero procesar esta campaña C:\...»: la direccion que la persona escribe en el chat se abre como carpeta madre antes de que
[`chat/chatgpt.py`](../src/craix/chat/chatgpt.py) | ChatGPT con el plan de la persona, por la via oficial «Sign in with ChatGPT» para aplicaciones locales
[`chat/claude_app.py`](../src/craix/chat/claude_app.py) | La app de Claude (escritorio) conectada a crAIX: la persona conversa en la app oficial con su propio plan y crAIX muestra en
[`chat/claude_cli.py`](../src/craix/chat/claude_cli.py) | Claude Code instalado en este equipo: estado de la sesion y servidores MCP, siempre con sus comandos oficiales.
[`chat/conexiones.py`](../src/craix/chat/conexiones.py) | Conectar crAIX con las IA de escritorio de este equipo sin que la persona escriba comandos: se agrega el servidor de crAIX a la lista
[`chat/consumo.py`](../src/craix/chat/consumo.py) | Cuantos tokens gasta cada modelo, por dia, en este equipo (~/.craix/consumo.json). Son las cifras que devuelve el proveedor en cada
[`chat/direct.py`](../src/craix/chat/direct.py) | Revision directa: el recorrido fijo del biologo, sin conversacion.
[`chat/history.py`](../src/craix/chat/history.py) | Conversaciones guardadas en este equipo (~/.craix/chats), una carpeta por conversacion:
[`chat/keys.py`](../src/craix/chat/keys.py) | Claves de API. Se guardan en el Administrador de credenciales de Windows (cifradas para el usuario de Windows), nunca en
[`chat/monitor.py`](../src/craix/chat/monitor.py) | Uso del equipo y avance de los trabajos, leidos en este equipo. No consulta a ninguna IA.
[`chat/providers.py`](../src/craix/chat/providers.py) | Adaptadores de IA. Cada uno guarda la conversacion en el formato de su proveedor y sabe tres cosas: agregar lo que dice la
[`chat/revisor.py`](../src/craix/chat/revisor.py) | Revisar sin llenar la conversacion, con Claude Code.
[`chat/service.py`](../src/craix/chat/service.py) | Chat integrado: el turno corre en un hilo propio y deja eventos numerados. La pagina los lee por SSE, asi que se puede
[`chat/sessions.py`](../src/craix/chat/sessions.py) | Historial de las conversaciones con Claude Code (la terminal integrada).
[`chat/terminal.py`](../src/craix/chat/terminal.py) | Terminal integrada: ejecuta el Claude Code oficial, sin modificar, en una consola real de Windows (ConPTY).
[`chat/tools.py`](../src/craix/chat/tools.py) | Herramientas del chat: las mismas del servidor MCP (mcp_server/server.py), ejecutadas dentro de crAIX. Asi las reglas,
[`chat/transcript.py`](../src/craix/chat/transcript.py) | La conversacion de Claude Code, dibujada como la del chat.
[`chat/voz.py`](../src/craix/chat/voz.py) | Dictado del chat: la voz se pasa a texto en este equipo con Whisper (faster-whisper). El audio llega en memoria, no se guarda y no sale
[`compilacion.py`](../src/craix/compilacion.py) | Que crAIX es este: version, codigo del que salio, fecha y modelos. Sirve para saber que tiene instalado quien reporta un problema.
[`comportamiento/__init__.py`](../src/craix/comportamiento/__init__.py) | Analisis de comportamiento sobre videos con la especie ya confirmada. Todo queda como sugerencia hasta que una persona lo confirme.
[`comportamiento/__main__.py`](../src/craix/comportamiento/__main__.py) | Deja listo el modelo local de comportamiento: python -m craix.comportamiento. Lo usa instalar.bat; si se corta, la proxima vez sigue donde iba.
[`comportamiento/analisis.py`](../src/craix/comportamiento/analisis.py) | Que se le pregunta a la IA de cada video y como se junta con lo que crAIX ya sabe.
[`comportamiento/api.py`](../src/craix/comportamiento/api.py) | Rutas de «Analizar comportamiento» (pestaña Resumen). Solo las usa la pagina de crAIX: unas gastan dinero y otra descarga 3,4 GB.
[`comportamiento/motor.py`](../src/craix/comportamiento/motor.py) | Motor local para mirar videos: Qwen3.5 4B servido por llama.cpp (Vulkan: NVIDIA, AMD o Intel), sin instalar nada mas.
[`comportamiento/nombres.py`](../src/craix/comportamiento/nombres.py) | Como se nombra al animal en la descripcion, en cada idioma, y hacia que lado va.
[`comportamiento/servicio.py`](../src/craix/comportamiento/servicio.py) | Recorre los videos con especie confirmada y guarda una sugerencia de comportamiento por video, en este equipo o con la IA que la persona elija.
[`config.py`](../src/craix/config.py) | Carga de la configuracion desde config/settings.yaml (sin variables de entorno).
[`detection/__init__.py`](../src/craix/detection/__init__.py) | 
[`detection/drawing.py`](../src/craix/detection/drawing.py) | Dibujo de cajas y preparacion del frame para la vista en vivo de la interfaz.
[`detection/megadetector.py`](../src/craix/detection/megadetector.py) | Envoltorio de MegaDetector: carga unica del modelo e inferencia por frame/imagen.
[`detection/tracking.py`](../src/craix/detection/tracking.py) | Seguimiento de animales entre cuadros y conteo de individuos.
[`detection/video_analyzer.py`](../src/craix/detection/video_analyzer.py) | Analisis de un video con MegaDetector.
[`diagnostico.py`](../src/craix/diagnostico.py) | ¿Funciona todo en este equipo? Lo usan crAIX.exe --verificar (empaquetar.bat lo corre antes de entregar) y la ventana «Estado del sistema».
[`ecology/__init__.py`](../src/craix/ecology/__init__.py) | Modulo de Analitica de crAIX: entidades de muestreo, esfuerzo, episodios independientes, metricas ecologicas,
[`ecology/cambios.py`](../src/craix/ecology/cambios.py) | Formularios de Analitica que mostraban algo que otra persona ya cambio.
[`ecology/catalogs.py`](../src/craix/ecology/catalogs.py) | Catalogos para que los datos de la campaña sean estandar (se eligen de una lista, no se escriben a mano):
[`ecology/dataset.py`](../src/craix/ecology/dataset.py) | Datos de la Analitica, de lo crudo a lo agregado, sin perder la procedencia:
[`ecology/effort.py`](../src/craix/ecology/effort.py) | Esfuerzo de muestreo y ocasiones de ocupacion.
[`ecology/episodes.py`](../src/craix/ecology/episodes.py) | Episodios independientes (registros independientes) por estacion y taxon.
[`ecology/export.py`](../src/craix/ecology/export.py) | Exportacion de datos: SiB Colombia (plantillas Darwin Core), Darwin Core Archive y Camtrap DP.
[`ecology/geo.py`](../src/craix/ecology/geo.py) | Georreferenciacion de estaciones.
[`ecology/metrics.py`](../src/craix/ecology/metrics.py) | Metricas de la Analitica. Cada resultado trae su unidad, su n, el universo que cuenta y los IDs de los registros
[`ecology/registry.py`](../src/craix/ecology/registry.py) | Registro de campañas de crAIX (config/campanas.json).
[`ecology/report.py`](../src/craix/ecology/report.py) | Reporte imprimible (HTML) de la Analitica. Todo texto sale de reglas sobre cifras calculadas; no se redactan
[`ecology/service.py`](../src/craix/ecology/service.py) | Servicio de la Analitica: arma el conjunto de datos de una carpeta madre (con cache), calcula metricas, sirve el
[`ecology/solar.py`](../src/craix/ecology/solar.py) | Altura del sol para clasificar la actividad en diurna, crepuscular o nocturna.
[`ecology/store.py`](../src/craix/ecology/store.py) | Ficha del proyecto de muestreo: proyecto, campañas, estaciones, equipos, despliegues, fallas, georreferencias y
[`ecology/tablas.py`](../src/craix/ecology/tablas.py) | Tablas listas para analizar en R o Excel: registros con su evento independiente, esfuerzo, IAR, matriz de deteccion y curva de especies.
[`ecology/taxa.py`](../src/craix/ecology/taxa.py) | Taxonomia y conservacion, en tres operaciones separadas:
[`ecology/timeutil.py`](../src/craix/ecology/timeutil.py) | Fechas y zonas horarias de la Analitica. La zona es la del despliegue/proyecto, nunca la del computador.
[`estilo.py`](../src/craix/estilo.py) | Como se ven los informes de la organizacion: su logo, sus colores y un estilo (con su marca o cientifico). crAIX solo firma al pie.
[`exports/__init__.py`](../src/craix/exports/__init__.py) | Exportaciones para otros programas (Timelapse) y descarga de fotos y videos con recuadros.
[`exports/annotate.py`](../src/craix/exports/annotate.py) | Fotos y videos para descargar, con o sin los recuadros de cada animal y con o sin el nombre de la especie.
[`exports/timelapse.py`](../src/craix/exports/timelapse.py) | Archivo de reconocimiento para Timelapse (Recognitions › Import recognition data).
[`idioma.py`](../src/craix/idioma.py) | Idioma de crAIX: pantalla, ayuda e informes.
[`lector/__init__.py`](../src/craix/lector/__init__.py) | Lector local (docs/lector.md): por ahora solo reune con que aprender; no cambia ninguna prediccion.
[`lector/__main__.py`](../src/craix/lector/__main__.py) | python -m craix.lector                       cuanto se ha reunido para el lector local
[`lector/memoria.py`](../src/craix/lector/memoria.py) | Memoria del lector local: por cada recorte, el embedding de SpeciesNet y la especie que confirmo una persona.
[`lector/parecidos.py`](../src/craix/lector/parecidos.py) | «Se parece a…»: los recortes que una persona ya confirmo y mas se parecen a uno nuevo.
[`logging_setup.py`](../src/craix/logging_setup.py) | Configuracion de logs: consola + archivo por ejecucion + buffer para la interfaz.
[`mcp_server/__init__.py`](../src/craix/mcp_server/__init__.py) | Servidor MCP de crAIX: cliente liviano (sin torch) de /api/agent. Ver docs/mcp.md.
[`mcp_server/__main__.py`](../src/craix/mcp_server/__main__.py) | python -m craix.mcp_server                                  servidor MCP por stdio (lo abre el cliente, p. ej. Claude Code)
[`mcp_server/client.py`](../src/craix/mcp_server/client.py) | Conexion con el proceso de crAIX. Si esta cerrado, lo abre desligado de esta consola.
[`mcp_server/server.py`](../src/craix/mcp_server/server.py) | Herramientas MCP de crAIX (FastMCP, transporte stdio). Cada una llama a una operacion de /api/agent: aqui no hay logica
[`modelos.py`](../src/craix/modelos.py) | Huellas de los modelos que usa crAIX. Un .pt puede ejecutar codigo al abrirse: antes de cargarlo se comprueba que sea el publicado.
[`organizacion.py`](../src/craix/organizacion.py) | Logo de la organizacion que usa este equipo: se sube en la configuracion y reemplaza al de la cabecera. Queda en config/, nunca en la campaña.
[`paths.py`](../src/craix/paths.py) | Resolucion de rutas del proyecto, tanto en desarrollo como empaquetado con PyInstaller.
[`pipeline/__init__.py`](../src/craix/pipeline/__init__.py) | 
[`pipeline/jobs.py`](../src/craix/pipeline/jobs.py) | Ejecuta un trabajo de la Etapa 1 en segundo plano (uno a la vez) y guarda el modelo en memoria.
[`pipeline/rendimiento.py`](../src/craix/pipeline/rendimiento.py) | Cuanto tarda cada parte del procesamiento y que tan fluida va la vista en vivo. Medir no frena: es anotar un numero por cuadro.
[`pipeline/resources.py`](../src/craix/pipeline/resources.py) | Registro opcional de CPU, RAM, GPU y VRAM durante el procesamiento.
[`pipeline/stage1.py`](../src/craix/pipeline/stage1.py) | Etapa 1: deteccion y separacion.
[`pipeline/stage3.py`](../src/craix/pipeline/stage3.py) | Etapa 3: identificacion de especies con SpeciesNet.
[`pipeline/state.py`](../src/craix/pipeline/state.py) | Estado observable de un trabajo: lo que la interfaz consulta para mostrar el progreso.
[`pipeline/tracks.py`](../src/craix/pipeline/tracks.py) | Recorrido detallado de cada animal para el resumen (Etapa 4).
[`review/__init__.py`](../src/craix/review/__init__.py) | 
[`review/impact.py`](../src/craix/review/impact.py) | Impacto de la IA: cuanto acerto la maquina y cuanto hubo que corregir en cada fase.
[`review/service.py`](../src/craix/review/service.py) | Revision humana (human in the loop) de la Etapa 1.
[`review/species_review.py`](../src/craix/review/species_review.py) | Verificacion humana de la especie (Etapa 3).
[`review/trace.py`](../src/craix/review/trace.py) | Trazabilidad de la revision humana: un CSV que solo crece. Lo escribe el diario de operaciones (storage/operaciones.py).
[`species/__init__.py`](../src/craix/species/__init__.py) | Etapa 3: identificacion de especies con SpeciesNet.
[`species/classifier.py`](../src/craix/species/classifier.py) | Clasificador de especies SpeciesNet (modelo "always_crop") sobre los recortes de la Etapa 1.
[`species/taxonomy.py`](../src/craix/species/taxonomy.py) | Taxonomia, geocerca y busqueda de especies para la Etapa 3 (SpeciesNet).
[`species/vistas.py`](../src/craix/species/vistas.py) | Varias miradas de cada animal para SpeciesNet: el recorte de siempre y, ademas, el animal ajustado a su recuadro en varios momentos del video.
[`splash.py`](../src/craix/splash.py) | Ventana de inicio: el ave de crAIX gira mientras el programa carga y se cierra cuando la pagina ya se ve.
[`storage/__init__.py`](../src/craix/storage/__init__.py) | 
[`storage/compartida.py`](../src/craix/storage/compartida.py) | Dos computadores sobre la misma carpeta (OneDrive, Google Drive, servidor o NAS).
[`storage/detections_json.py`](../src/craix/storage/detections_json.py) | Registros de una campaña: lo que MegaDetector encontro, los recortes, las especies y las correcciones.
[`storage/escritor.py`](../src/craix/storage/escritor.py) | Un solo crAIX edita cada campaña en este equipo.
[`storage/folders.py`](../src/craix/storage/folders.py) | Manejo de la carpeta madre, las carpetas por camara y el movimiento de archivos.
[`storage/importacion.py`](../src/craix/storage/importacion.py) | Que se puede aceptar de un video_detections.json que cambio otro programa.
[`storage/metadata.py`](../src/craix/storage/metadata.py) | Lectura de la fecha/hora de captura de videos e imagenes.
[`storage/operaciones.py`](../src/craix/storage/operaciones.py) | Diario de una decision: lo que mueve archivos, cambia registros y se anota en la trazabilidad queda completo o no queda.
[`storage/roi.py`](../src/craix/storage/roi.py) | Recorte y guardado de la region de interes (ROI) del animal.
[`storage/rutas.py`](../src/craix/storage/rutas.py) | Rutas de una campaña sin preguntarle al disco por cada archivo.
[`storage/tables.py`](../src/craix/storage/tables.py) | Tablas de registro de crAIX para ver en pantalla y descargar como Excel (.xlsx) o CSV.

</details>

<a name="grupo-1"></a>

## Operaciones AgentOps

<details>
<summary>Mostrar 77 entradas</summary>

Código | Referencia
--- | ---
[`analyze_local_file`](../src/craix/agent/api.py#L833) | MegaDetector y SpeciesNet sobre un adjunto de la persona. Devuelve texto: el archivo no sale del equipo.
[`answer_audit`](../src/craix/agent/api.py#L742) | 
[`apply_review_batch`](../src/craix/agent/api.py#L656) | 
[`audit_status`](../src/craix/agent/api.py#L746) | 
[`cancel_processing`](../src/craix/agent/api.py#L331) | 
[`classify_animal_crop`](../src/craix/agent/api.py#L624) | 
[`compare_campaigns`](../src/craix/agent/api.py#L843) | 
[`create_document`](../src/craix/agent/api.py#L825) | 
[`create_report`](../src/craix/agent/api.py#L829) | 
[`detect_animals_in_frame`](../src/craix/agent/api.py#L522) | 
[`edit_generated_file`](../src/craix/agent/api.py#L798) | 
[`export_results`](../src/craix/agent/api.py#L706) | 
[`find_species`](../src/craix/agent/api.py#L840) | 
[`generate_campaign_report`](../src/craix/agent/api.py#L376) | 
[`generate_chart`](../src/craix/agent/api.py#L684) | 
[`get_animal_crop`](../src/craix/agent/api.py#L458) | 
[`get_app_help`](../src/craix/agent/api.py#L777) | 
[`get_behavior_results`](../src/craix/agent/api.py#L809) | 
[`get_behavior_videos`](../src/craix/agent/api.py#L812) | 
[`get_detection_results`](../src/craix/agent/api.py#L395) | 
[`get_job_status`](../src/craix/agent/api.py#L322) | 
[`get_pending_files`](../src/craix/agent/api.py#L263) | 
[`get_pipeline_status`](../src/craix/agent/api.py#L269) | 
[`get_processing_configuration`](../src/craix/agent/api.py#L281) | 
[`get_processing_errors`](../src/craix/agent/api.py#L341) | 
[`get_review_candidates`](../src/craix/agent/api.py#L494) | 
[`get_review_history`](../src/craix/agent/api.py#L670) | 
[`get_review_index`](../src/craix/agent/api.py#L731) | 
[`get_review_mosaic`](../src/craix/agent/api.py#L714) | 
[`get_review_proposal`](../src/craix/agent/api.py#L653) | 
[`get_similar_records`](../src/craix/agent/api.py#L503) | Recortes ya verificados por una persona con la misma especie (o dentro del mismo grupo).
[`get_species_predictions`](../src/craix/agent/api.py#L478) | 
[`get_statistics`](../src/craix/agent/api.py#L681) | 
[`get_traceability`](../src/craix/agent/api.py#L674) | La misma linea de tiempo que ve la persona en Trazabilidad (historia.py).
[`get_video_contact_sheet`](../src/craix/agent/api.py#L453) | 
[`list_app_actions`](../src/craix/agent/api.py#L780) | 
[`list_cameras`](../src/craix/agent/api.py#L260) | 
[`list_generated_files`](../src/craix/agent/api.py#L791) | 
[`list_processed_files`](../src/craix/agent/api.py#L383) | 
[`list_review_proposals`](../src/craix/agent/api.py#L645) | 
[`mark_reviewed`](../src/craix/agent/api.py#L633) | El agente los miro y no encontro nada que corregir. No es una aprobacion.
[`open_project`](../src/craix/agent/api.py#L242) | 
[`pause_processing`](../src/craix/agent/api.py#L327) | 
[`plan_review`](../src/craix/agent/api.py#L711) | 
[`preview_bounding_box`](../src/craix/agent/api.py#L552) | 
[`propose_behavior`](../src/craix/agent/api.py#L821) | 
[`propose_crop_replacement`](../src/craix/agent/api.py#L594) | 
[`propose_detection_approval`](../src/craix/agent/api.py#L613) | 
[`propose_detection_correction`](../src/craix/agent/api.py#L610) | 
[`propose_duplicate_removal`](../src/craix/agent/api.py#L604) | 
[`propose_individual_count`](../src/craix/agent/api.py#L607) | 
[`propose_missing_individual`](../src/craix/agent/api.py#L582) | 
[`propose_new_species`](../src/craix/agent/api.py#L765) | 
[`propose_rule_acceptance`](../src/craix/agent/api.py#L749) | 
[`propose_species_acceptance`](../src/craix/agent/api.py#L621) | 
[`propose_species_batch`](../src/craix/agent/api.py#L752) | 
[`propose_species_correction`](../src/craix/agent/api.py#L616) | 
[`query_campaign_data`](../src/craix/agent/api.py#L804) | 
[`read_generated_file`](../src/craix/agent/api.py#L794) | 
[`reject_review_proposal`](../src/craix/agent/api.py#L660) | 
[`rerun_detection`](../src/craix/agent/api.py#L540) | Todo el archivo con umbral bajo; compara con lo registrado. Se guarda como señal, no cambia el registro.
[`resolve_review_mosaic`](../src/craix/agent/api.py#L718) | `siguiente`: la respuesta trae de una vez el mosaico que sigue. Cada viaje a la IA reenvia todo el contexto.
[`resume_processing`](../src/craix/agent/api.py#L335) | 
[`retry_failed_files`](../src/craix/agent/api.py#L353) | 
[`run_app_action`](../src/craix/agent/api.py#L783) | 
[`save_behavior`](../src/craix/agent/api.py#L817) | 
[`search_species_taxonomy`](../src/craix/agent/api.py#L490) | 
[`set_camera_locations`](../src/craix/agent/api.py#L787) | 
[`set_campaign_zone`](../src/craix/agent/api.py#L627) | La zona que dijo la persona. Es una pista para identificar: no cambia ningun resultado.
[`start_audit`](../src/craix/agent/api.py#L735) | 
[`start_campaign_processing`](../src/craix/agent/api.py#L313) | 
[`start_detection`](../src/craix/agent/api.py#L300) | 
[`start_recheck`](../src/craix/agent/api.py#L303) | 
[`start_species_classification`](../src/craix/agent/api.py#L310) | 
[`undo_review_decision`](../src/craix/agent/api.py#L665) | 
[`validate_stage_completion`](../src/craix/agent/api.py#L360) | 
[`view_media`](../src/craix/agent/api.py#L430) | 

</details>

<a name="grupo-2"></a>

## Rutas de agent/api.py

<details>
<summary>Mostrar 17 entradas</summary>

Código | Referencia
--- | ---
[`GET /agente`](../src/craix/agent/api.py#L1166) | `page`
[`GET /api/agent/archivo/ver`](../src/craix/agent/api.py#L1050) | `preview`
[`GET /api/agent/archivo`](../src/craix/agent/api.py#L1041) | `generated`
[`GET /api/agent/bandeja`](../src/craix/agent/api.py#L1128) | `tray`
[`GET /api/agent/especies`](../src/craix/agent/api.py#L1078) | `species_for`
[`GET /api/agent/evidencia`](../src/craix/agent/api.py#L1156) | `evidence`
[`GET /api/agent/pendientes`](../src/craix/agent/api.py#L1062) | `pending`
[`GET /api/agent/ping`](../src/craix/agent/api.py#L951) | `ping`
[`GET /api/agent/rechazados`](../src/craix/agent/api.py#L1120) | `rejected`
[`GET /api/agent/siguiente`](../src/craix/agent/api.py#L1070) | `next_step`
[`GET /api/agent/tarjeta`](../src/craix/agent/api.py#L1141) | `one_card`
[`GET /api/agent/trazabilidad/hecho`](../src/craix/agent/api.py#L1100) | `timeline_event`
[`GET /api/agent/trazabilidad/mini`](../src/craix/agent/api.py#L1108) | `timeline_thumb`
[`GET /api/agent/trazabilidad`](../src/craix/agent/api.py#L1090) | `timeline`
[`GET /api/agent/ultima`](../src/craix/agent/api.py#L1150) | `last`
[`POST /api/agent/op/{name}`](../src/craix/agent/api.py#L957) | `op`
[`POST /api/agent/persona/{action}`](../src/craix/agent/api.py#L970) | `human`

</details>

<a name="grupo-3"></a>

## Rutas de api/server.py

<details>
<summary>Mostrar 132 entradas</summary>

Código | Referencia
--- | ---
[`GET /`](../src/craix/api/server.py#L372) | `index`
[`GET /api/actividad`](../src/craix/api/server.py#L396) | `activity`
[`GET /api/analytics/baseline`](../src/craix/api/server.py#L1002) | `analytics_baseline`
[`GET /api/analytics/report/download`](../src/craix/api/server.py#L1061) | `analytics_report_download`
[`GET /api/analytics/reports`](../src/craix/api/server.py#L1057) | `analytics_reports`
[`GET /api/eco/campaigns`](../src/craix/api/server.py#L1340) | `eco_campaigns`
[`GET /api/eco/file`](../src/craix/api/server.py#L1640) | `eco_file`
[`GET /api/eco/georef/template`](../src/craix/api/server.py#L1410) | `eco_georef_template`
[`GET /api/eco/locations/template`](../src/craix/api/server.py#L1379) | `eco_locations_template`
[`GET /api/eco/media/boxes`](../src/craix/api/server.py#L1447) | `eco_media_boxes`
[`GET /api/eco/media`](../src/craix/api/server.py#L1433) | `eco_media`
[`GET /api/heartbeat`](../src/craix/api/server.py#L419) | `heartbeat`
[`GET /api/idioma.js`](../src/craix/api/server.py#L355) | `language_script`
[`GET /api/idioma`](../src/craix/api/server.py#L359) | `language`
[`GET /api/in-use`](../src/craix/api/server.py#L424) | `in_use`
[`GET /api/info`](../src/craix/api/server.py#L444) | `info`
[`GET /api/informe/plantilla`](../src/craix/api/server.py#L839) | `report_style`
[`GET /api/jobs/current/frame`](../src/craix/api/server.py#L551) | `last_frame`
[`GET /api/jobs/current/stream`](../src/craix/api/server.py#L563) | `stream`
[`GET /api/jobs/current`](../src/craix/api/server.py#L540) | `current`
[`GET /api/media/download`](../src/craix/api/server.py#L1570) | `media_download`
[`GET /api/media/zip/status`](../src/craix/api/server.py#L1626) | `media_zip_status`
[`GET /api/organizacion/logo.png`](../src/craix/api/server.py#L820) | `org_logo`
[`GET /api/organizacion`](../src/craix/api/server.py#L815) | `org`
[`GET /api/ping`](../src/craix/api/server.py#L409) | `ping`
[`GET /api/review/file`](../src/craix/api/server.py#L720) | `review_file`
[`GET /api/review/tracks`](../src/craix/api/server.py#L1070) | `review_tracks`
[`GET /api/roi`](../src/craix/api/server.py#L596) | `roi`
[`GET /api/species/config`](../src/craix/api/server.py#L733) | `species_config`
[`GET /api/species/dictionary`](../src/craix/api/server.py#L1211) | `species_dictionary`
[`GET /api/species/job`](../src/craix/api/server.py#L780) | `species_job`
[`GET /api/species/ranks`](../src/craix/api/server.py#L1215) | `species_ranks`
[`GET /api/species/search`](../src/craix/api/server.py#L1204) | `species_search`
[`GET /api/species/similar/foto`](../src/craix/api/server.py#L1134) | `species_similar_photo`
[`GET /api/state`](../src/craix/api/server.py#L391) | `state`
[`GET /api/table/download`](../src/craix/api/server.py#L708) | `table_download`
[`GET /api/table`](../src/craix/api/server.py#L699) | `table`
[`GET /api/time`](../src/craix/api/server.py#L962) | `time_get`
[`GET /api/tracks/status`](../src/craix/api/server.py#L811) | `tracks_status`
[`POST /api/analytics/baseline/standard`](../src/craix/api/server.py#L996) | `analytics_baseline_standard`
[`POST /api/analytics/baseline`](../src/craix/api/server.py#L1006) | `analytics_baseline_save`
[`POST /api/analytics/calibrate`](../src/craix/api/server.py#L1027) | `analytics_calibrate`
[`POST /api/analytics/measurement/delete`](../src/craix/api/server.py#L1022) | `analytics_measurement_delete`
[`POST /api/analytics/measurement`](../src/craix/api/server.py#L1014) | `analytics_measurement`
[`POST /api/analytics/quick`](../src/craix/api/server.py#L1077) | `analytics_quick`
[`POST /api/analytics/report`](../src/craix/api/server.py#L1052) | `analytics_report`
[`POST /api/analytics/savings`](../src/craix/api/server.py#L1047) | `analytics_savings`
[`POST /api/archivos/buscar`](../src/craix/api/server.py#L463) | `find_file`
[`POST /api/avisos/cerrar`](../src/craix/api/server.py#L517) | `close_notices`
[`POST /api/browse`](../src/craix/api/server.py#L490) | `browse`
[`POST /api/diagnostico`](../src/craix/api/server.py#L469) | `diagnose`
[`POST /api/eco/analyze`](../src/craix/api/server.py#L1276) | `eco_analyze`
[`POST /api/eco/campaign`](../src/craix/api/server.py#L1335) | `eco_campaign`
[`POST /api/eco/campaigns/remove`](../src/craix/api/server.py#L1345) | `eco_campaigns_remove`
[`POST /api/eco/catalogs/add`](../src/craix/api/server.py#L1356) | `eco_catalogs_add`
[`POST /api/eco/catalogs`](../src/craix/api/server.py#L1350) | `eco_catalogs`
[`POST /api/eco/clock`](../src/craix/api/server.py#L1292) | `eco_clock`
[`POST /api/eco/entity/delete`](../src/craix/api/server.py#L1302) | `eco_entity_delete`
[`POST /api/eco/entity`](../src/craix/api/server.py#L1288) | `eco_entity`
[`POST /api/eco/export/preview`](../src/craix/api/server.py#L1405) | `eco_export_preview`
[`POST /api/eco/export`](../src/craix/api/server.py#L1505) | `eco_export_run`
[`POST /api/eco/georef/import`](../src/craix/api/server.py#L1322) | `eco_georef_import`
[`POST /api/eco/georef/resolve`](../src/craix/api/server.py#L1318) | `eco_georef_resolve`
[`POST /api/eco/georef`](../src/craix/api/server.py#L1314) | `eco_georef`
[`POST /api/eco/gps-scan`](../src/craix/api/server.py#L1416) | `eco_gps`
[`POST /api/eco/history`](../src/craix/api/server.py#L1514) | `eco_history`
[`POST /api/eco/location`](../src/craix/api/server.py#L1429) | `eco_location`
[`POST /api/eco/locations/parse`](../src/craix/api/server.py#L1390) | `eco_locations_parse`
[`POST /api/eco/locations/preview`](../src/craix/api/server.py#L1368) | `eco_locations_preview`
[`POST /api/eco/locations/project`](../src/craix/api/server.py#L1374) | `eco_locations_project`
[`POST /api/eco/locations/save`](../src/craix/api/server.py#L1395) | `eco_locations_save`
[`POST /api/eco/map/detections`](../src/craix/api/server.py#L1424) | `eco_map_detections`
[`POST /api/eco/map`](../src/craix/api/server.py#L1420) | `eco_map`
[`POST /api/eco/move`](../src/craix/api/server.py#L1400) | `eco_move`
[`POST /api/eco/municipality`](../src/craix/api/server.py#L1361) | `eco_municipality`
[`POST /api/eco/place`](../src/craix/api/server.py#L1330) | `eco_place`
[`POST /api/eco/policy`](../src/craix/api/server.py#L1306) | `eco_policy`
[`POST /api/eco/project`](../src/craix/api/server.py#L1284) | `eco_project`
[`POST /api/eco/records`](../src/craix/api/server.py#L1280) | `eco_records`
[`POST /api/eco/report`](../src/craix/api/server.py#L1510) | `eco_report`
[`POST /api/eco/reports`](../src/craix/api/server.py#L1518) | `eco_reports`
[`POST /api/eco/restore`](../src/craix/api/server.py#L1310) | `eco_restore`
[`POST /api/eco/sources/mads`](../src/craix/api/server.py#L1482) | `eco_mads`
[`POST /api/eco/sources/refresh`](../src/craix/api/server.py#L1474) | `eco_sources`
[`POST /api/eco/sources/status`](../src/craix/api/server.py#L1478) | `eco_sources_status`
[`POST /api/eco/tables`](../src/craix/api/server.py#L1298) | `eco_tables`
[`POST /api/eco/taxa/decide`](../src/craix/api/server.py#L1491) | `eco_taxa_decide`
[`POST /api/eco/template`](../src/craix/api/server.py#L1495) | `eco_template`
[`POST /api/eco/templates`](../src/craix/api/server.py#L1501) | `eco_templates`
[`POST /api/export/timelapse`](../src/craix/api/server.py#L1533) | `export_timelapse`
[`POST /api/idioma`](../src/craix/api/server.py#L363) | `language_save`
[`POST /api/ilegibles/reintentar`](../src/craix/api/server.py#L521) | `retry_unreadable`
[`POST /api/informe/plantilla`](../src/craix/api/server.py#L844) | `report_style_save`
[`POST /api/informe/vista`](../src/craix/api/server.py#L854) | `report_style_view`
[`POST /api/jobs/current/cancel`](../src/craix/api/server.py#L547) | `cancel`
[`POST /api/jobs`](../src/craix/api/server.py#L528) | `start`
[`POST /api/media/zip/cancel`](../src/craix/api/server.py#L1633) | `media_zip_cancel`
[`POST /api/media/zip`](../src/craix/api/server.py#L1586) | `media_zip`
[`POST /api/open`](../src/craix/api/server.py#L1653) | `open_path`
[`POST /api/organizacion`](../src/craix/api/server.py#L827) | `org_save`
[`POST /api/progress`](../src/craix/api/server.py#L878) | `progress`
[`POST /api/review/add-animals`](../src/craix/api/server.py#L1141) | `review_add_animals`
[`POST /api/review/approve-many`](../src/craix/api/server.py#L638) | `review_approve_many`
[`POST /api/review/decision`](../src/craix/api/server.py#L625) | `review_decision`
[`POST /api/review/items`](../src/craix/api/server.py#L606) | `review_items`
[`POST /api/review/redo-info`](../src/craix/api/server.py#L660) | `review_redo_info`
[`POST /api/review/redo`](../src/craix/api/server.py#L664) | `review_redo`
[`POST /api/review/undo-info`](../src/craix/api/server.py#L647) | `review_undo_info`
[`POST /api/review/undo`](../src/craix/api/server.py#L651) | `review_undo`
[`POST /api/scan`](../src/craix/api/server.py#L500) | `scan`
[`POST /api/settings/detector`](../src/craix/api/server.py#L865) | `settings_detector`
[`POST /api/shutdown`](../src/craix/api/server.py#L430) | `shutdown`
[`POST /api/species/apply`](../src/craix/api/server.py#L789) | `species_apply`
[`POST /api/species/approve-many`](../src/craix/api/server.py#L1195) | `species_approve_many`
[`POST /api/species/cancel`](../src/craix/api/server.py#L785) | `species_cancel`
[`POST /api/species/decision`](../src/craix/api/server.py#L1102) | `species_decision`
[`POST /api/species/dictionary/add`](../src/craix/api/server.py#L1219) | `species_add`
[`POST /api/species/dictionary/delete`](../src/craix/api/server.py#L1228) | `species_delete`
[`POST /api/species/discard-file`](../src/craix/api/server.py#L1162) | `species_discard_file`
[`POST /api/species/export`](../src/craix/api/server.py#L1240) | `species_export`
[`POST /api/species/items`](../src/craix/api/server.py#L798) | `species_items`
[`POST /api/species/preferencias`](../src/craix/api/server.py#L740) | `species_preferences`
[`POST /api/species/remove-animal`](../src/craix/api/server.py#L1153) | `species_remove_animal`
[`POST /api/species/restore-animal`](../src/craix/api/server.py#L1186) | `species_restore_animal`
[`POST /api/species/restore-file`](../src/craix/api/server.py#L1176) | `species_restore_file`
[`POST /api/species/similar`](../src/craix/api/server.py#L1128) | `species_similar`
[`POST /api/species/start`](../src/craix/api/server.py#L768) | `species_start`
[`POST /api/species/status`](../src/craix/api/server.py#L756) | `species_status`
[`POST /api/summary/impact`](../src/craix/api/server.py#L1086) | `summary_impact`
[`POST /api/summary/items`](../src/craix/api/server.py#L1095) | `summary_items`
[`POST /api/time/{action}`](../src/craix/api/server.py#L969) | `time_action`
[`POST /api/tracks/request`](../src/craix/api/server.py#L805) | `tracks_request`

</details>

<a name="grupo-4"></a>

## Rutas de chat/service.py

<details>
<summary>Mostrar 47 entradas</summary>

Código | Referencia
--- | ---
[`GET /api/agent/chat/chatgpt`](../src/craix/chat/service.py#L732) | `gpt`
[`GET /api/agent/chat/claude`](../src/craix/chat/service.py#L762) | `claude_state`
[`GET /api/agent/chat/conexiones`](../src/craix/chat/service.py#L907) | `links`
[`GET /api/agent/chat/consumo`](../src/craix/chat/service.py#L647) | `spent`
[`GET /api/agent/chat/conversaciones`](../src/craix/chat/service.py#L660) | `conversations`
[`GET /api/agent/chat/directo/plan`](../src/craix/chat/service.py#L690) | `direct_plan`
[`GET /api/agent/chat/directo`](../src/craix/chat/service.py#L686) | `direct_status`
[`GET /api/agent/chat/equipo`](../src/craix/chat/service.py#L919) | `machine`
[`GET /api/agent/chat/estado`](../src/craix/chat/service.py#L643) | `status`
[`GET /api/agent/chat/eventos`](../src/craix/chat/service.py#L924) | `events`
[`GET /api/agent/chat/imagen/{conv}/{n}`](../src/craix/chat/service.py#L929) | `image`
[`GET /api/agent/chat/mcp`](../src/craix/chat/service.py#L893) | `mcp_servers`
[`GET /api/agent/chat/suscripcion`](../src/craix/chat/service.py#L852) | `subscription`
[`GET /api/agent/chat/voz`](../src/craix/chat/service.py#L823) | `voice_state`
[`GET /chat`](../src/craix/chat/service.py#L940) | `page`
[`POST /api/agent/chat/abrir`](../src/craix/chat/service.py#L664) | `open_conversation`
[`POST /api/agent/chat/adjuntar`](../src/craix/chat/service.py#L771) | `upload`
[`POST /api/agent/chat/ampliar`](../src/craix/chat/service.py#L714) | `extend`
[`POST /api/agent/chat/borrar`](../src/craix/chat/service.py#L672) | `remove`
[`POST /api/agent/chat/carpeta`](../src/craix/chat/service.py#L652) | `where`
[`POST /api/agent/chat/chatgpt/cancelar`](../src/craix/chat/service.py#L746) | `gpt_cancel`
[`POST /api/agent/chat/chatgpt/entrar`](../src/craix/chat/service.py#L739) | `gpt_login`
[`POST /api/agent/chat/chatgpt/salir`](../src/craix/chat/service.py#L750) | `gpt_logout`
[`POST /api/agent/chat/claude/abrir`](../src/craix/chat/service.py#L766) | `claude_show`
[`POST /api/agent/chat/claude/agregar`](../src/craix/chat/service.py#L758) | `claude_install`
[`POST /api/agent/chat/clave`](../src/craix/chat/service.py#L718) | `key`
[`POST /api/agent/chat/conexiones`](../src/craix/chat/service.py#L911) | `link`
[`POST /api/agent/chat/detener`](../src/craix/chat/service.py#L680) | `stop`
[`POST /api/agent/chat/directo/auditar`](../src/craix/chat/service.py#L698) | `direct_audit`
[`POST /api/agent/chat/directo/detener`](../src/craix/chat/service.py#L706) | `direct_stop`
[`POST /api/agent/chat/directo/iniciar`](../src/craix/chat/service.py#L694) | `direct_start`
[`POST /api/agent/chat/directo/zona`](../src/craix/chat/service.py#L702) | `direct_zone`
[`POST /api/agent/chat/elegir`](../src/craix/chat/service.py#L806) | `choose`
[`POST /api/agent/chat/mcp/agregar`](../src/craix/chat/service.py#L903) | `mcp_add`
[`POST /api/agent/chat/mcp/quitar`](../src/craix/chat/service.py#L915) | `mcp_remove`
[`POST /api/agent/chat/mensaje`](../src/craix/chat/service.py#L676) | `message`
[`POST /api/agent/chat/modo`](../src/craix/chat/service.py#L656) | `mode`
[`POST /api/agent/chat/nueva`](../src/craix/chat/service.py#L710) | `new`
[`POST /api/agent/chat/renombrar`](../src/craix/chat/service.py#L668) | `rename`
[`POST /api/agent/chat/terminal/cerrar`](../src/craix/chat/service.py#L876) | `close_terminal`
[`POST /api/agent/chat/terminal/detener`](../src/craix/chat/service.py#L868) | `interrupt_terminal`
[`POST /api/agent/chat/terminal/mensaje`](../src/craix/chat/service.py#L864) | `say_terminal`
[`POST /api/agent/chat/terminal`](../src/craix/chat/service.py#L856) | `terminal`
[`POST /api/agent/chat/voz/descargar`](../src/craix/chat/service.py#L827) | `voice_download`
[`POST /api/agent/chat/voz/preparar`](../src/craix/chat/service.py#L831) | `voice_warm`
[`POST /api/agent/chat/voz`](../src/craix/chat/service.py#L835) | `voice`
[`WEBSOCKET /api/agent/terminal`](../src/craix/chat/service.py#L880) | `terminal_socket`

</details>

<a name="grupo-5"></a>

## Rutas de comportamiento/api.py

<details>
<summary>Mostrar 15 entradas</summary>

Código | Referencia
--- | ---
[`GET /api/comportamiento/avance`](../src/craix/comportamiento/api.py#L64) | `progress`
[`GET /api/comportamiento/opciones`](../src/craix/comportamiento/api.py#L60) | `options`
[`GET /api/comportamiento/por_confirmar`](../src/craix/comportamiento/api.py#L92) | `to_decide`
[`GET /api/comportamiento/resultados`](../src/craix/comportamiento/api.py#L68) | `results`
[`GET /api/comportamiento/tabla.csv`](../src/craix/comportamiento/api.py#L116) | `table`
[`POST /api/comportamiento/decidir_varios`](../src/craix/comportamiento/api.py#L96) | `decide_many`
[`POST /api/comportamiento/decidir`](../src/craix/comportamiento/api.py#L88) | `decide`
[`POST /api/comportamiento/descargar/detener`](../src/craix/comportamiento/api.py#L84) | `cancel`
[`POST /api/comportamiento/descargar`](../src/craix/comportamiento/api.py#L80) | `download`
[`POST /api/comportamiento/deshacer`](../src/craix/comportamiento/api.py#L108) | `undo`
[`POST /api/comportamiento/detener`](../src/craix/comportamiento/api.py#L76) | `stop`
[`POST /api/comportamiento/elegir`](../src/craix/comportamiento/api.py#L100) | `choose`
[`POST /api/comportamiento/eliminar`](../src/craix/comportamiento/api.py#L104) | `remove`
[`POST /api/comportamiento/iniciar`](../src/craix/comportamiento/api.py#L72) | `start`
[`POST /api/comportamiento/rehacer`](../src/craix/comportamiento/api.py#L112) | `redo`

</details>

<a name="grupo-6"></a>

## Herramientas MCP

<details>
<summary>Mostrar 80 entradas</summary>

Código | Referencia
--- | ---
[`analyze_local_file`](../src/craix/mcp_server/server.py#L934) | `tool(READ)` MegaDetector y SpeciesNet sobre una foto o video que la persona adjunto (A-…). Corre en el equipo y devuelve solo datos.
[`answer_audit`](../src/craix/mcp_server/server.py#L564) | `tool(WRITE)` Responde una hoja de la auditoria: {"1": "pecari tajacu", "2": "?"}. Devuelve la siguiente; al terminar, los resultados.
[`apply_review_batch`](../src/craix/mcp_server/server.py#L830) | `tool(APPLY)` Aplica las propuestas ya aprobadas por una persona (sin lista: todas). Requiere el modo ejecucion.
[`apply_review_proposal`](../src/craix/mcp_server/server.py#L824) | `tool(APPLY)` Aplica UNA propuesta que una persona ya aprobo. Requiere el modo ejecucion.
[`audit_status`](../src/craix/mcp_server/server.py#L570) | `tool(READ)` Acierto medido de cada modelo de IA, por nivel (mosaico, de cerca) y por par de especies; las reglas aprendidas y con que datos.
[`cancel_processing`](../src/craix/mcp_server/server.py#L289) | `tool(WRITE)` Cancela un trabajo; lo ya procesado se conserva.
[`classify_animal_crop`](../src/craix/mcp_server/server.py#L684) | `tool(WRITE)` SpeciesNet sobre los recortes preliminares de una propuesta (individuo faltante o recorte nuevo).
[`compare_campaigns`](../src/craix/mcp_server/server.py#L947) | `tool(READ)` Compara la composicion de especies con otra campaña (su carpeta debe estar autorizada).
[`create_document`](../src/craix/mcp_server/server.py#L439) | `tool(WRITE)` Tablas y listados a la medida, sobre todo Excel o CSV. NO es para informes ni reportes, tampoco los rapidos o de una sola especie: esos son create_report. crAIX pone los datos: usted dice que
[`create_report`](../src/craix/mcp_server/server.py#L363) | `tool(WRITE)` REPORTE CON LA PLANTILLA DE LA ORGANIZACION (su logo y colores, indicadores, especies con foto, graficas, registro clave, analisis). Uselo SIEMPRE que pidan un reporte o informe: crAIX
[`detect_animals_in_frame`](../src/craix/mcp_server/server.py#L604) | `tool(READ)` MegaDetector en un cuadro con otra configuracion: umbral bajo, region ampliada o teselas (animales pequeños). Da
[`edit_generated_file`](../src/craix/mcp_server/server.py#L925) | `tool(WRITE)` Agrega, quita o cambia filas, columnas, valores o texto de un archivo generado o adjunto. Crea una version nueva; el
[`export_results`](../src/craix/mcp_server/server.py#L889) | `tool(WRITE)` Exporta la tabla de identificaciones (CSV, una fila por recorte). Editela con edit_generated_file.
[`find_species`](../src/craix/mcp_server/server.py#L940) | `tool(READ)` Busca una especie, genero o familia (nombre comun o cientifico) en TODAS las campañas autorizadas, con los datos guardados: campaña,
[`generate_campaign_report`](../src/craix/mcp_server/server.py#L313) | `tool(WRITE)` Cierre de campaña: informe general mas las tablas de Analitica. Para un reporte use create_report.
[`generate_chart`](../src/craix/mcp_server/server.py#L881) | `tool(READ)` Una grafica (PNG) que la persona ve en el chat. a_medida: cualquier otra, con fuente, filtros, agrupar_por y un calculo
[`get_animal_crop`](../src/craix/mcp_server/server.py#L497) | `tool(READ)` Recorte de un individuo, o mosaico numerado de hasta 16. No dice la prediccion, para no sesgar su identificacion.
[`get_app_help`](../src/craix/mcp_server/server.py#L735) | `tool(READ)` Donde esta y como se usa una funcion de crAIX: pasos y enlace que la señala en pantalla. Uselo SIEMPRE que pregunten «¿donde…?», «¿como…?» o
[`get_behavior_results`](../src/craix/mcp_server/server.py#L403) | `tool(READ)` Que hacen los animales en los videos (come, busca en el suelo, lleva algo, con cria…), segun el analisis ya hecho en Resumen → Analizar
[`get_behavior_videos`](../src/craix/mcp_server/server.py#L426) | `tool(READ)` Solo para el agente revisor-comportamiento: los siguientes videos que la persona pidio analizar en Resumen → Analizar comportamiento, una
[`get_detection_results`](../src/craix/mcp_server/server.py#L458) | `tool(READ)` Por archivo: conteo, individuos (recorte, recuadro, cuadro, tramo en que se vio), quitados y reanalisis.
[`get_job_status`](../src/craix/mcp_server/server.py#L271) | `tool(READ)` Avance de un trabajo (general y por camara) o, sin id, de todos los del proyecto. No lo llame en bucle.
[`get_original_image`](../src/craix/mcp_server/server.py#L476) | `tool(READ)` La foto original (o el cuadro central de un video). region [x,y,ancho,alto] 0-1: acercamiento en resolucion nativa.
[`get_pending_files`](../src/craix/mcp_server/server.py#L225) | `tool(READ)` Archivos que aun no pasan por MegaDetector.
[`get_pipeline_status`](../src/craix/mcp_server/server.py#L213) | `tool(READ)` Estado del proyecto: etapas, pendientes por camara, trabajos recientes y propuestas.
[`get_processing_configuration`](../src/craix/mcp_server/server.py#L231) | `tool(READ)` Modelos, umbrales, pais, limites y modo de autonomia vigentes.
[`get_processing_errors`](../src/craix/mcp_server/server.py#L295) | `tool(READ)` Archivos que fallaron y siguen pendientes, con los mensajes de error.
[`get_review_candidates`](../src/craix/mcp_server/server.py#L464) | `tool(READ)` Que revisar primero y por que, con reglas (sin costo de modelo). exhaustiva: todo, no solo lo dudoso. taxon (fase
[`get_review_history`](../src/craix/mcp_server/server.py#L848) | `tool(READ)` Bitacora: propuestas, aprobaciones, aplicaciones, deshacer y trabajos, de lo mas reciente a lo mas antiguo.
[`get_review_index`](../src/craix/mcp_server/server.py#L866) | `tool(READ)` Indice de lo que la IA ya reviso, sin imagenes ni gastar otra mirada: un renglon por mosaico. `busca`: camara, archivo, especie o
[`get_review_mosaic`](../src/craix/mcp_server/server.py#L528) | `tool(READ)` Siguiente mosaico numerado con lo pendiente (hasta 16 casillas en una imagen). En especies cada casilla es el mejor
[`get_review_proposal`](../src/craix/mcp_server/server.py#L770) | `tool(READ)` Una propuesta completa, con su evidencia visual.
[`get_similar_records`](../src/craix/mcp_server/server.py#L515) | `tool(READ)` Recortes que una persona ya verifico con esa especie o grupo, para comparar.
[`get_species_predictions`](../src/craix/mcp_server/server.py#L503) | `tool(READ)` Prediccion de SpeciesNet, sus 5 mejores opciones con puntaje y si se esperan en el pais, y la verificacion.
[`get_statistics`](../src/craix/mcp_server/server.py#L874) | `tool(READ)` procesamiento (etapas y camaras), especies (distribucion), actividad (por hora), revision (propuestas), rendimiento
[`get_traceability`](../src/craix/mcp_server/server.py#L854) | `tool(READ)` Trazabilidad: quien aprobo, corrigio o deshizo que, cuando, sobre que archivos y si fue en bloque. Lo mas reciente primero.
[`get_video_contact_sheet`](../src/craix/mcp_server/server.py#L490) | `tool(READ)` Mosaico temporal del video (2 a 25 cuadros) en una sola imagen: la forma mas barata de entenderlo.
[`get_video_frames`](../src/craix/mcp_server/server.py#L482) | `tool(READ)` Hasta 8 cuadros de un video, por segundo o por numero de cuadro (desde 1).
[`list_app_actions`](../src/craix/mcp_server/server.py#L742) | `tool(READ)` Todo lo demas que se puede hacer con los botones de crAIX: datos de la campaña, camaras, instalaciones y fallas, reglas de analisis, pais y
[`list_cameras`](../src/craix/mcp_server/server.py#L219) | `tool(READ)` Camaras con archivos pendientes y procesados, revision pendiente, recortes e identificados.
[`list_generated_files`](../src/craix/mcp_server/server.py#L895) | `tool(READ)` Archivos generados de la campaña (tablas, informes, graficas y versiones editadas), del mas reciente al mas antiguo.
[`list_processed_files`](../src/craix/mcp_server/server.py#L448) | `tool(READ)` Archivos procesados con su clasificacion, conteo y estado de revision. El `id` sirve en las demas herramientas.
[`list_review_proposals`](../src/craix/mcp_server/server.py#L762) | `tool(READ)` Propuestas registradas, con su estado y si son criticas.
[`mark_reviewed`](../src/craix/mcp_server/server.py#L755) | `tool(WRITE)` Marca lo que miro sin encontrar errores, para no repetirlo. No aprueba nada.
[`open_project`](../src/craix/mcp_server/server.py#L188) | `tool(WRITE)` Abre la carpeta madre (una subcarpeta por camara) y la deja como proyecto de la sesion. Valida la estructura y
[`pause_processing`](../src/craix/mcp_server/server.py#L277) | `tool(WRITE)` Pausa: el archivo en curso no se mueve y lo hecho se conserva.
[`plan_review`](../src/craix/mcp_server/server.py#L522) | `tool(READ)` Cuantas imagenes y tokens costaria revisar lo pendiente, y cuanto se ahorra frente a mirar uno por uno. No gasta imagenes.
[`preview_bounding_box`](../src/craix/mcp_server/server.py#L619) | `tool(READ)` Dibuja un recuadro y muestra el recorte que saldria. Con pixeles, ancho y alto son los de la imagen que vio. region: la
[`propose_behavior`](../src/craix/mcp_server/server.py#L411) | `tool(WRITE)` Guarda su analisis a fondo de UN video en la tarjeta Comportamiento (Resumen), como sugerencia que la persona confirma. Uselo al terminar ese analisis
[`propose_crop_replacement`](../src/craix/mcp_server/server.py#L644) | `tool(WRITE)` Propone un recorte mejor para el MISMO individuo (cortado, borroso, lejano). El conteo no cambia.
[`propose_detection_approval`](../src/craix/mcp_server/server.py#L677) | `tool(WRITE)` Propone confirmar en bloque detecciones pendientes que reviso y estan bien; al aprobarlas una persona, la camara queda
[`propose_detection_correction`](../src/craix/mcp_server/server.py#L671) | `tool(WRITE)` Propone pasar a «sin animales» un archivo donde MegaDetector se equivoco (falso positivo).
[`propose_duplicate_removal`](../src/craix/mcp_server/server.py#L655) | `tool(WRITE)` Propone quitar un recorte porque es el mismo animal que otro del mismo archivo. Avisa si se vieron a la vez.
[`propose_individual_count`](../src/craix/mcp_server/server.py#L663) | `tool(WRITE)` Propone solo el numero de individuos (p. ej. una manada que no se alcanza a recortar). segundo: donde se ven.
[`propose_missing_individual`](../src/craix/mcp_server/server.py#L630) | `tool(WRITE)` Propone animales que MegaDetector no vio, todos en el cuadro donde mejor se aprecian, uno por recuadro. Genera los
[`propose_new_species`](../src/craix/mcp_server/server.py#L593) | `tool(WRITE)` Propone agregar al diccionario una especie que no existe en el. Taxonomia en latin (clase: mammalia, aves…); `especie` es
[`propose_rule_acceptance`](../src/craix/mcp_server/server.py#L576) | `tool(WRITE)` Propone aceptar, SIN mirarlas, las predicciones muy confiables de especies ya verificadas en la campaña (no amenazadas,
[`propose_species_acceptance`](../src/craix/mcp_server/server.py#L699) | `tool(WRITE)` Propone aceptar en bloque predicciones de SpeciesNet con las que usted coincide.
[`propose_species_batch`](../src/craix/mcp_server/server.py#L583) | `tool(WRITE)` Propone la misma especie (o nivel) para varios recortes sin verificar: por lista o por casillas de un mosaico (incluye todo
[`propose_species_correction`](../src/craix/mcp_server/server.py#L690) | `tool(WRITE)` Propone otra especie, o un nivel mas general si no hay evidencia. etiqueta: la de search_species_taxonomy (o su uuid).
[`query_campaign_data`](../src/craix/mcp_server/server.py#L389) | `tool(READ)` Responde cualquier pregunta sobre los datos de la campaña: filtra, agrupa y calcula. fuente y columnas utiles:
[`read_generated_file`](../src/craix/mcp_server/server.py#L901) | `tool(READ)` Lee un archivo generado (CSV, Excel, Markdown) o un adjunto de la persona (A-…). Filtre con columna+condicion+valor y pida
[`reject_review_proposal`](../src/craix/mcp_server/server.py#L836) | `tool(WRITE)` Retira propuestas suyas que ya no sostiene.
[`request_human_approval`](../src/craix/mcp_server/server.py#L781) | `tool(WRITE)` Le pregunta a la PERSONA, en su cliente, si aprueba estas propuestas (las criticas, de una en una). La respuesta la da
[`rerun_detection`](../src/craix/mcp_server/server.py#L613) | `tool(READ)` MegaDetector con umbral bajo sobre todo un archivo: trayectorias que no corresponden a individuos registrados.
[`resolve_review_mosaic`](../src/craix/mcp_server/server.py#L543) | `tool(WRITE)` Responde un mosaico: {"1": "tayassu pecari", "2": "procyon cancrivorus", "3": "?"}. Especies: nombre cientifico o comun
[`resume_processing`](../src/craix/mcp_server/server.py#L283) | `tool(WRITE)` Retoma un trabajo pausado, interrumpido (crAIX se cerro) o con error, desde donde quedo.
[`retry_failed_files`](../src/craix/mcp_server/server.py#L301) | `tool(WRITE)` Vuelve a procesar las camaras con archivos fallidos (incluye lo demas que tengan pendiente).
[`run_app_action`](../src/craix/mcp_server/server.py#L749) | `tool(WRITE)` Hace una accion de list_app_actions. Lo que cambia datos queda como propuesta para la persona; lo demas se hace de una vez.
[`save_behavior`](../src/craix/mcp_server/server.py#L433) | `tool(WRITE)` Guarda como sugerencia lo que hace el animal en cada video que dio get_behavior_videos: {"V1": {"que_se_ve": "…", "si": ["corre"], "prueba": "…"}}.
[`search_species_taxonomy`](../src/craix/mcp_server/server.py#L509) | `tool(READ)` Busca en la taxonomia y el diccionario de crAIX por nombre comun, local o cientifico, a cualquier nivel.
[`set_camera_locations`](../src/craix/mcp_server/server.py#L724) | `tool(WRITE)` Pone la ubicacion de las camaras: coordenada, lugar y fechas, de una o de muchas a la vez, con lo que diga la persona o con un
[`set_campaign_zone`](../src/craix/mcp_server/server.py#L706) | `tool(WRITE)` Guarda donde estan las camaras (p. ej. «Bajo Cauca, Antioquia»), segun lo que diga la persona. Se usa como pista al identificar.
[`start_audit`](../src/craix/mcp_server/server.py#L556) | `tool(WRITE)` Mide cuanto acierta usted: una muestra de recortes que una persona ya identifico, sin prediccion ni respuesta. Solo si la persona lo
[`start_campaign_processing`](../src/craix/mcp_server/server.py#L237) | `tool(WRITE)` MegaDetector en segundo plano (anota posibles omitidos en la misma pasada). Sin camaras: todas. `hasta` especies o reporte hace que siga
[`start_detection`](../src/craix/mcp_server/server.py#L247) | `tool(WRITE)` Solo MegaDetector sobre los archivos pendientes, en segundo plano. Si la persona pidio varios pasos seguidos, no empiece por aqui:
[`start_recheck`](../src/craix/mcp_server/server.py#L254) | `tool(WRITE)` Segunda pasada de MegaDetector con umbral bajo sobre archivos ya procesados, en segundo plano. No cambia registros:
[`start_species_classification`](../src/craix/mcp_server/server.py#L264) | `tool(WRITE)` SpeciesNet sobre recortes nuevos. Espera a que las camaras tengan completa la revision de detecciones.
[`undo_review_decision`](../src/craix/mcp_server/server.py#L842) | `tool(APPLY)` Deshace una propuesta aplicada y deja el registro como estaba. Requiere el modo ejecucion.
[`validate_stage_completion`](../src/craix/mcp_server/server.py#L307) | `tool(READ)` Que etapas estan completas y que falta para cerrar cada una.

</details>

<a name="grupo-7"></a>

## Interfaz

<details>
<summary>Mostrar 32 entradas</summary>

Código | Referencia
--- | ---
[`agente.html`](../src/craix/api/static/agente.html) | HTML
[`agentlive.js`](../src/craix/api/static/agentlive.js) | JS
[`analytics.js`](../src/craix/api/static/analytics.js) | JS
[`app.js`](../src/craix/api/static/app.js) | JS
[`ayuda.js`](../src/craix/api/static/ayuda.js) | JS
[`ayuda_texto.js`](../src/craix/api/static/ayuda_texto.js) | JS
[`celebrate.js`](../src/craix/api/static/celebrate.js) | JS
[`chat.css`](../src/craix/api/static/chat.css) | CSS
[`chat.html`](../src/craix/api/static/chat.html) | HTML
[`chat.js`](../src/craix/api/static/chat.js) | JS
[`chatdock.js`](../src/craix/api/static/chatdock.js) | JS
[`chatpaneles.js`](../src/craix/api/static/chatpaneles.js) | JS
[`comportamiento.js`](../src/craix/api/static/comportamiento.js) | JS
[`dark.css`](../src/craix/api/static/dark.css) | CSS
[`directo.js`](../src/craix/api/static/directo.js) | JS
[`ecology.js`](../src/craix/api/static/ecology.js) | JS
[`idioma.js`](../src/craix/api/static/idioma.js) | JS
[`index.html`](../src/craix/api/static/index.html) | HTML
[`overlay.js`](../src/craix/api/static/overlay.js) | JS
[`plantilla.js`](../src/craix/api/static/plantilla.js) | JS
[`propuesta.css`](../src/craix/api/static/propuesta.css) | CSS
[`propuesta.js`](../src/craix/api/static/propuesta.js) | JS
[`repaso.js`](../src/craix/api/static/repaso.js) | JS
[`species.js`](../src/craix/api/static/species.js) | JS
[`styles.css`](../src/craix/api/static/styles.css) | CSS
[`summary.js`](../src/craix/api/static/summary.js) | JS
[`tips.js`](../src/craix/api/static/tips.js) | JS
[`trazabilidad.css`](../src/craix/api/static/trazabilidad.css) | CSS
[`trazabilidad.js`](../src/craix/api/static/trazabilidad.js) | JS
[`visor.css`](../src/craix/api/static/visor.css) | CSS
[`visor.js`](../src/craix/api/static/visor.js) | JS
[`voz.js`](../src/craix/api/static/voz.js) | JS

</details>

<a name="grupo-8"></a>

## Pruebas

<details>
<summary>Mostrar 46 entradas</summary>

Código | Referencia
--- | ---
[`test_acciones.py`](../tests/test_acciones.py) | El agente puede hacer lo que la persona hace con los botones: catalogo de acciones, ubicaciones, deshacer y consumo de tokens.
[`test_agent.py`](../tests/test_agent.py) | Capa de agentes: permisos, evidencia, propuestas (aplicar y deshacer), prioridades y trabajos. Sin GPU ni modelos.
[`test_analytics.py`](../tests/test_analytics.py) | Ahorro estimado de trabajo humano: linea base, tiempo humano, calculo y reporte.
[`test_arranque.py`](../tests/test_arranque.py) | El arranque no debe romperse: cada funcion que usa main() existe y el modo sin consola funciona.
[`test_auditoria.py`](../tests/test_auditoria.py) | Auditoria a ciegas y reglas que se aprenden de ella: con que se mide, que ve la IA y que cambia despues.
[`test_ausencias.py`](../tests/test_ausencias.py) | Cuando se puede decir «no aparecio»: horas minimas, revision completa y fechas que cuadran. Solo datos inventados.
[`test_austero.py`](../tests/test_austero.py) | Revision austera, especie nueva, archivos del agente y vista en vivo. Sin GPU ni modelos.
[`test_ayuda.py`](../tests/test_ayuda.py) | La ayuda «?» y la que usa el agente: nada de lo que dice puede ser inventado.
[`test_buscar.py`](../tests/test_buscar.py) | find_species: buscar una especie en todas las campañas con los datos guardados, sin enviar fotos al modelo.
[`test_carpeta_compartida.py`](../tests/test_carpeta_compartida.py) | Dos computadores sobre la misma carpeta de OneDrive, servidor o NAS.
[`test_chat.py`](../tests/test_chat.py) | Chat integrado: turnos, herramientas, permisos y adaptadores. Las IA son servidores HTTP falsos en este equipo.
[`test_chatgpt.py`](../tests/test_chatgpt.py) | ChatGPT con el plan de la persona: sesion, almacenamiento, renovacion, conversacion y errores (OpenAI simulado).
[`test_comportamiento.py`](../tests/test_comportamiento.py) | «Analizar comportamiento»: solo especies confirmadas por una persona, todo es sugerencia, y el motor local o la nube son de mentira.
[`test_concurrencia.py`](../tests/test_concurrencia.py) | Dos ediciones a la vez: ninguna se pierde en silencio. Solo datos sinteticos, con procesos de verdad.
[`test_conexiones.py`](../tests/test_conexiones.py) | crAIX se agrega solo a las IA del equipo, sin tocar lo que la persona ya tenia.
[`test_counting.py`](../tests/test_counting.py) | Conteo de individuos: seguimiento entre cuadros, recortes por animal y conteo en la revision.
[`test_datos.py`](../tests/test_datos.py) | Los registros de la campaña: base de datos, copia en JSON, apagones, cambio de carpeta y archivos dañados.
[`test_decisiones.py`](../tests/test_decisiones.py) | Decisiones agrupadas, manada y archivos vacios: lo que la persona ve al final del chat.
[`test_decisiones_cortadas.py`](../tests/test_decisiones_cortadas.py) | Una decision que se corta a la mitad (proceso terminado de golpe) y una decision sobre algo que otra ventana ya cambio.
[`test_diagnostico.py`](../tests/test_diagnostico.py) | Rendimiento y estado del sistema.
[`test_directo.py`](../tests/test_directo.py) | Revision directa: el recorrido fijo, con una IA de mentira. Comprueba que se le envia y que se hace con lo que contesta.
[`test_documentos.py`](../tests/test_documentos.py) | Consultas y documentos a la medida (agent/reports.py): cifras de los registros, en el formato pedido y con su descarga.
[`test_ecology.py`](../tests/test_ecology.py) | Pruebas de aceptacion del modulo de Analitica (conteos, episodios, esfuerzo, historia de deteccion).
[`test_empaquetado.py`](../tests/test_empaquetado.py) | El ejecutable (PyInstaller) lleva todo lo que crAIX necesita en otro PC.
[`test_exports.py`](../tests/test_exports.py) | Archivo de reconocimiento para Timelapse y descargas de fotos y videos con recuadros y nombres.
[`test_flujo_claude.py`](../tests/test_flujo_claude.py) | Lo que la persona pide con precision se hace completo, sin consola y sin que un pedido viejo se atraviese.
[`test_folder_picker.py`](../tests/test_folder_picker.py) | El selector de carpetas corre en un proceso aparte: funciona todas las veces seguidas (antes, Tkinter creado
[`test_idioma.py`](../tests/test_idioma.py) | Idiomas: los textos cuadran con sus huecos, nada se pierde al traducir, la pantalla y el servidor dicen lo mismo, e INGA lo puede cambiar.
[`test_lector.py`](../tests/test_lector.py) | Memoria del lector local: que se guarda, que etiquetas valen y que SpeciesNet no cambia.
[`test_masivo.py`](../tests/test_masivo.py) | Revision directa con varias consultas a la vez, aprobacion en bloque completa, enlaces a los videos y visor de documentos.
[`test_mcp.py`](../tests/test_mcp.py) | Servidor MCP de punta a punta: cliente MCP real por stdio contra un crAIX real en otro puerto (sin modelos).
[`test_organizacion.py`](../tests/test_organizacion.py) | Logo de la organizacion: se guarda limpio en este equipo, se ve en la cabecera y se puede quitar.
[`test_parecidos.py`](../tests/test_parecidos.py) | «Se parece a…»: que recortes cuentan, que nunca se sugiere el mismo animal, el acierto que se anota y la pista del agente.
[`test_plantilla.py`](../tests/test_plantilla.py) | Informe con la plantilla de crAIX (agent/plantilla.py): lo pedido, con datos reales, en cada formato.
[`test_rapidez.py`](../tests/test_rapidez.py) | Aprobar muchas seguidas: listas sin ir al disco por cada archivo y recorridos solo del video que se esta mirando.
[`test_restablecer.py`](../tests/test_restablecer.py) | Pruebas de scripts/restablecer_prueba.py (sin interfaz grafica).
[`test_review.py`](../tests/test_review.py) | Pruebas de la revision humana: aprobar, rectificar y trazabilidad (sin GPU ni modelo).
[`test_revisor.py`](../tests/test_revisor.py) | Revision aparte: los revisores no reciben lo mismo, y la conversacion no carga con lo que vieron.
[`test_sacar_video.py`](../tests/test_sacar_video.py) | Un video sin animales que llego hasta «Identificar especies»: se saca de ahi, no se borra y se puede deshacer.
[`test_species.py`](../tests/test_species.py) | Etapa 3: taxonomia/geocerca, corrida con un clasificador falso y verificacion humana de la especie.
[`test_stage1.py`](../tests/test_stage1.py) | Pruebas rapidas de la Etapa 1 con un detector falso (no requieren GPU ni el modelo).
[`test_sugerencias_al_dia.py`](../tests/test_sugerencias_al_dia.py) | La persona decide en la pantalla de crAIX: la sugerencia de INGA sobre lo mismo se va sola, sin quedar como rechazada, y vuelve al deshacer.
[`test_tablas_analisis.py`](../tests/test_tablas_analisis.py) | Tablas para R, correccion del reloj por lote y aviso de reloj dudoso.
[`test_trazabilidad.py`](../tests/test_trazabilidad.py) | Linea de tiempo: junta los registros sin cambiarlos, y dice quien hizo que, en bloque o de a uno, y que se deshizo.
[`test_vistas.py`](../tests/test_vistas.py) | Varias vistas por animal, «en blanco» en animales confirmados y personas en video.
[`test_voz.py`](../tests/test_voz.py) | Dictado del chat: sin red, sin microfono y sin el modelo real.

</details>
