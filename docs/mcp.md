# Operar crAIX con un agente (servidor MCP)

El servidor MCP de crAIX permite que un agente multimodal (Claude Code u otro cliente MCP) procese campañas, revise
detecciones, conteos y especies, y prepare reportes. MegaDetector y SpeciesNet siguen haciendo el trabajo masivo.
El agente solo mira lo dudoso.

Dentro de crAIX ese agente se llama **INGA**: [quién es](inga.md) y [cómo conversar](chat.md). Este documento es la parte técnica y usa «agente» para
cualquier IA conectada.

Es opcional. Si no lo conecta, crAIX no cambia ni usa ninguna API externa.

## Conexión automática

Con la cuenta abierta, crAIX se agrega solo (`src/craix/chat/conexiones.py`):

| Programa | Cuándo | Qué se escribe |
|---|---|---|
| ChatGPT o la API dentro de crAIX | Siempre | Nada: INGA ya trae las herramientas |
| Claude Code | Al iniciar sesión | `claude mcp add --scope user crAIX` |
| App de Claude | Al elegir «Con mi plan» | `mcpServers.crAIX` en `claude_desktop_config.json` (también el de la versión de la tienda de Windows). Hay que reabrir Claude |
| App de ChatGPT y Codex | Con el botón **Conectar** | `[mcp_servers.crAIX]` en `~/.codex/config.toml`. Hay que reabrir la app |

Antes de escribir queda una copia `.antes_de_craix` al lado. Lo demás del archivo no cambia y, si no se entiende, no se escribe. Si la app de Claude no lo
muestra, sigue la extensión `crAIX.mcpb`, que se arrastra a su ventana. Lo que se quita a mano de Claude Code no se vuelve a agregar solo.

**Agentes en la nube.** El servidor es local y no se abre a internet. Claude Duet y las tareas programadas de Cowork corren en la nube: reciben archivos
exportados. Un dot de ChatGPT puede crear tareas en el computador si la persona le da acceso y la app está abierta; no está comprobado con crAIX.

La guía con dibujos está en **Ayuda → INGA → Usar crAIX desde Claude, ChatGPT y otras IA**.

## Conectar Claude Code a mano

1. Instale o actualice crAIX con `instalar.bat` (agrega el paquete `mcp`).
2. Registre el servidor una sola vez, en PowerShell, con la ruta de su instalación:

   ```powershell
   claude mcp add --scope user crAIX -- "C:\ruta\a\crAIX\.venv\Scripts\python.exe" -m craix.mcp_server
   ```

   Con el programa empaquetado: `claude mcp add --scope user crAIX -- "C:\ruta\a\crAIX\crAIX-MCP.exe"`.
3. Abra `claude` y escriba `/mcp`: debe aparecer `crAIX` conectado.

No hace falta abrir crAIX antes: si está cerrado, el servidor lo abre sin ventana y desligado de la consola. Si después
abre crAIX desde su icono, verá ese mismo proceso.

Para otros clientes MCP: transporte stdio, comando `python -m craix.mcp_server` (**INGA → Ajustes → Usar crAIX desde otras IA → Copiar el comando**).

## Permisos

| Modo | El agente puede |
|---|---|
| `consulta` | Ver archivos, resultados e imágenes. No registra nada. |
| `propuesta` (predeterminado) | Además, iniciar procesamientos y registrar propuestas. Una persona aprueba y aplica. |
| `ejecucion` | Además, aplicar y deshacer lo que una persona **ya aprobó**. |

El modo se cambia en `http://127.0.0.1:8765/agente` (**INGA → Ajustes → Decisiones → Ver todas**) o en `agente.modo` de `config/settings.yaml`.

**Carpetas.** El agente solo entra a las campañas que ya se abrieron en crAIX y a las que una persona autorice: respondiendo la
pregunta en la consola, en la página `/agente` o con `python -m craix.mcp_server autorizar "D:\campaña"`.

**Aprobar.** En la página `/agente`, viendo la evidencia, o en la consola cuando el agente use `request_human_approval` (la
pregunta la contesta usted). El nombre que escriba queda como responsable.

**Propuestas críticas.** Se aprueban de una en una y ninguna política las aprueba sola: especies amenazadas según la lista
MADS, registros fuera del rango esperado, primer registro de una especie en la campaña, aprobaciones masivas
(`umbral_masivo`) y cambios sobre algo que ya decidió una persona.

**Aprobación automática.** `agente.auto_aprobar` permite que tipos no críticos se apliquen sin persona, solo en modo
`ejecucion`. Está vacío. Lo que se aplique así queda a nombre de `IA · <modelo>`, nunca como validado por una persona.

## Privacidad

* Las imágenes que el agente mira **salen de este equipo** hacia el proveedor del modelo. Los videos completos no se envían.
* No se envía nada de `people_images` ni `people_videos`. En los demás archivos marcados con persona se difuminan las personas que
  MegaDetector encuentre (`agente.personas`). Una persona que MegaDetector no vea no se difumina.
* Las herramientas no entregan coordenadas de las cámaras. Los nombres de cámara, la fecha y la franja impresa por la cámara sí se
  ven. Si una carpeta tiene nombres de sitio sensibles, téngalo en cuenta.

**Límite real de los permisos.** Los controles están en crAIX y las herramientas no permiten saltárselos. Pero un agente que
también tenga permiso para ejecutar comandos en su equipo podría llamar a la interfaz local como lo haría un navegador, o editar
archivos. Si necesita una garantía fuerte, no le autorice comandos sin revisarlos.

Dentro del panel de crAIX no se pregunta en la consola: las dos cosas son botones.

## Ejemplos en la consola

**Campaña completa**

> Procesa la campaña de `D:\Camaras\Campaña_04`, revisa lo dudoso y prepara el reporte.

`open_project` → `start_detection`. INGA hace un paso a la vez: al terminar, cuenta qué encontró y sugiere el siguiente.

**Su propia receta**

> Cuando termine esta campaña, empieza con «Campaña_05»: aprueba las detecciones, identifica las especies y revísalas para yo aprobar las sugerencias.

`run_app_action` con `programar_proceso`: usted ve el plan, lo aprueba una vez y crAIX lo cumple en orden, sin gastar tokens entre pasos. Lo que se aprueba en el plan
queda a su nombre; lo que tenga alerta espera por usted. Se puede detener en cualquier momento.

**Animal que falta en un video**

> En OTMIN012, el video 05250015 dice 11 zainos. Revisa si falta alguno.

`get_video_contact_sheet` → `get_video_frames` con acercamiento → `detect_animals_in_frame` →
`propose_missing_individual` (recuadro, recorte y conteo) → `classify_animal_crop` → usted aprueba.

**Especies dudosas, a ciegas**

> Revisa los felinos que SpeciesNet dejó dudosos. Identifícalos antes de mirar su predicción.

`get_review_candidates(fase="especies", taxon="felidae")` → `get_animal_crop` (no muestra la predicción) →
`get_species_predictions` → `propose_species_correction` o `propose_species_acceptance`.

**Especies, en dos tandas**

> Las cámaras están en el Bajo Cauca. Revisa las especies.

`set_campaign_zone` → `get_review_mosaic(fase="especies")` y `resolve_review_mosaic` hasta terminar: primero
las claras (16 por imagen) y después las de poca confianza (4 por imagen, con pistas).

**Revisión exhaustiva**

> Revisa todos los videos vacíos de OTMIN030, sin saltarte ninguno.

`get_review_candidates(exhaustiva=true, camaras=["OTMIN030"])`, por páginas, y `mark_reviewed` para no repetir.

**Buscar una especie en todas las campañas**

> Muéstrame los paujiles.

`find_species(texto="paujil")`: busca en los datos guardados de las campañas autorizadas, sin abrir imágenes. La persona ve un
mosaico numerado; la IA solo recibe la tabla. Las campañas sin autorizar no se consultan: solo se dice cuántas quedaron sin revisar.

**Comparar campañas**

> Compara esta campaña con la de `D:\Camaras\Campaña_03`.

`compare_campaigns`. Son conteos crudos: no están corregidos por esfuerzo de muestreo.

**Deshacer**

> Deshaz la P-0012.

`undo_review_decision` en modo `ejecucion`, o el botón «Deshacer» de la página. También sirve «Deshacer» de la interfaz.

## Trabajos largos

Los trabajos viven en crAIX, no en la consola: puede cerrarla y siguen. Si se apaga el equipo, quedan `interrumpido` y se
retoman con `resume_processing` desde donde iban.

Para no gastar tokens vigilando, cada trabajo devuelve en `esperar_con` un comando que termina cuando hay algo que hacer. Claude
Code puede dejarlo en segundo plano:

```powershell
.venv\Scripts\python.exe -m craix.mcp_server esperar T-1a2b3c4d --proyecto "D:\Camaras\Campaña_04"
.venv\Scripts\python.exe -m craix.mcp_server estado --proyecto "D:\Camaras\Campaña_04"
```

`max_llamadas` y `max_imagenes` (en `config/settings.yaml`) son topes opcionales por sesión; vienen en 0, sin límite.

**En pantalla.** Si crAIX está abierto en la misma campaña, muestra en vivo lo que hace el agente: los cuadros mientras procesa o
reanaliza, el archivo o recorte que está mirando y lo que cambia al aprobar.

## Cuánto se ahorra

El gasto está en las imágenes que mira el modelo. MegaDetector y SpeciesNet trabajan en su equipo y no gastan tokens. Para revisar,
el agente sigue este orden:

1. `plan_review`: dice cuántas imágenes harían falta. No gasta imágenes.
2. Lo que el agente mira y **coincide** con crAIX queda aceptado, sin propuesta. Solo si `agente.aceptar_coincidencias` es `false` vuelve
   a proponerse, y entonces sirve `propose_rule_acceptance` (SpeciesNet ≥ `regla_especie`, especies ya verificadas por una persona).
3. `get_review_mosaic` y `resolve_review_mosaic`: hasta 16 eventos en una imagen. Un evento son los recortes de la misma cámara y la
   misma predicción con menos de `evento_minutos` entre uno y otro; se mira uno. Si el agente opina distinto, no lo aplica al
   evento: lo mira de cerca.
4. De cerca, solo lo dudoso: varios animales, desacuerdos y vacíos donde el reanálisis encontró una señal.

### Las especies: primero todo junto, después de cerca

En la primera vuelta el agente ve 16 eventos por imagen y solo se propone lo que llega a especie. Lo que se queda en género, familia o más
arriba, lo dudoso y lo que contradice a SpeciesNet pasa a una segunda mirada: 4 eventos por imagen, con el recorte en grande y aclarado, la
escena, otra toma y las especies candidatas del país. Ahí se acepta un género o una familia si no se distingue más; «mamífero», «ave» o
«roedor» no se proponen: esos recortes quedan para la persona. **Llegar a la especie** hace lo mismo con propuestas anteriores.

### Las detecciones: solo lo dudoso

Separar archivos con animales y vacíos es trabajo de MegaDetector; la IA se dedica a especies y conteo. En esa primera etapa solo mira:

* detecciones con confianza menor de `confianza_dudosa` y vacíos con una señal débil o un solo cuadro con animal;
* un archivo por cada punto de la imagen donde una cámara detecta siempre lo mismo; si ahí no hay animal, también los demás de ese punto;
* los conteos con varios animales, y una muestra al azar (`muestreo_aleatorio`).

Hay un tope por campaña: `dudas_max` casillas (o el 10 % de los archivos) y `cerca_max` archivos abiertos de a uno (o el 2 %). crAIX lo hace
cumplir, no depende de que el modelo obedezca. Lo claro lo confirma una persona, con **Aprobar todo** o en **Revisar**.

Medido en «Campamento tercer cambio», con las correcciones de las personas: de 16 falsas alarmas, 14 tenían poca confianza o estaban en
el mismo punto que una de poca confianza; de 8 omitidos, 5 dejaban señal (los otros 3 son fotos en las que MegaDetector no vio nada). Dan
señal sin tener animal 38 de 90 videos vacíos y 7 de 240 fotos vacías, por eso el tope toma primero las más fuertes. No está medido
cuánto acierta la IA al mirarlas.

**Revisión completa con IA** quita el tope en esa campaña. Es de alto gasto: el panel muestra cuántas imágenes y tokens serían, y solo la
activa la persona.

Calculado sobre «Campamento tercer cambio» (1.547 archivos y 321 recortes, todos verificados por personas):

| Forma de revisar | Imágenes | Tokens de imagen (aprox.) |
|---|---|---|
| El modelo mira cada archivo y cada recorte una vez | 1.868 | 2,2 millones |
| El modelo mira solo los archivos con animales y cada recorte | 596 | 710.000 |
| Con este orden | 27 mosaicos y entre 57 y 119 de cerca | entre 130.000 y 205.000 |

Son estimaciones con la fórmula de tamaño de imagen de Claude, no consumo medido. No incluyen los vacíos con señal del reanálisis,
el texto ni el reenvío del historial. Comparado con las decisiones de las personas en esa campaña:

* La regla sin imagen habría aceptado 27 recortes, sin errores. Son pocos casos: no garantiza lo mismo en otra campaña.
* Agrupar por evento habría dejado mal 3 de 294 recortes, en eventos con dos especies.
* Desde el 29 de diciembre de 2026 los archivos «de cerca» (dudas y conteos) también van agrupados, 4 por imagen: cada uno pasa de unos 1.200 a 576 tokens. La tabla es anterior a ese cambio.
* Cada consulta a la IA reenvía la conversación (unos 8.000 tokens fijos más lo hablado). Por eso la respuesta a un mosaico trae ya el siguiente: un viaje menos por mosaico.
* **No está medido** cuánto acierta el modelo al mirar en mosaico. Revise una muestra antes de confiar en él para una campaña grande.

**Qué no es una propuesta.** Si de cerca la IA solo dice el género de lo que ya decía SpeciesNet, o dice lo mismo sin estar segura, no hay
otra respuesta que decidir: no se crea tarjeta y el recorte queda sin verificar para la persona. Sigue saliendo como propuesta la
coincidencia en una especie amenazada o que no se espera en el país.

## Auditoría: cuánto acierta la IA

`start_audit` toma una muestra (`auditoria_muestra`) de recortes que una persona ya identificó, uno por evento y repartidos entre especies, y se los
muestra a la IA sin la predicción, el archivo ni la respuesta. Los mira dos veces: en mosaico (16 por imagen) y de cerca (4 por imagen). Con 20
recortes son 7 imágenes. `answer_audit` contesta cada hoja y no dice si acertó hasta terminar. `audit_status` muestra los resultados. Dentro de crAIX:
**Agente → Revisión con el agente → Más opciones → Medir cuánto acierta la IA**; los resultados están en la página `/agente`.

* **Con qué se compara:** solo con lo que una persona identificó recorte por recorte, hasta especie. No cuentan los aceptados en bloque ni las
  propuestas de la IA que una persona aprobó: la IA se estaría calificando a sí misma.
* **Qué mide:** si reconoce la especie sin ayuda. Al revisar tiene además las pistas de SpeciesNet, así que el acierto real puede ser distinto.
* **Regla que se aprende:** si en un par de especies acierta menos de `par_acierto_min`, con al menos `par_min_casos` casos de cerca, ese par va
  directo a la persona: no se gasta imagen cuando SpeciesNet duda entre esas dos, ni se propone cambiar una por la otra. Vale solo para el modelo
  de IA medido. Queda anotado qué regla, con qué datos y cuándo, y la persona la puede apagar.
* Los casos se guardan en `.craix\lector\auditoria.json`, en su usuario de Windows. Si la persona corrige un recorte, su caso deja de contar.

Con un cliente MCP, crAIX no puede impedir que el agente consulte las predicciones durante la prueba; dentro de crAIX sí queda a ciegas.

## Ayudas para distinguir especies parecidas

Vienen apagadas. Se miden con la auditoría y la persona decide en `/agente` si se usan.

| Ayuda | Qué cambia |
|---|---|
| Fichas de rasgos (`fichas_de_rasgos`) | Al mirar de cerca, la IA recibe `config/rasgos_confusos.yaml`: qué se ve en cada especie de un par que se confunde. El archivo se puede editar. Se envían todas las fichas, para no insinuar cuál espera crAIX. |
| Lista de especies (`opciones_cerradas`) | Además, por casilla, las especies del top-5 en orden alfabético y sin puntaje, y las que una persona ya confirmó en cualquier campaña. Si ninguna corresponde, la IA puede decir otra: cerrarla del todo escondería un primer registro. |
| Pista de lo confirmado (`pista_parecidos`) | En vez de las fichas, por casilla: a qué especies ya confirmadas por una persona se parece ese recorte, sin contar el mismo encuentro. No se envía si alguna es la que ya dice SpeciesNet, para que repetirla no pase por una coincidencia: lo que salga de la pista llega siempre como propuesta, con la nota de que no son dos opiniones independientes. |
| Respuesta corta (`respuesta_corta`) | En el mosaico de 16, solo el nombre o «?». Sin rasgos ni confianza. |

En `/agente`, las fichas y la lista encienden también la respuesta corta, porque así se midieron. `start_audit(ayudas=...)` repite la prueba
con los mismos recortes, y `audit_status` compara antes y después. Al medir con lista, las especies que solo se conocen por los recortes de la
prueba no aparecen en `especies_ya_confirmadas`. Las reglas por par se aprenden solo con las ayudas que estén en uso.

## Archivos y especies nuevas

* `list_generated_files`, `read_generated_file` y `edit_generated_file` leen y modifican tablas (CSV y Excel): agregar o quitar filas y
  columnas, cambiar valores, filtrar y ordenar. Cada cambio crea una versión nueva en `_craix_agente\exportados\`; el original no se
  toca, y editar una tabla no cambia los registros de crAIX.
* `propose_new_species` propone una especie que no está en el diccionario. Siempre la aprueba una persona, y se puede deshacer.

## Posibles omitidos en la primera pasada

MegaDetector calcula también lo que ve con poca confianza. La detección lo anota en `senales.json` con la misma inferencia, sin cambiar
qué archivos quedan con animales ni los conteos. Medido con 5 videos y 10 fotos: mismos resultados y 47 s frente a 43 s. En una campaña
de 193 archivos, la detección tardó 521 s y la segunda pasada aparte tardaba más que eso.

La primera pasada analiza menos cuadros en videos vacíos largos, así que un animal muy breve se le puede escapar. `start_recheck` sigue
disponible para mirar a fondo cámaras o archivos concretos, y para campañas procesadas con versiones anteriores.

## Qué esperar del reanálisis

Medido con la campaña «Campamento tercer cambio» (muestra pequeña, orientativa):

| MegaDetector | Videos omitidos recuperados | Fotos omitidas recuperadas | Falsas alarmas en fotos vacías |
|---|---|---|---|
| Cuadro completo, umbral 0,15 (`start_recheck`) | 3 de 5 | 0 de 3 | 1 de 23 |
| Por teselas, umbral 0,15 (`teselas=true`) | 4 de 5 | 0 de 3 | 13 de 23 |

En los videos se probó solo el cuadro que eligió la persona, así que es una medida optimista. Por eso el reanálisis masivo usa el
cuadro completo, y las teselas quedan para archivos concretos. Los animales pequeños en fotos pueden escapar a ambos: solo se
encuentran mirando la imagen (en una de esas tres, MegaDetector sí lo detectó al acercar la zona, con 0,58). Un reanálisis sin
hallazgos **no** demuestra que el archivo esté vacío.

## Archivos

`<carpeta madre>\_craix_agente\`: `propuestas.json`, `bitacora.jsonl` (bitácora: modelo, justificación, evidencia, quién aprobó
y cuándo), `evidencia\`, `graficas\` e `informes\`. Las correcciones aplicadas quedan además en `video_detections.json`,
`revision_humana.csv` y `revision_especies.csv`, como cualquier otra. La predicción original se conserva. El identificador del
modelo lo declara el propio agente.

## Problemas frecuentes

| Mensaje | Qué hacer |
|---|---|
| `CARPETA_NO_AUTORIZADA` | Autorícela en `/agente` o ábrala una vez en crAIX. |
| «Es de una versión sin soporte para agentes» | Cierre el crAIX abierto y vuelva a intentar. |
| «No permite preguntarle a la persona» | El cliente MCP no admite preguntas: apruebe en `/agente`. |
| Propuesta `obsoleta` | El registro cambió después de proponer. Pida que lo revise de nuevo. |
| Falta el paquete `mcp` | `.venv\Scripts\python.exe -m pip install "mcp>=1.27,<2"` |

## Todo crAIX y reportes

- `get_review_index`: lo que la IA ya revisó, un renglón por mosaico o el detalle de uno. Solo texto.
- `get_traceability`: quién aprobó, corrigió o deshizo qué, cuándo, sobre qué archivos y si fue en bloque. Filtra por persona, fase, cámara, archivo y fechas. Solo texto; vea [trazabilidad.md](trazabilidad.md).
- `get_behavior_results`: lo que hacen los animales, según el análisis ya hecho en Resumen → Analizar comportamiento. Solo texto.
- `propose_behavior`: guarda el análisis a fondo de un video como sugerencia en su tarjeta Comportamiento. Exige la especie verificada, por una persona o por la IA.
- `get_behavior_videos` y `save_behavior`: solo para los agentes que lanza Claude Code cuando la persona pulsa «Analizar» con su plan. Reparten
  los videos pedidos y guardan la respuesta como sugerencia.
- `create_report`: reporte con la plantilla de crAIX (PDF, Word, página interactiva, imagen o Excel) en una sola llamada. Fechas, cámaras, especies,
  secciones, fotos y tablas a la medida son opcionales; con `sobre_el_anterior`, `agregar` y `quitar` se cambia el último; vea [chat.md](chat.md). `create_document` es para tablas sueltas (Excel, CSV); en PDF, Word o página también sale con la plantilla.
- `generate_chart` acepta `forma` (barras, columnas, torta, línea) y `a_medida`: cualquier gráfica con fuente, filtros, grupo y cálculo. `mapa` lo ve la persona, no el agente.
- `get_app_help`: dónde está cada función y cómo se usa. Es la misma guía del botón **?** (`api/static/ayuda.json`); si algo no está, lo dice.
- `list_app_actions` y `run_app_action`: lo que se hace con los botones de crAIX. Ver, exportar y crear archivos ocurre de una vez; lo que cambia datos
  queda como propuesta para que una persona la apruebe, y se puede deshacer.
- `set_camera_locations`: coordenadas, lugares y fechas de una o muchas cámaras, también desde un Excel. Las coordenadas guardadas no se le devuelven al
  agente: salen ocultas en tablas, archivos y propuestas.
- Fuera de su alcance: claves y cuentas, autorizar carpetas, su modo y límites, aprobar, borrar fotos o videos y cambiar de campaña.
