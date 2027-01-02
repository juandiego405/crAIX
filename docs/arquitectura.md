# Antecedentes de la arquitectura de crAIX

> **Documento histórico.** Para la versión 0.4.2 consulta el [atlas de arquitectura](atlas.md) y el [catálogo de código](catalogo-tecnico.md). SpeciesNet ya está integrado en Stage3Runner y SQLite es el almacén operativo de la campaña. Las propuestas de esta página reflejan etapas anteriores.

## Situación anterior

```
run_both.py
 ├─ subprocess → VideoClassifier.exe   (Etapa 1, MegaDetector)   lee DATA_FOLDER de variables de entorno
 └─ subprocess → SpeciesClassifier.exe (Etapa 2, SpeciesNet)     lee DATA_FOLDER de variables de entorno
                  ↑ se comunican solo por archivos: video_detections.json + ROI_animal_images/
```

* Dos ejecutables PyInstaller de varios GB, cada uno con su propio PyTorch, que se descomprimen y cargan
  el modelo en cada corrida.
* La carpeta de datos se configuraba con variables de entorno (`DATA_FOLDER`, `MODEL_PATH`…).
* Las rutas a los .exe estaban fijas en el código (`C:\Users\juand\...`).
* La vista de detección era una ventana suelta de OpenCV (`cv2.imshow`).
* Sin progreso, sin cancelación y sin resumen. `video_detections.json` se sobrescribía en cada corrida.

## Decisión: aplicación local con interfaz web (monolito modular)

```
crAIX.bat ─► python -m craix ─► FastAPI en 127.0.0.1 ─► navegador (interfaz)
                                   │
                                   └─ JobManager (hilo en segundo plano)
                                        └─ Stage1Runner ─► detection/ + storage/
                                        └─ (próximo) Stage2Runner ─► SpeciesNet
```

**Por qué no microservicios:** hay un solo usuario por equipo, todo corre en local y ambas etapas
comparten la GPU. Separarlas en servicios agrega puertos, procesos y coordinación sin ganar nada.
El código queda modular (`detection`, `storage`, `pipeline`, `api`), así que una etapa se podría
separar después si hace falta.

**Por qué no solo un .exe de consola:** la interfaz web da selección de carpeta, progreso, vista en vivo
y cancelación sin escribir una aplicación de escritorio. El servidor solo escucha en `127.0.0.1`, así que
no queda expuesto a la red.

**Empaquetado:** para el MVP se usa `instalar.bat` + `crAIX.bat` sobre un `.venv`. Es más rápido de
actualizar (cambiar un .py no exige recompilar 3 GB). Cuando el flujo esté estable se puede generar un
único `crAIX.exe` con PyInstaller (`--onedir`) desde `python -m craix`, sin cambiar el código.

## Qué se conservó de la lógica en producción

Todo el comportamiento de `video_classifier.py` está en `detection/video_analyzer.py` y `pipeline/stage1.py`:

* Hilo lector con cola (16) y salto dinámico de frames (3 → hasta 15; vuelve a 3 al ver un animal).
* 2 detecciones de animal para confirmar y 3 s de periodo de gracia para elegir el mejor ROI
  (confianza × área de la caja).
* Una persona vista en dos cuadros detiene el análisis (con uno solo se perdía el animal si era un error). Si ya se había confirmado un animal, el video queda con animales (marcado
  `con_persona`); si no, va a `people_videos`. En fotos, un animal junto a una persona sigue siendo fauna. La caja
  de «animal» que cae casi entera dentro de una persona (una mochila, por ejemplo) no cuenta, ni en fotos ni en videos. Solo personas →
  `people_images`. En Revisar se ven como «sin animales» con la marca «persona».
* El recorte se amplía 1.5×. El nombre sigue el formato `<video>_f<frame>_a1_<YYYYMMDD_HHMMSS>.jpg`. La fecha
  sale de `encoded_date` (MediaInfo) y, si falta, de la fecha de modificación.
* Mismas carpetas de salida y mismo esquema de `video_detections.json`.

Prueba de equivalencia con `Muestra/OTMIN046/05250012.MOV`: frame 24, confianza 0.938, caja
`[0.7234, 0.4111, 0.15, 0.125]` y fecha `2025-05-25T10:57:59`. Es idéntico al registro de
"Natalia segundo cambio procesado".

## Cambios de comportamiento (intencionales)

| Antes | Ahora | Motivo |
|---|---|---|
| `video_detections.json` se reescribía en cada corrida | Se agregan registros y se guarda después de cada video (escritura atómica) | Si se detiene o se cae el equipo, no se pierden los recortes ya hechos |
| Los registros solo en `video_detections.json`, reescrito entero | `_craix_datos.db` (SQLite) con el JSON como copia; todo pasa por `storage/detections_json.py` | Guardar rápido con miles de registros, resistir apagones y poder mover la campaña |
| Leer, cambiar y guardar los registros por separado | Una sola transacción por cambio (`update`), versión en la ficha de Analítica y un solo crAIX por campaña en cada equipo (`storage/escritor.py`) | Dos ediciones a la vez ya no se pisan: se guardan las dos o se avisa. No cubre dos equipos sobre la misma carpeta de OneDrive o de red. Detalle en [integridad.md](integridad.md) |
| Un video dañado quedaba «sin animales» | Se anota en `ilegibles` y se avisa | No perder fauna por un archivo cortado |
| Si el ROI fallaba, el video con animal no se movía | Se mueve a `detected_videos` igual | Evita que quede pendiente para siempre |
| Si ya existía un archivo con el mismo nombre en destino, se sobrescribía | Se agrega `_dup1` | No perder archivos |
| Imágenes: sin recorte | Recorte ROI también para imágenes (`image.save_roi`) | Así está en el flujo de la presentación; se puede desactivar |
| `cv2.imread` | `imdecode` | Soporta rutas con tildes en Windows |
| Se procesaban todos los videos de todas las cámaras y luego todas las imágenes | Por cámara: videos y luego imágenes | Progreso más claro por cámara |

## Vista en vivo

El análisis corre en la GPU un frame a la vez, igual que el VideoClassifier original. Se probó procesar varios
videos o frames en paralelo y era más lento que uno a uno en GPU.

La vista en vivo no toca ese flujo. El hilo del modelo solo deja una referencia al frame que acaba de analizar.
Otro hilo lo reduce, le dibuja las cajas y lo codifica a JPEG. El servidor lo envía de inmediato al navegador
como un flujo continuo (MJPEG, `/api/jobs/current/stream`) que se ve dentro del panel de la interfaz. Así se muestra
cada frame analizado, como hacía la ventana de OpenCV, sin que la interfaz tenga que pedir cuadro por cuadro.

## Revisión humana (`review/`)

* `review/service.py` lista lo que dejó la Etapa 1 y aplica las decisiones. Mantiene coherente
  `video_detections.json`, que es el contrato con la Etapa 2:
  * Una corrección a "sin animales" quita el registro y mueve el recorte a `ROI_descartados`.
  * Una corrección a "con animales" guarda el cuadro elegido como recorte y agrega el registro con
    `origen: revision_humana`, `revisor` y `megadetector_bbox: null` (cuadro completo).
  * Si falla la actualización del registro, el movimiento del archivo se deshace.
* `review/trace.py` escribe `revision_humana.csv`, que solo crece. El estado de cada archivo es su última fila.
* **Revisar mientras se procesa.** La Etapa 1 solo toca los archivos sin procesar (raíz de cada cámara), y la revisión
  solo toca los que ya están en `detected_*` / `no_animals_*`. El único archivo compartido es `video_detections.json`.
  Las dos partes lo modifican con `storage/detections_json.update()`: leen el archivo actual, aplican el cambio y lo
  guardan de forma atómica bajo un mismo bloqueo. La Etapa 1 ya no guarda una copia en memoria, así que no puede
  sobrescribir una corrección hecha a mitad de la corrida. Hay una prueba que verifica justo ese caso
  (`test_review_while_processing_keeps_corrections`).
* Los videos se reproducen tal cual en el navegador (H.264 en `.MOV` de Bushnell), con soporte para adelantar.

## Agentes (`agent/` y `mcp_server/`)

```
Claude Code ─stdio─► craix.mcp_server ─HTTP 127.0.0.1─► crAIX (/api/agent) ─► los mismos servicios de la interfaz
```

* **Un solo proceso escribe.** Los bloqueos de los registros y de los CSV son de hilo, no entre procesos. Por eso el
  servidor MCP no toca archivos ni carga modelos (no importa PyTorch): le pide todo a crAIX. Así la GPU la usa un solo
  proceso y la interfaz y el agente ven lo mismo al instante.
* `agent/api.py`: `op/…` son las operaciones del agente; `persona/…`, lo que solo decide una persona.
* `agent/proposals.py`: una propuesta no cambia nada hasta aplicarse. Al aplicarla llama a `ReviewService` y
  `SpeciesReview`, así que queda en los mismos CSV y se puede deshacer. Si el registro cambió desde que se
  propuso, queda `obsoleta`.
* `agent/triage.py`: prioridades por reglas. `agent/evidence.py`: cuadros, mosaicos, recuadros y MegaDetector a pedido.
* `agent/campaign.py`: trabajos persistentes. Usan `JobManager` y `Stage3Runner`; no reimplementan etapas.
* `chat/`: el chat integrado. Llama en el mismo proceso a las herramientas de `mcp_server/server.py`, así que las reglas son
  unas solas. `providers.py` tiene un adaptador por IA; `service.py`, la conversación (un hilo y eventos por SSE); `keys.py`,
  la clave en el Administrador de credenciales de Windows. La IA no tiene acceso a las rutas `persona/…`.
* `chat/terminal.py` y `chat/claude_cli.py`: la modalidad con suscripción abre el programa oficial `claude` en una consola real
  (ConPTY) y la muestra con xterm.js por WebSocket. crAIX no lee sus credenciales ni interpreta la pantalla, y le quita del entorno
  las variables que harían cobrar por API. Solo puede abrir `claude`, con argumentos fijos, y solo desde la página de crAIX.
* `GET /api/actividad`: lo que hizo el agente y el trabajo visible. `agentlive.js` lo consulta y mueve la pantalla; no usa la IA.
* Lo propio de esta capa vive en `<carpeta madre>/_craix_agente/`. Borrarla no afecta los resultados.

## Interfaz

La barra superior y las pestañas quedan fijas, y el contenido ocupa exactamente el alto de la pantalla. El visor se
ajusta con *container queries*, `width: min(100cqw, 100cqh·16/9)`, para mantener 16:9 sin desbordar. El detalle de
la corrida (tabla por cámara, último recorte y registro) se abre en una ventana aparte (`<dialog>`).

## Siguientes pasos sugeridos

1. **Etapa 2 dentro de crAIX:** `pipeline/stage2.py` llamaría a `speciesnet` como librería (lo mismo que
   `speciesNetProcessor.py`) reutilizando el `JobManager`, el progreso y la interfaz. Después se puede
   eliminar `run_both.py` y los dos .exe.
2. Modelo propio YOLO como detector alternativo (los pesos `yolo11m_mineros_v*` existen pero no se usan
   en el código actual).
3. Consecutivo automático y registro en Google Sheets. En la presentación aparece, pero no está en estas
   carpetas; habría que traerlo del componente que lo hace hoy.
4. Decodificación de video por hardware (NVDEC) si la lectura del video pasa a ser el cuello de botella en GPU alta.
