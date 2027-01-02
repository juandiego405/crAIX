<p align="center"><img src="docs/craix_logo.png" width="220" alt="crAIX"></p>

# crAIX: cámaras trampa con IA

**Español** · [English](README.en.md)

**Versión 0.4.2** · Código abierto ([GPL-3.0](LICENSE)) · Español, inglés, portugués y francés · Funciona sin internet

crAIX lleva una campaña de fototrampeo desde las tarjetas de memoria hasta el informe: detecta y cuenta los animales, sugiere la especie, guía la revisión
humana y calcula esfuerzo, eventos independientes, abundancia relativa, actividad y matrices de detección. Es para biólogos y equipos de monitoreo, sin programar.

El procesamiento principal se ejecuta en el equipo. Las opciones de IA remota pueden enviar texto e imágenes al proveedor elegido.

**[Explorar la arquitectura](docs/atlas.md)** · [Catálogo de código, API y MCP](docs/catalogo-tecnico.md) · [Auditoría técnica](docs/auditoria-arquitectura.md)

Autor: [Juan Diego Sánchez Cardona](https://www.linkedin.com/in/juan-diego-s%C3%A1nchez-cardona-973844229/), ingeniero mecatrónico del área de Tecnología de Mineros Aluvial S.A.S. BIC. Desarrollado con la colaboración del área de Ecosistemas de la compañía.

## Qué hace

| Etapa | Qué hace crAIX | Qué decide la persona |
|---|---|---|
| 1. Procesar | MegaDetector separa animales, personas y vacíos en videos y fotos, sigue a cada animal y cuenta individuos | – |
| 2. Revisar | Muestra cada archivo con su recuadro | Aprueba, corrige, dibuja el animal que faltó |
| 3. Identificar especies | SpeciesNet propone la especie con geocerca por país; «Se parece a…» sugiere según lo que usted ya confirmó | Acepta o corrige |
| 4. Resumen | Videos con el recuadro y el nombre de cada animal; un modelo multimodal local (Qwen3.5 4B) mira los videos y sugiere el comportamiento | Confirma las conductas |
| Analítica | Esfuerzo, eventos, abundancia, actividad, mapas, informes y entregas | Escribe fechas de instalación y criterios |
| Trazabilidad | Línea de tiempo de quién decidió qué, con deshacer y rehacer | – |

### Análisis ecológico incluido

Detalle y fórmulas en [`docs/analitica.md`](docs/analitica.md).

- **Esfuerzo de muestreo**: días-cámara (noches-trampa) y días-estación, descontando fallas. Nunca se deduce de la primera y la última foto.
- **Eventos independientes**: 30 minutos por defecto; el intervalo se cambia (por ejemplo a 60) y se compara el resultado con distintos umbrales. Encadenado o anclado.
- **Abundancia relativa (IAR o RAI)**: eventos por 100 días-cámara, de la campaña y de cada sitio.
- **Matriz de detección 1 / 0 / NA** por especie, sitio y ocasión, para modelos de ocupación. Un 0 exige cámara funcionando y todo revisado. También la ocupación ingenua.
- **Riqueza y curva de especies**: acumulación, rarefacción, cobertura y números de Hill.
- **Patrones de actividad**: horario y fase diurna, crepuscular o nocturna según la altura real del sol.
- **Tablas para R y Excel**: un solo archivo con registros (cada uno con su evento), eventos, esfuerzo, IAR, matriz, covariables de sitio y curva de especies.
- **Corrección del reloj**: si una o varias cámaras quedaron con la fecha mal, se escribe qué marcaban y qué hora era, y se corrigen todas a la vez. crAIX avisa
  cuando la fecha de una cámara no va con las demás. La hora original se conserva.
- **Entregas**: plantillas del SiB Colombia, Darwin Core Archive, Camtrap DP (el estándar que aceptan GBIF y camtrapR), Timelapse, informes y fotos.

### Análisis de comportamiento en video, en su equipo

crAIX incluye un **modelo multimodal local**, [Qwen3.5 4B](https://huggingface.co/Qwen/Qwen3.5-4B), que mira los videos y sugiere qué hace cada animal. Se ejecuta
con [llama.cpp](https://github.com/ggml-org/llama.cpp) en el propio computador: no cuesta, no necesita internet y los videos no salen del equipo.

- **Conductas que sugiere:** lleva algo en la boca, con cría, interactúan, come o bebe, busca en el suelo, corre, en rama o tronco, vuela, se rasca, acicala o
  marca, mira a la cámara, varios animales y se desplaza. Además escribe una descripción corta.
- **Una persona decide:** todo queda como sugerido hasta que alguien lo confirma o corrige. Se descarga en una tabla CSV.
- **Se instala por defecto** en Windows: viene en el instalador, y `instalar.bat` lo descarga (3,4 GB, una vez).
- **Para un análisis más fino**, INGA describe un video por momentos con la IA que usted conecte.

Qué tan bien acierta, qué memoria necesita y cómo funciona: [`docs/comportamiento.md`](docs/comportamiento.md).

### INGA, el auxiliar biólogo (opcional)

<img src="src/craix/api/static/inga.svg" width="96" align="right" alt="INGA">

INGA es el agente de IA de crAIX. Mira lo dudoso, propone correcciones, maneja crAIX por usted y prepara informes. **INGA propone y una persona decide.** Se
conecta con su cuenta de Claude o ChatGPT, o con un modelo local para que ninguna imagen salga del equipo. También se puede usar crAIX desde Claude, ChatGPT u
otro programa compatible con MCP.

## Preguntas frecuentes

**¿Necesita una tarjeta gráfica?** No, pero ayuda mucho. Con una NVIDIA usa la GPU; sin ella usa el procesador. De referencia, en un portátil (Core i7-13620H, RTX 5060), MegaDetector tarda unos 0,06 segundos por foto con la tarjeta y unos 2 segundos sin ella: cerca
de 1.700 fotos por hora solo con procesador. Un video equivale a varias decenas de fotos.
Se puede dejar trabajando de noche: si se detiene, sigue donde iba, y se puede revisar mientras procesa.

**¿Las fotos van a la nube?** Detección, conteo, SpeciesNet, memoria visual y Analítica procesan los datos localmente. Comportamiento ofrece un motor local y opciones remotas. Al elegir una IA remota para INGA o comportamiento, el proveedor puede recibir texto, adjuntos, cuadros o mosaicos. La sincronización de la carpeta de campaña depende de la configuración del equipo. Consulte los [límites de confianza](docs/atlas.md#limites).

**¿Pueden trabajar varias personas?** Sí, de tres formas:

- En el mismo computador, con varias ventanas: nadie pisa lo que otro decidió.
- Por turnos sobre una carpeta de OneDrive, servidor o NAS: mientras un computador edita, los demás ven quién es y solo miran. Así no se daña la base.
- A la vez, repartiendo las cámaras: cada persona con su propia carpeta de campaña.

No hay edición simultánea de una misma campaña desde varios computadores, ni servidor central o versión web. Ver [`docs/integridad.md`](docs/integridad.md).

**¿Aprende de mis correcciones?** Sí, en cada equipo y sin internet: «Se parece a…» recuerda los animales que usted confirmó y sugiere la especie en los
parecidos, incluso especies que SpeciesNet no conoce. No reentrena SpeciesNet: reentrenarlo con pocas fotos de un solo lugar suele empeorarlo en otros. Ver
[`docs/lector.md`](docs/lector.md).

**¿Funciona en Linux o macOS?** En Windows 10 y 11, sí, completo. En Linux es **experimental**: `bash instalar.sh` (con `--cpu` si no hay NVIDIA) y luego
`.venv/bin/python -m craix`. En Ubuntu 22.04 con procesador se instaló, procesó una campaña de prueba y pasó casi todas las pruebas automáticas. Ahí no están el análisis
de comportamiento local ni la terminal de Claude Code. En macOS no se ha probado.

**¿Qué no hace?** No calcula densidad ni ocupación corregida por detectabilidad: entrega las tablas para hacerlo en R. No reconoce individuos. No publica datos por su
cuenta.

**¿En qué idiomas está?** Español, inglés, portugués y francés: pantalla, ayuda, nombres de especies e informes. Se cambia arriba a la derecha o pidiéndoselo a
INGA, que conversa en el idioma en que le escriban. Las traducciones se hicieron con ayuda de IA: si ve un error, avísenos.

## Instalación

**Requisitos:** Windows 10 u 11 de 64 bits y unos 20 GB libres en disco. Recomendado: 16 GB de memoria y una tarjeta NVIDIA.

**Con el instalador.** Trae los modelos: no hay que instalar Python ni descargar nada más. Pídalo al autor.

**Desde el código.** Necesita Python 3.10.

1. Descargue [`md_v5a.0.0.pt`](https://github.com/agentmorris/MegaDetector/releases/download/v5.0/md_v5a.0.0.pt) y póngalo en `models/`.
2. Ponga el clasificador de [SpeciesNet](https://github.com/google/cameratrapai) v4.0.3a (`always_crop_99710272_22x8_v12_epoch_00148.pt`) en `models/speciesnet/v4.0.3a/`.
   Los demás archivos de esa carpeta ya vienen aquí.
3. Doble clic en **`instalar.bat`**. Queda el ícono **crAIX** en el Escritorio y, de último, se descarga el modelo de comportamiento (3,4 GB). Si se corta, ejecútelo
   otra vez y sigue donde iba. Para no instalarlo, defina antes `CRAIX_LIGERO=1`.

Instalación manual equivalente:

```bat
py -3.10 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install -e . --no-deps
.venv\Scripts\python -m craix.comportamiento
.venv\Scripts\python -m craix
```

## Primeros pasos

1. Abra crAIX y elija la **carpeta madre**: la que tiene una subcarpeta por cámara.
2. Pulse **Iniciar detección**.
3. Siga las pestañas en orden: Revisar, Identificar especies, Resumen y Analítica.

El botón **?** abre la ayuda completa, con buscador y ejemplos.

## Documentación

| Documento | Contenido |
|---|---|
| **[Todo lo que hace crAIX](docs/funciones.md)** | Lista completa de funciones, y lo que no hace |
| [crAIX y otras herramientas](docs/comparacion.md) | Comparación con AddaxAI, Timelapse, Camelot y Wildlife Insights |
| [Manual de uso](docs/uso.md) | Cada etapa paso a paso, archivos que crea y configuración |
| [Analítica](docs/analitica.md) | Esfuerzo, eventos, índices, mapas y exportación, con sus fórmulas |
| [INGA](docs/inga.md) y [chat](docs/chat.md) | Qué puede pedirle, cómo conectarla y cuánto consume |
| [Conectar otras IA](docs/mcp.md) | Claude, ChatGPT y otros clientes MCP |
| [Se parece a…](docs/lector.md) | Cómo aprende de sus correcciones |
| [Comportamiento](docs/comportamiento.md) | El modelo multimodal local: qué conductas reconoce, qué necesita y cómo acierta |
| [Trazabilidad](docs/trazabilidad.md) | Línea de tiempo y origen de cada dato |
| [Integridad](docs/integridad.md) | Cortes de luz, varias ventanas y carpetas compartidas |
| [Plantilla del SiB](docs/plantilla_sib.md) | Campos de la entrega para el SiB Colombia |
| [Entregar crAIX](docs/entrega.md) | Armar el instalador y restablecer campañas de prueba |
| [Referencia](docs/referencia.md) | Cada herramienta MCP y cada acción que INGA puede hacer |
| [Atlas de arquitectura](docs/atlas.md) | Diagramas, flujo de trabajo y enlaces al código |
| [Antecedentes](docs/arquitectura.md) | Decisiones técnicas de las primeras versiones |

## Para desarrolladores

```
src/craix/
├── detection/       MegaDetector, análisis de video, seguimiento y conteo
├── pipeline/        etapas, trabajos en segundo plano y recorridos
├── review/          revisión humana, deshacer y rehacer
├── species/         SpeciesNet, taxonomía y geocerca
├── lector/          memoria visual «Se parece a…»
├── comportamiento/  conductas en video con un modelo multimodal local (Qwen3.5 4B)
├── ecology/         esfuerzo, eventos, índices, mapas, SiB, Darwin Core y Camtrap DP
├── analytics/       tiempos de trabajo y ahorro
├── agent/, chat/    INGA: propuestas, permisos, informes y conversación
├── mcp_server/      herramientas para otras IA
├── storage/         base SQLite, movimientos, bloqueos y recuperación
└── api/             FastAPI e interfaz web
```

```bat
.venv\Scripts\python -m pytest              # pruebas, con datos ficticios y sin GPU
.venv\Scripts\python -m craix --no-browser  # servidor sin abrir navegador
```

La API queda documentada en http://127.0.0.1:8765/api/docs. Para proponer cambios o reportar fallas, vea [`CONTRIBUTING.md`](CONTRIBUTING.md). Para citar
crAIX, [`CITATION.cff`](CITATION.cff).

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
| Qwen3.5 4B (comportamiento) | Apache 2.0 |
| llama.cpp | MIT |
| Leaflet, markercluster, highlight.js, xterm.js, banderas, tipografía Inter | El archivo `LICENSE` de cada carpeta en `src/craix/api/static/vendor` |
| Municipios DIVIPOLA | `src/craix/ecology/data/LICENSE-divipola.txt` |
| Canto del paujil (Christoph Moning, iNaturalist 157636960) | CC BY 4.0, recortado y filtrado |

Los nombres y logos de crAIX, Mineros, Claude y ChatGPT son de sus titulares; la licencia del código no da derechos sobre esas marcas.
