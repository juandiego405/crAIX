# Módulo de Analítica de crAIX

Pestaña **Analítica** (después de «Resumen»). No reemplaza el flujo Procesar → Revisar → Identificar especies →
Resumen: lee lo que ese flujo deja en la carpeta madre y agrega esfuerzo, eventos independientes, mapa, especies y
conservación, calidad, reportes y exportación al SiB.

## Cómo usarlo

1. Abra la carpeta madre en «Procesar» y vaya a **Analítica → Mapa y cámaras**.
2. Complete la **ficha del muestreo**:
   * **Proyecto**: escriba la zona horaria (`America/Bogota`), porque crAIX no usa la del computador. Agregue también
     los responsables de campo (van a `recordedBy`) y la licencia.
   * **Estaciones**: cree una por sitio y agregue sus coordenadas, a mano o importando un CSV, GPX, KML o GeoJSON.
   * **Despliegues**: crAIX crea uno provisional por cada carpeta de cámara. Escriba la estación, la instalación, el
     retiro, las fallas y el desfase del reloj. Si la cámara se movió, use «Mover equipo»: se crea otro despliegue y
     el anterior conserva su ubicación y sus archivos.
3. Revise **Resumen**, **Eventos y esfuerzo**, **Actividad y comunidad** y **Calidad**. Al pulsar cualquier número,
   barra o celda se abren los registros que lo originan.
4. En **Especies y conservación** pulse «Actualizar fuentes». Solo se envían nombres científicos.
5. En **Reportes y exportación**:
   * genere el reporte;
   * cargue las plantillas oficiales del SiB;
   * exporte en uno de estos formatos: plantillas SiB, DwC-A o Camtrap DP.

Archivos que se crean en `<carpeta madre>/_craix_analitica/`:

| Archivo o carpeta | Contenido |
|---|---|
| `proyecto.json` | Ficha del muestreo (esquema versionado). |
| `respaldos/` | Una copia por cada cambio; restaurar es reversible. |
| `taxonomia_conservacion.json` | Resoluciones, evaluaciones, historial y cola de ambigüedades. |
| `manifiesto_cache.json` | Fechas y duración por archivo, para no releerlas. |
| `reportes/<fecha>/` | `reporte.html`, `instantanea.json` y `tablas.xlsx`. |
| `exportaciones/<fecha>_<tipo>/` | Paquetes, perfil de exportación y manifiesto local de evidencias. |

## Campaña, periodos y ubicaciones

* **La campaña nace con la carpeta madre.** Al elegirla en Procesar, crAIX muestra «Campaña: <nombre de la carpeta> ·
  N cámaras detectadas» con «Editar nombre». El nombre editado se guarda en crAIX (la carpeta en disco no cambia) y
  la campaña recibe un identificador permanente guardado en `<carpeta madre>/_craix_analitica/proyecto.json`. Al
  volver a abrir la carpeta se recuperan el nombre, las ubicaciones y las correcciones; los archivos nuevos se suman
  a la misma campaña. Las carpetas de resultados de crAIX (`_craix_*`, `ROI_*`, `detected_*`…) no cuentan como
  cámaras. El nombre de la campaña se ve en la barra superior en todas las etapas.
* **Datos de la campaña** (Analítica → Datos de la campaña): nombre, proyecto o red de monitoreo (agrupa campañas de
  distintos periodos sin mezclar sus registros), institución, responsable de campo, protocolo, objetivo, licencia,
  zona horaria (America/Bogota predeterminada, editable) y periodo declarado (opcional). Al preparar una entrega SiB
  solo se piden los datos que falten.
* **Tres periodos que no se mezclan:**
  * *Observado en archivos*: primera y última captura por cámara y de toda la campaña. Si una fecha sale de la
    fecha de modificación del archivo aparece como estimada.
  * *Operativo de cada cámara*: instalación y retiro escritos por una persona (con sus fallas). Es el que cuenta
    para días‑trampa: una cámara puede estar operativa días antes de su primera foto.
  * *Declarado*: el periodo oficial de la institución, si existe.
* **Hora de la cámara.** «Corregir la hora» (en Datos de la campaña) arregla varias cámaras de una vez: se escribe lo que
  marcaban y la hora real, y se ve cómo queda antes de guardar. También está en «Editar», una por una. Se conserva la hora
  original y los análisis usan la corregida. Vale para toda la instalación.
  * Aparece en Pendientes si una cámara tiene fechas futuras o anteriores a 2005, o si, habiendo tres cámaras o más, la suya
    se aparta más de 300 días de la fecha central de las demás. Solo avisa.
* **Ubicaciones.** crAIX lee el GPS de los archivos originales. Si las coordenadas de una cámara son consistentes
  (un solo sitio, radio de 150 m) la coloca en el mapa sola, guardando cuántos archivos la respaldan, entre qué
  fechas y un archivo de ejemplo (se ve al pulsar el punto). Nunca reemplaza una ubicación escrita por una persona.
  Si el GPS indica dos sitios en fechas distintas, la cámara queda como «Traslado por confirmar»: una persona elige
  si fue un traslado (escribe la fecha; se crean dos periodos y cada foto queda en el sitio de su fecha) o si fue un
  solo sitio.
* **Completar ubicaciones** (acción principal del mapa cuando falta GPS): tabla con una fila por cámara para pegar
  desde Excel Cámara, Este y Norte en CTM12 / Origen Nacional (EPSG:9377), o latitud/longitud. Acepta separadores de
  miles y coma decimal, y fechas día/mes/año. Cada fila muestra el punto resultante (también en el mapa de la
  derecha) y puede llevar el sitio, la instalación y el retiro. Cada fila se valida por separado.
* **Cobertura.** Cada indicador dice cuántas cámaras cubre: «Esfuerzo calculado para 7 de 10 cámaras», «Cámaras en
  el mapa 8 de 10». El inventario de especies sí usa las observaciones verificadas de todas las cámaras.
* **Entregas.** Cada informe y exportación guarda la fecha, los filtros, la versión de los datos, los criterios y
  los identificadores de las observaciones que la respaldaban.

## Datos de entrada y su significado

* **Recorte** = una fila de `identificacion_especies.csv`.
  * El campo `animal` numera recorridos dentro del archivo. No es una identidad biológica.
  * Seis recortes no son seis individuos.
* **individuos_video** = máximo de animales vistos a la vez en el archivo (revisado si una persona lo corrigió).
  * En un archivo con varias especies no se reparte entre taxones: queda pendiente.
  * Se informa aparte el máximo de recorridos solapados de cada taxón (derivado del modelo).
* **Observación** = archivo × taxón, solo con recortes aceptados o corregidos. `verificacion` dice quién: `persona`, `persona_e_ia`,
  `ia` o `sin_nombre`. Por defecto cuentan todos; con **Más filtros › Especie confirmada por › Solo personas**, lo demás queda
  pendiente: no cuenta como detección y en la matriz es NA, no 0. El filtro es de la especie, no de la revisión del archivo.
* **Fecha**: la fecha de captura más el desfase del reloj del despliegue, unida a la zona horaria.
  * Si la fecha sale de la fecha de modificación del archivo, queda marcada como **estimada**.
* **Manifiesto**: incluye todos los archivos originales, también los vacíos, las personas (según los registros de
  la Etapa 1), los errores, los sin procesar y los duplicados.
  * Un CSV importado no contiene ese universo, así que el esfuerzo queda «No calculable».

Identificadores estables:

| Prefijo | Qué identifica | Cómo se calcula |
|---|---|---|
| `MED-` | Archivo | hash de cámara/archivo |
| `REC-` | Recorte | hash de archivo/animal/recorte |
| `OBS-` | Observación | hash de archivo/taxón |
| `EPI-` | Episodio | reproducible dentro de una misma política |
| `EST-`, `EQ-`, `DSP-` | Estación, equipo, despliegue | aleatorios, creados una vez y guardados |

## Políticas (versionadas en `proyecto.json → politicas`)

* **Episodio independiente**: misma especie y misma estación o despliegue.
  * Umbral de 30 min, con 15 y 60 min como sensibilidad.
  * **Encadenado**: nuevo episodio si `inicio(siguiente) − fin(episodio) ≥ umbral`.
  * **Anclado**: nuevo episodio si `inicio(siguiente) − inicio(primero) ≥ umbral`.
  * Otra especie intermedia no corta el episodio. Una falla confirmada sí lo corta.
  * Las cámaras pareadas solo se integran si la estación lo indica.
* **Grupo**: máximo del conteo revisado por taxón entre los archivos del episodio. Nunca se suman máximos.
* **Ocasión**: N días (por defecto 1). Valores de la historia de detección:
  * 1 = especie verificada mientras la cámara figura funcionando, aunque en ese archivo falten otras por verificar.
  * 0 = la cámara funcionó al menos 12 h por día (ajustable en Encuentros → Historia de detección) y todos los archivos y
    especies de ese periodo están revisados, sin la especie. No prueba ausencia.
  * NA = no se sabe: menos horas, algo sin revisar, o un registro en un momento en que la cámara figura sin funcionar.
  * En ocasiones de varios días se exige el total: 7 días × 12 h = 84 h.
  * El filtro de revisión no cambia la historia: ocultar lo pendiente no lo da por revisado.
  * Con un CSV importado nunca hay ceros, porque no se conocen los archivos vacíos.
* **Registros en una falla**: siguen en el inventario, con aviso, pero no entran en encuentros, tasas, grupos, actividad,
  historia ni entrega SiB hasta corregir las fechas. Una falla sin inicio o sin fin no se descuenta.
* **Riqueza y números de Hill**: solo usan unidades completas (horas mínimas y todo revisado).
* **Actividad**: por eventos (por defecto) o por archivos.
  * Fase diurna, crepuscular o nocturna según la altura del sol (algoritmo NOAA).
  * Límite crepuscular de −6° (configurable).
  * Sin coordenadas se usan franjas declaradas, rotuladas como aproximación.

Todas las fórmulas, requisitos, denominadores y límites se ven en **Analítica → Fórmulas y métodos**
(`ecology/metrics.py → FORMULAS`).

## Coordenadas

* Formatos aceptados:
  * grados decimales, DMS y DDM;
  * hemisferios N/S/E/W/O;
  * coma decimal (con un analizador explícito);
  * UTM con zona, hemisferio y datum;
  * cualquier EPSG de PROJ, incluido EPSG:9377 (MAGNA-SIRGAS / Origen Nacional).
* Todo se normaliza a WGS84 (EPSG:4326) y se guarda el original, el CRS, la transformación, la fuente, la
  incertidumbre, el verificador y la vigencia.
* Casos que no se aceptan solos:
  * UTM sin zona, o un CRS desconocido, queda bloqueado;
  * 0,0 se rechaza;
  * una coordenada fuera de Colombia genera un aviso;
  * una coordenada distinta para la misma estación queda «en conflicto» hasta que una persona la confirme.
* El GPS de EXIF o QuickTime se propone, no se confirma solo. No hay OCR: si se usa, la coordenada queda como sugerencia.
* **Mapa base** (datos abiertos, se elige en el mapa):
  * **Satelital**: Sentinel-2 cloudless 2016 de EOX (licencia CC BY 4.0, uso comercial permitido con atribución). Es
    un mosaico de 2016–2017: no corresponde a la fecha del muestreo. Tiene 10 m por píxel: más cerca de una escala de
    unos 500 m se ve borrosa (crAIX amplía la última tesela real y lo avisa). No existe imagen satelital abierta y
    mundial más nítida; las versiones más recientes de EOX no permiten uso comercial.
  * **Capa propia** («Configurar mapa → Ortofoto o capa propia»): ortofoto de dron, IGAC o servicio de la empresa,
    como teselas XYZ (`https://…/{z}/{x}/{y}.png`) o WMS (dirección + capas). Se guarda en el proyecto y aparece
    primera en el selector. Use solo servicios que tenga derecho a usar.
  * **Mapa**: OpenStreetMap (ODbL).
  * **Sin fondo**: las cámaras quedan en su posición sobre fondo neutro.
  * Al mostrar el mapa solo se pide al proveedor el área visible; nunca se envían archivos ni registros. Sin
    conexión se avisa y las cámaras siguen en su posición.
* **Archivos de una cámara**: un clic en la cámara del mapa abre sus fotos y videos del despliegue y del periodo
  elegido en los filtros. Cada archivo se abre en un visor encima de ese panel, con el recuadro de cada animal y su
  especie (línea continua y ✓: verificada en «Identificar especies»; discontinua: propuesta del modelo). Al cerrar
  el visor se vuelve al panel; «‹ ›» o las flechas del teclado pasan al archivo anterior o siguiente.
* **Plantilla de coordenadas**: «Plantilla de coordenadas» explica cada columna (`camara`, `estacion`, `latitud`,
  `longitud`, `incertidumbre_m`, `notas`) y descarga un CSV con una fila por cámara; se llena y se carga con
  «Importar coordenadas». Las coordenadas se muestran y se escriben con coma decimal (7,602778), igual en la
  plataforma y en la plantilla; al escribir también se acepta el punto. Al importar se ve la coordenada actual de
  cada cámara al lado de la nueva y se elige si reemplazarla (la anterior y las que estaban en conflicto quedan en
  el historial como reemplazadas). Si Excel quitó la coma (76015 en vez de 7,6015) la fila se marca con ese aviso.
* **Ubicar una cámara**: en «Mapa y cámaras» se elige una cámara pendiente, se pulsa «Ubicar en el mapa» y se hace
  clic en el punto, o se escriben las coordenadas. crAIX crea la estación, la asigna al despliegue de esa cámara y
  calcula una incertidumbre aproximada según el zoom (unos 10 píxeles). Las fechas del despliegue siguen siendo un
  dato que escribe una persona.

## Interfaz

Cada página responde una pregunta en tres niveles: el resultado principal, los registros que lo sustentan (al
pulsar una barra, una fila o un número) y el método de cálculo, en desplegables o en «Métodos y fuentes».

* Barra lateral: Vista general, Mapa y cámaras, Especies, Encuentros y esfuerzo, Actividad, Pendientes, Reportes.
  Abajo quedan Métodos y fuentes y Configuración del proyecto.
* Filtros visibles: campaña, cámara y periodo. Estación, despliegue, especie y revisión están en «Más filtros»; los
  que estén activos aparecen como fichas que se pueden quitar.
* «Encuentro» es el nombre en pantalla del evento independiente: la definición y la fórmula no cambian.
* Tipografía Inter (licencia SIL OFL), incluida en crAIX para que funcione sin conexión.

## Fuentes externas (solo cuando se pulsa «Actualizar fuentes»)

| Fuente | Uso | Estado de fábrica |
|---|---|---|
| GBIF species match **v2** (`api.gbif.org/v2/species/match`) | Resolver el nombre. Lo difuso, los homónimos y los cambios de rango van a la cola de ambigüedades. | Disponible (pública). |
| Lista oficial MADS (Res. 0126 de 2024, IPT del SiB) | Categoría nacional. «No encontrada» ≠ LC. | Hay que descargarla o cargarla (DwC-A). |
| UICN Red List API v4 | Categoría global del alcance global. | **Deshabilitada**: requiere credencial y licencia válida para uso empresarial (p. ej. IBAT). |
| Species+ / CITES | Apéndice de comercio (no es amenaza). | **Deshabilitada**: requiere credencial. |

Para habilitar UICN, defina la variable de entorno `IUCN_API_TOKEN` y ponga
`analitica.uicn.licencia_confirmada: true` en `settings.yaml`, solo si existe esa licencia. El formato de la
cabecera (`formato_cabecera`) y la caché (`permite_cache`) se ajustan según los términos vigentes. Sin credencial
no se hace ninguna consulta.

## Listas estándar (datos normalizados)

Los campos con un vocabulario conocido se eligen de una lista con búsqueda; no se escriben a mano.
El servidor rechaza un valor que no esté en la lista (un valor anterior que no se toca se conserva).

| Campo | Lista | Valor guardado |
|---|---|---|
| País | ISO 3166‑1 (tzdata `iso3166.tab`), con bandera (flag-icons, MIT) | código de 2 letras, p. ej. `CO` |
| Zona horaria | IANA (tzdata `zone1970.tab`), las del país primero, con su UTC | p. ej. `America/Bogota` |
| Licencia | las que aceptan GBIF y el SiB: CC0 1.0, CC BY 4.0, CC BY‑NC 4.0 | p. ej. `CC BY 4.0` |
| Protocolo de muestreo | lista de crAIX | texto de la lista |
| Hábitat | UICN, Habitats Classification Scheme v3.1, nivel 1 | texto de la lista |
| Cebo | Camtrap DP 1.0 `baitUse` | `none`, `scent`, `food`, `visual`, `acoustic`, `other` |
| Causa de falla, marca de cámara | listas de crAIX (la marca se toma del EXIF si está vacía) | texto de la lista |
| Departamento y municipio | DIVIPOLA (DANE, CC BY‑SA 4.0) | nombre + código DIVIPOLA en `divipola` |

Institución, proyecto o red y responsables de campo son **listas del equipo** (`config/catalogos.json`): se agregan
una vez desde el mismo selector y quedan disponibles en todas las campañas. Al guardar se usa la forma de la lista
aunque se escriba con otras mayúsculas, tildes o espacios. En un sitio con coordenadas se puede sugerir el municipio
(cabecera más cercana); es solo una sugerencia que una persona confirma.

## Registro de campañas (trazabilidad entre campañas)

Cada carpeta madre es una campaña con un id permanente (`PRY-…`, en `_craix_analitica/proyecto.json`). El registro
de todas las campañas abiertas en el equipo vive fuera de las carpetas de datos, en `config/campanas.json` (solo en ese equipo: no se sube a Git), y se ve en
Analítica → **Campañas**. Por campaña guarda:

* carpeta, nombre, proyecto o red e institución, y si la carpeta sigue disponible (o se movió, se restableció o se
  abrió después como otra campaña);
* avance por etapas (detección, revisión, identificación), leído de la propia carpeta;
* resumen del último análisis de la campaña completa (sin filtros): periodo observado, cámaras, especies,
  encuentros, días-cámara y la versión de datos;
* línea de tiempo de hitos: registro, avances, informes, entregas SiB y restablecer.

Una carpeta **movida** conserva su id. Una carpeta **copiada** con su Analítica (por ejemplo «Muestra - copia») recibe
un id nuevo y queda anotada como copia de la original. Restablecer una carpeta no la borra del registro: queda marcada
como restablecida, con la ruta de la copia comprimida. Quitar una campaña del registro no toca su carpeta.

## Lecturas del mapa

En **Mapa y cámaras** un selector cambia la lectura del mismo mapa:

* **Cámaras**: ubicar los equipos (como antes).
* **Detecciones por especie**: al elegir una especie, cada cámara toma el color de su tasa de encuentros por
  100 días‑trampa (encuentros independientes ÷ días activos × 100), en una sola gama de claro a oscuro con intervalos
  iguales (la leyenda muestra los rangos). El número dentro del punto son los encuentros verificados. Un círculo
  vacío es una cámara con esfuerzo conocido y revisión completa sin detecciones; gris es «sin dato» (faltan fechas de
  instalación o retiro, o la revisión está incompleta): ahí no se puede afirmar que la especie no estuvo. Si faltan
  las fechas, la cámara se muestra rayada con sus encuentros y la tasa se habilita al completarlas.
* **Especies registradas por cámara**: número de especies verificadas en cada cámara (sin contar identificaciones a
  familia u orden), para responder dónde se documentó mayor variedad.

Nunca se colorea el espacio entre cámaras: lo que ocurre entre ellas no se observó. La tasa describe la frecuencia de
detección; no estima cuántos individuos hay (la probabilidad de fotografiar depende, entre otras cosas, de dónde se
puso la cámara). Al pulsar una cámara se ve el dato completo («8 encuentros en 20 días activos»), las fechas, lo que
esté pendiente y el acceso a los encuentros y a sus fotos o videos.

## Plantilla de registros del SiB

crAIX llena los elementos obligatorios de la plantilla de registros biológicos 4.1 para eventos de muestreo:
`occurrenceID`, `basisOfRecord` (MachineObservation), `type` (MovingImage si el encuentro incluye video, StillImage si
solo fotos), `institutionCode` («Institución (SIGLA)»), `institutionID` (NIT, validado con su dígito de verificación),
`country`, `eventID`, `eventDate`, `scientificName` y `taxonRank`. Antes de preparar la entrega pide la sigla y el NIT si
faltan. Además llena `kingdom`/`phylum` para vertebrados, `rightsHolder` y `language` (es). Los datos de ubicación
(`decimalLatitude`, `decimalLongitude`, `geodeticDatum`, departamento y municipio) salen del sitio de cada cámara: sin
ubicación quedan vacíos. La plantilla de registros del SiB no tiene una columna para la categoría de amenaza; esa
información se consulta en la lista oficial y aparece en el informe de crAIX.

UICN y CITES no se usan: sus servicios exigen credencial y sus términos no permiten el uso comercial sin licencia.

## Plantilla de ubicaciones (Excel)

La tabla «Completar ubicaciones» y su plantilla de Excel tienen **las mismas columnas, en el mismo orden y con los
mismos nombres**: Cámara, Sitio, Este (m) y Norte (m) (o Latitud y Longitud, según el sistema elegido), Instalación,
Retiro e Incertidumbre (m). La campaña va en el título: en la tabla («Completar ubicaciones · campaña») y en la fila 1
del Excel (campaña, id y sistema de coordenadas). La columna «Revisión» de la tabla no es un dato: es lo que crAIX
comprueba antes de guardar.

**Descargar plantilla prellenada** trae lo que crAIX ya sabe: una fila por cámara, el sitio, la coordenada guardada
convertida al sistema elegido, las fechas e incertidumbre.

**Sitio** es la finca o localidad donde se instalaron las cámaras (en «Natalia segundo cambio», la finca Natalia).
Por defecto es el nombre de la campaña: la casilla «Sitio = nombre de la campaña» lo escribe en todas las cámaras, y
cualquier fila se puede cambiar a mano. Varias cámaras comparten el sitio, pero cada una conserva su propia coordenada
(nunca se unen en un solo punto). El sitio sale en el archivo del SiB como `locality`.
**Importar plantilla** llena la tabla (y cambia el sistema si la plantilla usa otro) para revisar antes de guardar.

Antes de guardar se revisa: coordenadas ilegibles, invertidas o fuera de Colombia; fechas ilegibles, retiro antes de
la instalación, fechas en el futuro, archivos de la cámara anteriores a la instalación o posteriores al retiro (no
contarían como encuentros); incertidumbre que no sea un número entre 1 y 10 000 m; cámaras repetidas; el mismo punto
en varias cámaras; plantilla de otra campaña. Con errores, el botón dice cuántas filas corregir y no guarda. Un sitio
escrito con otras mayúsculas, tildes o espacios se reconoce como el mismo sitio.

## Exportación

* **Evento de muestreo** = despliegue (`eventID`). Su padre (`parentEventID`) es la campaña.
* **Ocurrencia** = taxón en un episodio independiente (perfil «agregado»), o taxón en un archivo (perfil «por
  archivo», declarado como tal).
* `basisOfRecord = MachineObservation`.
* `country = Colombia` y `countryCode = CO` (convertido desde `COL`).
* `scientificName` lleva el binomio y `specificEpithet` el epíteto. Se conserva `verbatimIdentification`.
* `eventDate` es la captura con zona horaria; la fecha de revisión va en `dateIdentified`.
* `recordedBy` sale de los responsables de campo, nunca del revisor.
* `individualCount` va por taxón y ocurrencia; si no se puede deducir, queda pendiente.
* Las rutas locales no se publican: van en `manifiesto_evidencias_local.csv`.
* **Plantillas SiB**: se cargan desde el archivo oficial descargado de biodiversidad.co/recursos/plantillas-dwc
  (al revisar: Registros Biológicos v4.1 y Eventos de Muestreo v2.1).
  * crAIX lee sus hojas y encabezados reales y las llena conservando su formato (con openpyxl).
  * Sin plantilla, el resultado se rotula **BORRADOR**.
* **DwC-A**: `meta.xml`, `event.txt`, `occurrence.txt` y `eml.xml`. Se verifica la estructura al reabrir el paquete.
* **Camtrap DP 1.0.2**: `datapackage.json`, `deployments.csv`, `media.csv` y `observations.csv`.
  * Los despliegues sin fechas con zona horaria o sin coordenadas quedan fuera y se listan como bloqueantes.
* **Reportes › Exportar y descargar** reúne lo que sirve para otros programas:
  * **Tablas para R y Excel** (`tablas_analisis.xlsx`, `ecology/tablas.py`), con los filtros actuales y los mismos cálculos de
    la pantalla. Cada informe trae las mismas tablas en `tablas.xlsx`.

    | Hoja | Contenido |
    |---|---|
    | Registros | Una fila por especie y archivo, con su **evento** independiente, hora de la cámara, hora corregida y quién confirmó la especie |
    | Eventos | Inicio, fin, hora decimal (para `overlap` o `activity`), archivos y tamaño de grupo |
    | Esfuerzo | Horas y días-cámara por instalación, sin fallas |
    | IAR | Eventos por 100 días, de la campaña y por sitio, con los ceros |
    | Matriz | Especie × sitio × ocasión: 1, 0 o NA (para `unmarked`) |
    | Esfuerzo por ocasión, Ocasiones, Sitios | Covariables de detección, fechas, coordenadas, altura, hábitat y cebo |
    | Curva de especies | Rarefacción |

  * **Camtrap DP** con los filtros actuales. `classificationMethod`: `human` si una persona confirmó la especie en el registro,
    `machine` si solo la aceptó la IA, y vacío si no consta quién.
  * **Timelapse**: `timelapse_reconocimiento_crAIX.json` en la carpeta de la campaña (formato de salida de
    MegaDetector, el mismo de AddaxAI; rutas relativas a esa carpeta; videos con `frame_rate`,
    `frames_processed` y `frame_number` desde 0). Especie confirmada por una persona = confianza 1; aceptada por la IA = puntaje de SpeciesNet (0,5 si no lo hay). En Timelapse:
    Recognitions › Import recognition data.
  * **Fotos y videos (.zip)**: una carpeta por cámara; con animales, solo personas, sin animales o todos; con
    o sin recuadros y nombres de la especie. Los videos se vuelven a codificar (H.264 con audio si está
    `imageio-ffmpeg`; si no, MPEG-4 sin audio). Los originales no se tocan.
  * Cada visor (Revisar, Identificar especies, Resumen y el de Analítica) tiene **Descargar**: sale como se ve
    (con los recuadros y nombres marcados) o el original.
* Coordenadas generalizables (0,1° o 0,01°), con `dataGeneralizations` e `informationWithheld`.
* La validación local no es la aceptación oficial del SiB. Nada se publica automáticamente.

## Análisis avanzados

Ocupación con detectabilidad, similitud de comunidades, solapamiento de actividad, GLM/GLMM y densidad no se
calculan mientras la muestra no los justifique. Se necesitan varias estaciones y campañas, esfuerzo comparable y
covariables medidas; para densidad, además, reidentificación individual. crAIX lo indica en «Actividad y
comunidad» en vez de inventar resultados.

## Referencias

* Chao, A. et al. (2014). *Ecological Monographs* 84:45–67. Números de Hill, rarefacción y cobertura.
* MacKenzie, D. I. et al. (2002). *Ecology* 83:2248–2255. Ocupación y detectabilidad.
* Sollmann, R. et al. (2013). *J. Appl. Ecol.* 50. Límites de los índices de abundancia relativa.
* Iannarilli, F. et al. (2022). *Ecology and Evolution* e9408. Independencia de registros y sesgo en actividad.
* GBIF. Guía de buenas prácticas de fototrampeo · TDWG. Camtrap DP 1.0.2.
* SiB Colombia. Plantillas Darwin Core · MADS, Resolución 0126 de 2024 · NOAA Solar Calculator.
