# Referencia: herramientas de crAIX para otras IA

Generado del código con `scripts/generar_referencia.py`; no se edita a mano. Las descripciones son las que lee la IA, resumidas. Cómo conectarse y qué permisos hay: [mcp.md](mcp.md).

## Herramientas MCP (80)

| Herramienta | Qué hace |
|---|---|
| `open_project` | Abre la carpeta madre (una subcarpeta por camara) y la deja como proyecto de la sesion |
| `get_pipeline_status` | Estado del proyecto: etapas, pendientes por camara, trabajos recientes y propuestas |
| `list_cameras` | Camaras con archivos pendientes y procesados, revision pendiente, recortes e identificados |
| `get_pending_files` | Archivos que aun no pasan por MegaDetector |
| `get_processing_configuration` | Modelos, umbrales, pais, limites y modo de autonomia vigentes |
| `start_campaign_processing` | MegaDetector en segundo plano (anota posibles omitidos en la misma pasada) |
| `start_detection` | Solo MegaDetector sobre los archivos pendientes, en segundo plano |
| `start_recheck` | Segunda pasada de MegaDetector con umbral bajo sobre archivos ya procesados, en segundo plano |
| `start_species_classification` | SpeciesNet sobre recortes nuevos |
| `get_job_status` | Avance de un trabajo (general y por camara) o, sin id, de todos los del proyecto |
| `pause_processing` | Pausa: el archivo en curso no se mueve y lo hecho se conserva |
| `resume_processing` | Retoma un trabajo pausado, interrumpido (crAIX se cerro) o con error, desde donde quedo |
| `cancel_processing` | Cancela un trabajo; lo ya procesado se conserva |
| `get_processing_errors` | Archivos que fallaron y siguen pendientes, con los mensajes de error |
| `retry_failed_files` | Vuelve a procesar las camaras con archivos fallidos (incluye lo demas que tengan pendiente) |
| `validate_stage_completion` | Que etapas estan completas y que falta para cerrar cada una |
| `generate_campaign_report` | Cierre de campaña: informe general mas las tablas de Analitica |
| `create_report` | REPORTE CON LA PLANTILLA DE LA ORGANIZACION (su logo y colores, indicadores, especies con foto, graficas, registro clave, analisis) |
| `query_campaign_data` | Responde cualquier pregunta sobre los datos de la campaña: filtra, agrupa y calcula |
| `get_behavior_results` | Que hacen los animales en los videos (come, busca en el suelo, lleva algo, con cria…), segun el analisis ya hecho en Resumen → Analizar comportamiento |
| `propose_behavior` | Guarda su analisis a fondo de UN video en la tarjeta Comportamiento (Resumen), como sugerencia que la persona confirma |
| `get_behavior_videos` | Solo para el agente revisor-comportamiento: los siguientes videos que la persona pidio analizar en Resumen → Analizar comportamiento, una imagen por video |
| `save_behavior` | Guarda como sugerencia lo que hace el animal en cada video que dio get_behavior_videos |
| `create_document` | Tablas y listados a la medida, sobre todo Excel o CSV |
| `list_processed_files` | Archivos procesados con su clasificacion, conteo y estado de revision |
| `get_detection_results` | Por archivo: conteo, individuos (recorte, recuadro, cuadro, tramo en que se vio), quitados y reanalisis |
| `get_review_candidates` | Que revisar primero y por que, con reglas (sin costo de modelo) |
| `get_original_image` | La foto original (o el cuadro central de un video) |
| `get_video_frames` | Hasta 8 cuadros de un video, por segundo o por numero de cuadro (desde 1) |
| `get_video_contact_sheet` | Mosaico temporal del video (2 a 25 cuadros) en una sola imagen: la forma mas barata de entenderlo |
| `get_animal_crop` | Recorte de un individuo, o mosaico numerado de hasta 16 |
| `get_species_predictions` | Prediccion de SpeciesNet, sus 5 mejores opciones con puntaje y si se esperan en el pais, y la verificacion |
| `search_species_taxonomy` | Busca en la taxonomia y el diccionario de crAIX por nombre comun, local o cientifico, a cualquier nivel |
| `get_similar_records` | Recortes que una persona ya verifico con esa especie o grupo, para comparar |
| `plan_review` | Cuantas imagenes y tokens costaria revisar lo pendiente, y cuanto se ahorra frente a mirar uno por uno |
| `get_review_mosaic` | Siguiente mosaico numerado con lo pendiente (hasta 16 casillas en una imagen) |
| `resolve_review_mosaic` | Responde un mosaico |
| `start_audit` | Mide cuanto acierta usted: una muestra de recortes que una persona ya identifico, sin prediccion ni respuesta |
| `answer_audit` | Responde una hoja de la auditoria |
| `audit_status` | Acierto medido de cada modelo de IA, por nivel (mosaico, de cerca) y por par de especies; las reglas aprendidas y con que datos |
| `propose_rule_acceptance` | Propone aceptar, SIN mirarlas, las predicciones muy confiables de especies ya verificadas en la campaña (no amenazadas, esperadas en el pais, un solo individuo) |
| `propose_species_batch` | Propone la misma especie (o nivel) para varios recortes sin verificar: por lista o por casillas de un mosaico (incluye todo el evento de cada casilla) |
| `propose_new_species` | Propone agregar al diccionario una especie que no existe en el |
| `detect_animals_in_frame` | MegaDetector en un cuadro con otra configuracion: umbral bajo, region ampliada o teselas (animales pequeños) |
| `rerun_detection` | MegaDetector con umbral bajo sobre todo un archivo: trayectorias que no corresponden a individuos registrados |
| `preview_bounding_box` | Dibuja un recuadro y muestra el recorte que saldria |
| `propose_missing_individual` | Propone animales que MegaDetector no vio, todos en el cuadro donde mejor se aprecian, uno por recuadro |
| `propose_crop_replacement` | Propone un recorte mejor para el MISMO individuo (cortado, borroso, lejano) |
| `propose_duplicate_removal` | Propone quitar un recorte porque es el mismo animal que otro del mismo archivo |
| `propose_individual_count` | Propone solo el numero de individuos (p |
| `propose_detection_correction` | Propone pasar a «sin animales» un archivo donde MegaDetector se equivoco (falso positivo) |
| `propose_detection_approval` | Propone confirmar en bloque detecciones pendientes que reviso y estan bien; al aprobarlas una persona, la camara queda lista para SpeciesNet |
| `classify_animal_crop` | SpeciesNet sobre los recortes preliminares de una propuesta (individuo faltante o recorte nuevo) |
| `propose_species_correction` | Propone otra especie, o un nivel mas general si no hay evidencia |
| `propose_species_acceptance` | Propone aceptar en bloque predicciones de SpeciesNet con las que usted coincide |
| `set_campaign_zone` | Guarda donde estan las camaras (p |
| `set_camera_locations` | Pone la ubicacion de las camaras: coordenada, lugar y fechas, de una o de muchas a la vez, con lo que diga la persona o con un Excel/CSV que adjunto (`adjunto`) |
| `get_app_help` | Donde esta y como se usa una funcion de crAIX: pasos y enlace que la señala en pantalla |
| `list_app_actions` | Todo lo demas que se puede hacer con los botones de crAIX: datos de la campaña, camaras, instalaciones y fallas, reglas de analisis, pais y umbrales, entregas SiB/Darwin Core/Camtrap, tiempos de trabajo, deshacer, cambiar de pestaña… Consultela ANTES de decir que algo no se puede |
| `run_app_action` | Hace una accion de list_app_actions |
| `mark_reviewed` | Marca lo que miro sin encontrar errores, para no repetirlo |
| `list_review_proposals` | Propuestas registradas, con su estado y si son criticas |
| `get_review_proposal` | Una propuesta completa, con su evidencia visual |
| `request_human_approval` | Le pregunta a la PERSONA, en su cliente, si aprueba estas propuestas (las criticas, de una en una) |
| `apply_review_proposal` | Aplica UNA propuesta que una persona ya aprobo |
| `apply_review_batch` | Aplica las propuestas ya aprobadas por una persona (sin lista: todas) |
| `reject_review_proposal` | Retira propuestas suyas que ya no sostiene |
| `undo_review_decision` | Deshace una propuesta aplicada y deja el registro como estaba |
| `get_review_history` | Bitacora: propuestas, aprobaciones, aplicaciones, deshacer y trabajos, de lo mas reciente a lo mas antiguo |
| `get_traceability` | Trazabilidad: quien aprobo, corrigio o deshizo que, cuando, sobre que archivos y si fue en bloque |
| `get_review_index` | Indice de lo que la IA ya reviso, sin imagenes ni gastar otra mirada: un renglon por mosaico |
| `get_statistics` | procesamiento (etapas y camaras), especies (distribucion), actividad (por hora), revision (propuestas), rendimiento (aciertos y errores de MegaDetector y SpeciesNet) |
| `generate_chart` | Una grafica (PNG) que la persona ve en el chat |
| `export_results` | Exporta la tabla de identificaciones (CSV, una fila por recorte) |
| `list_generated_files` | Archivos generados de la campaña (tablas, informes, graficas y versiones editadas), del mas reciente al mas antiguo |
| `read_generated_file` | Lee un archivo generado (CSV, Excel, Markdown) o un adjunto de la persona (A-…) |
| `edit_generated_file` | Agrega, quita o cambia filas, columnas, valores o texto de un archivo generado o adjunto |
| `analyze_local_file` | MegaDetector y SpeciesNet sobre una foto o video que la persona adjunto (A-…) |
| `find_species` | Busca una especie, genero o familia (nombre comun o cientifico) en TODAS las campañas autorizadas, con los datos guardados: campaña, camara, archivo, fecha y quien la confirmo |
| `compare_campaigns` | Compara la composicion de especies con otra campaña (su carpeta debe estar autorizada) |

## Acciones de la aplicación (55)

Se usan con `run_app_action`. «Con aprobación»: queda como propuesta hasta que una persona la acepta.

| Acción | Qué hace | Cómo se aplica |
|---|---|---|
| `ver_datos_campana` | Ficha de la campaña: camaras y si tienen ubicacion, sitios, instalaciones, fallas y reglas de analisis, con sus id | Consulta |
| `ver_opciones` | Valores que aceptan los formularios: protocolos, licencias, habitats, cebos, marcas, causas de falla, municipios | Consulta |
| `ver_historial` | Cambios, entregas, reportes y respaldos de la campaña | Consulta |
| `ver_tiempos` | Tiempo de trabajo de las personas y actividades validas | Consulta |
| `ver_tiempos_de_referencia` | Tiempos manuales con que se calcula el ahorro: categorias, tareas y mediciones | Consulta |
| `ver_especies_agregadas` | Especies que se agregaron a mano al diccionario | Consulta |
| `mostrar_pantalla` | Abre una pestaña de crAIX | De una vez |
| `cambiar_tema` | Modo claro u oscuro | De una vez |
| `cambiar_idioma` | Cambia el idioma de la pantalla, la ayuda y los informes de crAIX | De una vez |
| `ver_plantilla_informe` | Estilo, colores, lema y pie con que salen los informes, y los colores del logo | Consulta |
| `cambiar_plantilla_informe` | Cambia como salen los informes: colores de la organizacion, estilo, lema o pie | De una vez |
| `abrir_carpeta` | Abre en el explorador la carpeta de la campaña o una de adentro | De una vez |
| `exportar_entrega` | Entrega para el SiB Colombia, Darwin Core o Camtrap DP | De una vez |
| `exportar_tablas_analisis` | Excel para R: registros con su evento independiente, esfuerzo, IAR, matriz de deteccion 1/0/NA para ocupacion, sitios y curva de especies | De una vez |
| `crear_reporte_analitica` | Reporte de Analitica (web y tablas) | De una vez |
| `exportar_timelapse` | Archivo para abrir la campaña en Timelapse | De una vez |
| `crear_informe_ahorro` | Informe del tiempo ahorrado | De una vez |
| `descargar_medios` | Prepara un .zip con fotos y videos; el avance y la descarga quedan en Analitica | De una vez |
| `plantilla_ubicaciones` | Excel con las camaras de la campaña para llenar sus ubicaciones | De una vez |
| `actualizar_conservacion` | Consulta de nuevo el estado de conservacion de las especies en las fuentes de crAIX | De una vez |
| `iniciar_tiempo` | Empieza a contar el tiempo de una persona | De una vez |
| `pausar_tiempo` | Pausa el cronometro | De una vez |
| `seguir_tiempo` | Reanuda el cronometro | De una vez |
| `terminar_tiempo` | Termina el cronometro | De una vez |
| `agregar_tiempo` | Registra trabajo ya hecho | Con aprobación |
| `corregir_tiempo` | Corrige una sesion de trabajo | Con aprobación |
| `borrar_tiempo` | Borra una sesion de trabajo | Con aprobación |
| `editar_campana` | Datos generales de la campaña | Con aprobación |
| `editar_camara` | Nombre, marca, modelo, serie o notas de una camara | Con aprobación |
| `editar_instalacion` | Fechas y condiciones de una instalacion | Con aprobación |
| `editar_sitio` | Sitio de una camara (sin coordenada): localidad, municipio, notas, camara pareada | Con aprobación |
| `registrar_falla` | Periodo en que una camara no funciono | Con aprobación |
| `borrar_dato` | Borra una instalacion, un sitio, una falla o una camara de la ficha (no sus fotos ni videos) | Con aprobación |
| `confirmar_traslado` | Una camara cambio de sitio durante la campaña | Con aprobación |
| `resolver_coordenada` | Confirma o descarta una coordenada en conflicto o sugerida | Con aprobación |
| `cambiar_regla_analisis` | Reglas de Analitica: minutos entre encuentros, franjas horarias, exigir especies verificadas | Con aprobación |
| `restaurar_ficha` | Vuelve la ficha de la campaña a un respaldo | Con aprobación |
| `resolver_taxon` | Decide un nombre ambiguo en conservacion | Con aprobación |
| `quitar_campana_del_registro` | Quita una campaña de la lista de recientes; no toca su carpeta | Con aprobación |
| `agregar_a_lista` | Agrega una institucion, red o responsable a las listas del equipo | Con aprobación |
| `cargar_plantilla_sib` | Usa un Excel adjunto como plantilla oficial del SiB | Con aprobación |
| `cargar_lista_amenazadas` | Usa un archivo adjunto como lista nacional de especies amenazadas | Con aprobación |
| `programar_proceso` | Encadena varios pasos, SOLO cuando la persona pida que sigan solos («cuando termine X empiece con Y, apruebe todo e identifique», «haga todo hasta las sugerencias») | Con aprobación |
| `deshacer_ultima_decision` | Deshace la ultima decision de la persona en «Revisar» | Con aprobación |
| `rehacer_decision` | Rehace lo que la persona acaba de deshacer en «Revisar» | Con aprobación |
| `reabrir_especie` | Vuelve a dejar pendiente la especie de un recorte | Con aprobación |
| `recuperar_individuo` | Recupera un individuo que se habia quitado de un archivo | Con aprobación |
| `quitar_del_diccionario` | Quita una especie agregada a mano que nadie use | Con aprobación |
| `cambiar_pais_o_umbral` | Pais y puntaje minimo de SpeciesNet; recalcula lo que no esta confirmado | Con aprobación |
| `cambiar_sensibilidad` | Puntaje minimo de MegaDetector para los proximos procesamientos | Con aprobación |
| `agregar_medicion` | Mide cuanto tarda una persona sin crAIX | Con aprobación |
| `borrar_medicion` | Borra una medicion | Con aprobación |
| `calibrar_referencia` | Usa el promedio medido de una categoria | Con aprobación |
| `cambiar_referencia` | Cambia los tiempos manuales de referencia | Con aprobación |
| `referencia_estandar` | Vuelve a los tiempos de referencia de crAIX | Con aprobación |

## API local

Con crAIX abierto, todas las rutas HTTP están en http://127.0.0.1:8765/api/docs. Solo responde en el mismo computador.
