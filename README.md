<p align="center"><img src="docs/craix_logo.png" width="220" alt="crAIX"></p>

# crAIX: cámaras trampa con IA

Software local para revisar los videos e imágenes de las cámaras trampa. Separa lo que tiene animales de lo
que no y recorta el animal (ROI) para la identificación de especie.
Autor: Juan Diego Sánchez Cardona — Mineros Aluvial S.A.S. BIC, Ecosistemas y Desarrollo Tecnológico. Código abierto, licencia [GPL-3.0](LICENSE).

> **Versión 0.1: Etapa 1 (detección y separación).** La Etapa 2 (SpeciesNet) se sigue ejecutando con
> `SpeciesClassifier.exe` mientras se integra a este proyecto.

---

## Uso diario

**Sin ventana de consola.** El acceso directo abre crAIX en segundo plano: primero sale una ventana con el ave girando mientras
carga y luego se abre el navegador.
MegaDetector se carga solo al abrir (arriba a la derecha pasa de «Cargando MegaDetector…» a
«● MegaDetector listo»), así «Iniciar detección» arranca de inmediato. Para cerrar crAIX use el botón ⏻
de la esquina superior derecha; si cierra el navegador, crAIX se apaga solo a los 3 minutos, pero nunca
mientras esté procesando, identificando especies o calculando recorridos. Los mensajes quedan en
`%LOCALAPPDATA%\crAIX\logs\crAIX.log`; para verlos en una consola abra `crAIX.bat`.

1. Doble clic en el ícono **crAIX** del Escritorio, o escriba "crAIX" en el menú Inicio. Se abre en el navegador
   (http://127.0.0.1:8765). La ventana del servidor queda minimizada en la barra de tareas: ciérrela para apagar crAIX.
   Si ya estaba abierto, el ícono solo vuelve a mostrar la interfaz.
2. **Carpeta madre**: clic en *Examinar…* y elija la carpeta que contiene una subcarpeta por cámara.
   También puede pegar la ruta. crAIX recuerda la última carpeta usada.
3. **Cámaras**: aparecen todas con lo que tienen pendiente. Desmarque las que no quiera procesar.
4. **Iniciar detección**. Verá cada video dentro de la ventana con las cajas de detección, el progreso por
   cámara, el último recorte y el registro.

Puede **detener** cuando quiera: el archivo en curso no se mueve y, al volver a iniciar, crAIX continúa
con lo pendiente.

### Conteo de individuos

En una manada (por ejemplo, pecaríes) crAIX no se queda con un solo animal:

- Recorre el video completo y **sigue a cada animal entre cuadros**. En la vista en vivo cada caja lleva su número
  (`animal #3`) y arriba se ve cuántos hay en el cuadro y el máximo visto a la vez.
- Guarda **un recorte por animal**: `…_a1_…jpg`, `…_a2_…jpg`, … El `a1` es el mejor recorte del video, el mismo
  que antes, así que la Etapa 2 sigue recibiendo su recorte principal.
- El **conteo** es el máximo de animales vistos a la vez en un mismo cuadro, y debe repetirse en al menos dos
  cuadros (criterio de número mínimo de individuos). Un animal que se tapa o sale y vuelve puede generar más
  recortes que individuos; por eso el conteo no es el número de recortes.
- En imágenes, cada caja es un animal.

Se ajusta en `settings.yaml`, sección `video` (`count_individuals`, `track_max_gap_seconds`, `track_min_hits`,
`count_min_frames`). Con `count_individuals: false` vuelve al comportamiento anterior (un recorte y se detiene tras
el periodo de gracia), que es más rápido.

Para no hacerlo lento, mientras el número de animales no cambia el análisis se espacia (de 1 de cada 3 cuadros
hasta 1 de cada 15) y vuelve a 1 de cada 3 apenas entra o sale un animal (`count_stable_frames`,
`count_max_skip_rate`). Un video de 30 s con un animal quieto pasa de unos 200 análisis a unos 55; en las manadas,
donde el conteo cambia todo el tiempo, se mantiene denso.

### Revisión humana (pestaña «Revisar»)

Después de procesar, una persona confirma o corrige lo que decidió el modelo:

1. Escriba su nombre en **Revisor** (queda en la trazabilidad).
2. Filtre por *Con animales* / *Sin animales*, estado (*Pendientes* por defecto) o cámara.
3. Para cada archivo, mire el video o la imagen y decida:
   - **Aprobar** (`A`): el modelo acertó. El archivo queda donde está. En los archivos con animales, antes de
     aprobar revise el campo **Individuos**: trae el conteo de crAIX y puede corregirlo con `−` / `+` o
     escribiendo el número (se marca en amarillo si difiere del modelo). A la derecha están los recortes de cada
     animal; al hacer clic en uno, el video salta al cuadro de ese recorte.
   - **Pasar a la otra carpeta** (`M`): el modelo se equivocó.
     - *Con animales → sin animales*: se quita de `video_detections.json` y su recorte pasa a `ROI_descartados`, así
       la Etapa 2 no lo clasifica.
     - *Sin animales → con animales*: pause el video en el cuadro donde mejor se vea el animal y pulse el botón. El
       cuadro queda congelado y usted **dibuja un recuadro alrededor de cada animal** (uno por individuo; con la ×
       de un recuadro lo quita y con `Retroceso` quita el último). A la derecha ve el recorte exacto
       que se guardará. Con **Enter** se guarda en `ROI_animal_images` y se agrega a `video_detections.json` para la
       Etapa 2, con el recuadro y el segundo del video. Cada recuadro queda como un recorte (`…_revision1_…`,
       `…_revision2_…`). El campo **Individuos** sigue al número de recuadros; si la manada es más grande que lo que
       alcanzó a marcar, escriba el total.
       **F** usa el cuadro completo y **Esc** cancela sin mover nada.
       El recorte sale del mismo cuadro que se está viendo, en resolución original.
   - **Reabrir** (`R`): deshace una decisión y deja el archivo pendiente otra vez. Para cambiar una decisión
     también puede volver a Aprobar o Mover; todas las decisiones quedan registradas.
   - **Deshacer** (`Z`): revierte su última decisión en la carpeta, y al pulsarlo otra vez la anterior, como el
     Ctrl+Z de cualquier programa. Deja todo como estaba: el archivo vuelve a su carpeta, el recorte vuelve a
     `ROI_animal_images` (o sale de ahí) y el registro de la Etapa 2 se restaura idéntico. Una aprobación en bloque
     se deshace de una vez. Solo revierte las decisiones de quien está revisando, y no actúa si otra persona ya
     decidió algo después sobre el mismo archivo. El deshacer queda como una fila más en la trazabilidad.
   - **Aprobar pendientes**: si confía en el modelo, revise a mano solo lo que quiera y apruebe el resto de una vez.
     Respeta los filtros de tipo y cámara, muestra el resumen antes de confirmar y nunca cambia lo que ya tiene
     una decisión.
   - `↑` / `↓` cambian de archivo (la lista acompaña al seleccionado) y la barra espaciadora pausa o reproduce.
   - **Velocidad** (1×, 1,5×, 2×, 3×, 4×) arriba del video, o con las teclas `−` y `+`. La velocidad elegida se
     recuerda y se aplica a cada video nuevo.

Cada decisión queda en **`revision_humana.csv`** en la carpeta madre. Ese archivo solo crece, no se reescribe.
Cada fila guarda fecha y hora, revisor, cámara, archivo, clasificación del modelo, decisión, clasificación final,
rutas antes y después, recorte, segundo del video elegido, comentario, y el conteo del modelo y el confirmado por
la persona. Si una corrección se deshace, quedan las dos filas.

**Retomar la revisión otro día.** Puede cerrar crAIX cuando quiera: cada decisión se guarda al instante en
`revision_humana.csv`, dentro de la carpeta madre. Al volver a abrirlo, crAIX vuelve a la última carpeta, a la pestaña
donde estaba, con el mismo nombre de revisor y en el último archivo que estaba mirando. Con el filtro *Pendientes*
solo aparece lo que falta. Si otra persona abre la misma carpeta en otro equipo, ve el mismo avance, porque está en
el CSV de la carpeta. Para revisar otra carpeta, use «Cambiar…»; al volver a la anterior, el avance sigue ahí.

**Se puede revisar mientras crAIX procesa.** Cada archivo aparece en «Revisar» apenas crAIX termina con él: la lista
se actualiza sola cada pocos segundos, sin interrumpir el video que se está mirando, y los archivos nuevos se
resaltan un momento. Desde cualquier pestaña, el indicador «Procesando…» muestra el avance y lleva a «Procesar».

El ícono ↻ junto a la carpeta madre vuelve a leer las cámaras y sus pendientes. crAIX también se actualiza solo
cuando se vuelve a su ventana, por ejemplo después de copiar videos nuevos.

### Etapa 3: identificación de especies (pestaña «Identificar especies»)

**Manadas y grupos:** cuando un video tiene varios individuos aparece la casilla «Aplicar a los N individuos
del video» (tecla T). Con ella marcada, la especie elegida se guarda en todos los individuos de ese video que
sigan pendientes; los que ya estaban verificados con otra especie se respetan. Se desmarca sola al pasar a
otro video.

Usa SpeciesNet (Google, licencia Apache 2.0) sobre los recortes de cada animal, con los nombres comunes en
español. Solo se habilita en las cámaras cuya revisión de la Etapa 2 está completa: así todo lo que se
clasifica ya fue confirmado como animal por una persona.

1. **País (geocerca)**: por defecto Colombia. Si la especie más probable no se espera en ese país (por ejemplo,
   un ciervo europeo), no se acepta como especie y se sube a familia u orden.
2. **Umbral de confianza** (0,30 a 0,95; por defecto 0,5): la especie se acepta si su probabilidad supera el
   umbral. Si no, se suman las probabilidades por género, familia, orden y clase, y se toma el primer nivel que
   lo supere (por ejemplo, «familia Pecarí» si duda entre los dos pecaríes). La taxonomía se llena hasta ese
   nivel. Si nada supera el umbral, queda como «animal sin identificar».
3. **Identificar especies**: SpeciesNet mira el recorte y otros momentos del mismo animal en el video, y promedia (`vistas_por_animal`, igual con o sin tarjeta
   gráfica para que el resultado no dependa del equipo; se elige en «Configurar identificación»). Cada predicción guarda con cuántos momentos se hizo.
   Como una persona ya confirmó que hay un animal, «en blanco» no cuenta como respuesta. Guarda las 5 mejores opciones. Cambiar
   el país o el umbral después no vuelve a correr el modelo: **Aplicar país y umbral** recalcula al instante.
4. **Verificación**: aparece el recorte (o el video en ese cuadro, con «Video»), la predicción, la taxonomía
   (clase, orden, familia, género, especie y nombre común) y las 5 mejores opciones con su probabilidad.
   - `A` (o Enter) acepta; `1`–`5` eligen una de las 5 opciones; también el desplegable **Especie**.
   - Si no es ninguna, escriba en el buscador el nombre común o científico. Sugiere especies de la taxonomía de
     SpeciesNet en español, sin importar tildes, con primero las que se esperan en el país.
   - Si la especie no existe ni en SpeciesNet ni en las sugerencias (por ejemplo, el paujil colombiano *Crax alberti*),
     use **＋ Agregar «…» al diccionario** desde el buscador o el botón **📖 Diccionario de especies**. Al escribir un
     género conocido se completan clase, orden y familia. La especie queda en `config/especies_agregadas.csv`, marcada
     como *agregada*, con quién y cuándo la agregó, y aparece desde ese momento en las sugerencias. En el diccionario
     se ven todas: las de SpeciesNet no se pueden quitar; las agregadas sí. Se guardan aparte de la taxonomía de
     SpeciesNet para que nunca se confundan con las originales y no se pierdan al actualizar el modelo.
   - `R` reabre; `↑`/`↓` cambian de recorte. **Aceptar predicciones pendientes** acepta de una vez las que el
     modelo sí identificó.
5. **Exportar tabla (CSV)** genera `identificacion_especies.csv`: una fila por recorte, unida a su cámara, video,
   fecha y hora de captura, duración, resolución, cuadro y segundo, número de individuos del video, las 5
   opciones del modelo, la taxonomía final, quién la verificó y cuándo.

Todo queda en `video_detections.json`, dentro de cada animal (`identificacion` → `modelo` y `revision`), y cada
verificación en `revision_especies.csv`. El modelo va en `models/speciesnet/v4.0.3a` (`info.json`, el
clasificador `.pt`, las etiquetas y la taxonomía en español, y la geocerca).

### Etapa 4: resumen (pestaña «Resumen»)

Muestra los **videos y fotos completos** (no los recortes) con el recuadro de cada animal y el nombre de su
especie encima: la verificada en la Etapa 3 o, si aún falta, la del modelo (recuadro punteado).

- **Recorrido del recuadro:** al abrir un video, crAIX vuelve a pasar MegaDetector sobre ese video cada 2
  cuadros (cada 4 sin GPU), sigue a cada animal y empareja cada recorrido con los individuos ya revisados.
  Mientras tanto aparece «Siguiendo a los animales con MegaDetector… %». Se calcula una sola vez por video
  (queda en `video_detections.json`) y de paso se adelantan los dos videos siguientes de la lista. Espera si
  la Etapa 1 está procesando, para no competir por la GPU.
- **Clic en un individuo:** se resalta y el video se reproduce desde que ese animal aparece.
- **Corregir:** cada individuo tiene su botón para cambiar la especie desde el resumen (5 mejores de
  SpeciesNet o búsqueda), con la opción de aplicarla a todos los individuos del video.
- A la izquierda: totales de la carpeta, conteo por especie (clic para filtrar) y la lista de archivos.
- Teclas: ↑/↓ archivo anterior/siguiente, espacio reproducir/pausar, B recuadros, L nombres, 1–9 resaltar
  un individuo.

### Pasos completados y orden de las etapas

Cada pestaña tiene un círculo con su número (1 Procesar, 2 Revisar, 3 Identificar especies, 4 Resumen) que se
vuelve **✓ verde relleno** cuando el paso está completo. Las etapas se abren en orden: «Revisar» en cuanto hay
archivos procesados (se puede revisar mientras el procesamiento sigue), «Identificar especies» cuando la revisión
no tiene pendientes y «Resumen» cuando todas las especies están verificadas; las demás se ven con un candado. Al
terminar cada etapa aparece el botón **Continuar a …**.

### Tablas de registro

La trazabilidad de la revisión, la de especies, el resumen de la Etapa 1, la tabla de resultados y el
diccionario se abren en una ventana de vista previa (con filtro). Desde ahí se descargan, si se quiere, en
**Excel (.xlsx)** o **CSV**; la descarga queda en la carpeta Descargas.

### Deshacer y rehacer

**Ctrl+Z** deshace y **Ctrl+Y** (o Ctrl+Shift+Z) rehace, en «Revisar» y en «Identificar especies» (verificar
especies, aceptar todas, quitar individuos repetidos, sacar videos).

Si en «Identificar especies» aparece un video o una foto sin animales, **✕ Sacar video** (tecla **X**) lo pasa a «sin
animales» y sigue con el próximo. El archivo no se borra, y lo que el agente proponía sobre él deja de preguntarse.

### Qué debe tener la carpeta madre

```
Cambio de cámaras/          <- carpeta madre (la que se elige)
├── OTMIN046/               <- una carpeta por cámara, con videos e imágenes mezclados
│   ├── 05160010.MOV
│   └── 05200004.JPG
├── OTMIN047/
└── ...
```

Formatos: `.mp4`, `.mov` y `.avi` para video; `.jpg`, `.jpeg` y `.png` para imagen.
Los archivos con nombre de recorte ROI (`…_f30_a1_20220207_023131.jpg`) que estén sueltos entre las fotos se
ignoran: son recortes de una corrida anterior, no capturas de la cámara. El registro avisa cuántos hay.

### Qué queda al terminar

```
Cambio de cámaras/
├── OTMIN046/
│   ├── detected_videos/        videos con animales
│   ├── no_animals_videos/      videos vacíos
│   ├── people_videos/          videos con personas y sin animales (instalación, retiro, paso de gente)
│   ├── detected_images/        fotos con animales (también si sale una persona con el animal)
│   ├── no_animals_images/
│   ├── people_images/
│   ├── ROI_animal_images/      un recorte por animal: <archivo>_f<frame>_a<n>_<fecha_hora>.jpg
│   └── ROI_descartados/        recortes que la revisión humana pasó a "sin animales"
├── _craix_datos.db             registros de la campaña (SQLite): lo que usa crAIX
├── video_detections.json       copia para otros programas: metadata de cada recorte (entrada de la Etapa 2 / SpeciesNet)
├── resumen_etapa1.csv          resumen por cámara de cada ejecución (abre en Excel)
├── revision_humana.csv         trazabilidad de la revisión humana (abre en Excel)
└── _craix_logs/                log completo de cada ejecución
```

Los registros se guardan en `_craix_datos.db`: cada cambio escribe solo lo que cambió y, si se va la luz, no queda a medias
(al volver a abrir la campaña se termina el movimiento que se cortó). `video_detections.json` se actualiza solo unos segundos
después; si otro programa lo modifica, crAIX vuelve a leerlo. Una campaña anterior se convierte con el primer cambio y su JSON
original queda en `_craix_respaldos`. La carpeta de la campaña se puede mover o renombrar sin perder las revisiones.

Un archivo dañado o cortado **no cuenta como «sin animales»**: se queda en la carpeta de su cámara y aparece en «Cámaras», con
el motivo y el botón **Reintentar**.

`video_detections.json` conserva el mismo formato que usa hoy `SpeciesClassifier.exe` (`roi_detection` es el
recorte principal), así que la Etapa 2 funciona sin cambios. Además cada registro trae `animales` (todos los
recortes, con los cuadros en que se vio cada animal) y `conteo` (`individuos_modelo`, y `individuos_revisado`
cuando una persona lo confirma).

El plan para llenar la plantilla de eventos de muestreo del SiB Colombia está en `docs/plantilla_sib.md`.

---

### Ayuda

El botón **?** abre el Centro de ayuda: buscador, artículos, prácticas, solución de problemas y un recorrido por la pantalla. **F1** muestra al lado la
ayuda de la pestaña actual y **Ctrl+K** abre el buscador. Funciona sin internet y sin el agente.

Los artículos están en `src/craix/api/static/ayuda_articulos.md` (texto simple, se edita sin tocar código), las funciones que se señalan en pantalla en
`ayuda.json` y el recorrido en `ayuda_recorrido.json`. `tests/test_ayuda.py` avisa si se cita un botón, un texto o un tema que no existe. El agente
responde con esa misma guía.

## Instalación (una vez por equipo)

Requisitos: Windows 10/11, **Python 3.10** y, de preferencia, GPU NVIDIA (sin GPU funciona en CPU, más lento).

1. Copie el modelo `md_v5a.0.0.pt` en `models/` (ya viene copiado en esta carpeta).
2. Doble clic en **`instalar.bat`**: crea el entorno `.venv` e instala las dependencias (PyTorch con CUDA 12.8,
   MegaDetector, OpenCV, FastAPI).
3. Al terminar, `instalar.bat` crea el acceso directo **crAIX** (con el ícono del ave) en el Escritorio y en el menú
   Inicio. Si se borra, se vuelve a crear con `crear_acceso_directo.bat`.

Instalación manual equivalente:

```bat
py -3.10 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install -e . --no-deps
.venv\Scripts\python -m craix
```

## Configuración

Todo está en [`config/settings.yaml`](config/settings.yaml). **No se usan variables de entorno.**

| Parámetro | Valor | Qué hace |
|---|---|---|
| `detector.confidence_threshold` | 0.5 | Confianza mínima de MegaDetector |
| `video.initial_skip_rate` / `max_skip_rate` | 3 / 15 | Salto dinámico de frames: acelera los videos vacíos |
| `video.detections_to_confirm` | 2 | Detecciones de animal para marcar el video como "con animales" |
| `video.grace_period_seconds` | 3 | Tiempo extra para buscar el mejor recorte después de confirmar |
| `image.save_roi` | true | También recorta el animal en imágenes |
| `roi.scale_factor` | 1.5 | Margen del recorte alrededor de la caja |
| `server.port` | 8765 | Puerto local (si está ocupado, usa el siguiente libre) |

## Operar y revisar con un agente (opcional)

Un agente de IA (por ejemplo, Claude Code) puede procesar campañas, buscar animales omitidos, revisar conteos y especies y
preparar reportes, conversando en la consola. Se conecta por un servidor MCP. El agente **propone** y una persona
aprueba, en el botón **IA** de la barra superior (`http://127.0.0.1:8765/agente`) o en la misma consola. Sin agente,
crAIX funciona igual que siempre y 100 % local. Con agente, las imágenes que mira salen hacia su proveedor.

Conexión, permisos y ejemplos: [`docs/mcp.md`](docs/mcp.md).

También se puede conversar sin salir de crAIX, con el botón **Chat**: con su suscripción de Claude (Claude Code en una terminal
integrada), con una clave de API (pago por uso) o con un modelo local de Ollama. Lo que haga el agente se ve en vivo en la pantalla.
Vea [`docs/chat.md`](docs/chat.md).

**Analizar comportamiento** (pestaña Resumen) sugiere qué hace cada animal en los videos, en este equipo o con Claude o ChatGPT:
[`docs/comportamiento.md`](docs/comportamiento.md).

## Entregar como programa (sin código fuente)

Para entregar crAIX a otra entidad (por ejemplo, para pruebas) sin entregar el código:

1. En este equipo, con crAIX ya instalado (`instalar.bat`), haga doble clic en **`empaquetar.bat`**. Tarda entre 10 y 20
   minutos. Se construye fuera de OneDrive, en `C:\Users\<usuario>\crAIX_entrega_<versión>`, para que OneDrive no intente
   sincronizar varios GB mientras se escriben. Todo el detalle queda en `empaquetado.log` (en la carpeta del proyecto).
2. Se arma en `en_preparacion` y ahí mismo corre `crAIX.exe --verificar`, sin internet. Solo si pasa se convierte en la entrega:
   si algo falla, la anterior queda intacta. Para otra carpeta de salida, defina antes `CRAIX_DIST`.
3. Resultado:
   - `crAIX_entrega_0.4.2\crAIX\`: el programa completo (`crAIX.exe`, `config\`, `models\` y `LEEME.txt`). Se puede entregar esa
     carpeta tal cual.
   - `crAIX_entrega_0.4.2\instalador\`: si tiene **Inno Setup 6** instalado (gratuito), queda `crAIX_Setup_0.4.2.exe` más sus
     archivos `.bin`. Hay que entregar todos los archivos de esa carpeta juntos. Instala sin permisos de
     administrador, crea el ícono en el Escritorio y en el menú Inicio, y aparece en «Agregar o quitar programas».

El paquete pesa unos 3 a 5 GB, casi todo por PyTorch con CUDA. El equipo que lo recibe no necesita Python, internet
ni CUDA, solo el driver de NVIDIA (sin GPU funciona en CPU). No se incluye ningún `.py` de crAIX, solo bytecode
compilado. Eso protege frente a una lectura casual, pero no frente a una descompilación experta; si hace falta más
protección, el siguiente paso sería ofuscar (por ejemplo, PyArmor). Tampoco se incluyen las pruebas ni
`restablecer_prueba`. Al actualizar con el instalador se conserva `config\settings.yaml` del usuario.

## Para desarrolladores

```
crAIX/
├── crAIX.bat / instalar.bat     lanzadores para el usuario final
├── crear_acceso_directo.bat     acceso directo en Escritorio y menú Inicio
├── empaquetar.bat               genera el programa para entregar (sin código) e instalador
├── packaging/                   receta de PyInstaller, instalador Inno Setup y LEEME para quien recibe
├── assets/craix.ico             ícono de la aplicación
├── config/settings.yaml         configuración
├── models/                      pesos de los modelos (no se versionan)
├── src/craix/
│   ├── __main__.py              `python -m craix`: levanta el servidor y abre el navegador
│   ├── config.py, paths.py, logging_setup.py
│   ├── detection/               MegaDetector, análisis de video (salto dinámico + periodo de gracia), dibujo
│   ├── storage/                 carpetas, movimiento de archivos, metadata (fecha/hora), recortes ROI
│   ├── pipeline/                Etapa 1, estado del trabajo, ejecución en segundo plano, monitor de recursos
│   ├── review/                  revisión humana: aprobar / rectificar y trazabilidad (CSV)
│   └── api/                     FastAPI + interfaz web (static/)
├── tests/                       pruebas con detector falso (no requieren GPU)
└── docs/arquitectura.md         decisiones de arquitectura y siguientes pasos
```

```bat
.venv\Scripts\python -m pytest              # pruebas
.venv\Scripts\python -m craix --no-browser  # servidor sin abrir navegador
```

La API queda documentada en http://127.0.0.1:8765/api/docs.

### Repetir pruebas: `restablecer_prueba.bat`

Deja una carpeta madre ya procesada como recién llegada de campo. Devuelve los videos e imágenes de
`detected_*` / `no_animals_*` a la raíz de cada cámara y borra lo que generó crAIX (recortes ROI,
`video_detections.json`, `predictions.db`, resumen, logs y trazabilidad de las revisiones) y toda la Analítica de
esa carpeta (`_craix_analitica`: campaña, ubicaciones, instalaciones, reportes y entregas). La carpeta queda con su
estructura original: solo las carpetas de cámara con sus videos e imágenes. Antes de borrar la Analítica guarda una
copia comprimida fuera de la carpeta de datos, en `crAIX\respaldos_restablecer`. Los videos e imágenes originales nunca se borran. Antes de hacer cambios muestra la lista de lo que va a borrar.
Al abrirlo se elige qué restablecer:

* **Todo el proceso**: lo anterior.
* **Solo las especies**: quita las predicciones de SpeciesNet, las especies confirmadas, lo que el agente hizo con ellas y el análisis de
  comportamiento, para repetir desde «Identificar especies». Conserva la detección, los recortes, la revisión de detecciones, los individuos
  agregados o quitados y la Analítica. Deja una copia comprimida en la misma carpeta de respaldos.

Ninguna de las dos borra lo que aprendió el lector («Se parece a…»), que está en su usuario de Windows.
Úselo solo sobre copias de prueba, no sobre una carpeta de producción ya validada.

## Licencia

Copyright (C) 2026 Juan Diego Sánchez Cardona.

crAIX es software libre bajo la [Licencia Pública General de GNU, versión 3](LICENSE) o posterior (`GPL-3.0-or-later`). Se puede usar,
estudiar, modificar y compartir, también con fines comerciales. Quien distribuya una versión modificada debe entregar su código con esta misma
licencia. Se ofrece sin garantía.

Componentes de terceros, cada uno con su propia licencia:

| Componente | Licencia |
|---|---|
| MegaDetector | MIT |
| YOLOv5 (lo usa MegaDetector) | GPL-3.0 |
| SpeciesNet | Apache 2.0 |
| Leaflet, markercluster, highlight.js, xterm.js, banderas, tipografía Inter | El archivo `LICENSE` de cada carpeta en `src/craix/api/static/vendor` |
| Municipios DIVIPOLA | `src/craix/ecology/data/LICENSE-divipola.txt` |
| Canto del paujil (Christoph Moning, iNaturalist 157636960) | CC BY 4.0, recortado y filtrado |

Los nombres y logos de crAIX, Mineros, Claude y ChatGPT son de sus titulares; la licencia del código no da derechos sobre esas marcas.
