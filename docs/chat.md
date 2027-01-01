# El agente de crAIX

El botón **Agente** (arriba a la derecha) abre un panel para pedirle a una IA que consulte la campaña, mire imágenes, proponga
correcciones y prepare archivos. También está en `http://127.0.0.1:8765/chat`. Es opcional: si no se usa, crAIX no se conecta a
ninguna IA.

## Modalidades

Se eligen en **Ajustes**, sin reinstalar. crAIX nunca cambia de una a otra por su cuenta, y pide confirmación antes de activar la
que cobra por uso. La etiqueta bajo el cuadro de texto dice siempre cuál está activa.

| | ChatGPT | Claude (app) | Claude con clave de API | IA local (Ollama) | Claude Code |
|---|---|---|---|---|---|
| Costo | El de su plan | El de su plan | Por uso, aparte del plan | Ninguno | El de su plan |
| Dónde se conversa | Panel del agente | App de Claude; crAIX muestra el trabajo en vivo | Panel del agente | Panel del agente | Panel del agente, con su terminal detrás |
| Inicio de sesión | Página de OpenAI | App de Claude | Clave de platform.claude.com | No usa | El oficial de Claude Code |
| Imágenes | Salen hacia OpenAI | Salen hacia Anthropic | Salen hacia Anthropic | No salen del equipo | Salen hacia Anthropic |
| Historial | Panel **Historial** | App de Claude | Panel **Historial** | Panel **Historial** | Claude Code |

crAIX no inicia sesión con su cuenta de Claude ni usa sus credenciales: Anthropic no lo permite a otros programas. Con su plan se
conversa en la app de Claude o en Claude Code, el programa oficial, que crAIX abre sin modificar. OpenAI sí lo permite para aplicaciones locales, con «Sign in with ChatGPT».

### Usar ChatGPT

1. Pulse **Chat** y **Continuar con ChatGPT**.
2. Entre con su cuenta en la página de OpenAI y acepte el permiso para usar su plan. Vuelva a crAIX.

crAIX no ve su contraseña. Los permisos que entrega OpenAI quedan cifrados para su usuario de Windows en `.craix\chatgpt.dat`. El uso
y los límites se ven en **Administrar uso**. Cuentas de empresa pueden tenerlo desactivado. OpenAI lo ofrece para aplicaciones de
código abierto y locales, y está en versión preliminar: antes de vender o distribuir crAIX fuera de Mineros, consúltelo con OpenAI.

### Usar Claude en su app

1. Instale la app de Claude y entre con su cuenta.
2. En crAIX: **Agente → Continuar con Claude → Con mi plan**. Si Claude ya tiene crAIX, queda listo solo. Si no, pulse **Conectar**: se abren Claude y una
   carpeta con el archivo `crAIX.mcpb`. Arrástrelo a la ventana de Claude y pulse **Instalar**. También se puede desde Claude, en
   **Settings → Extensions → Advanced settings → Install Extension…**.
3. Converse en la app de Claude, con crAIX abierto: el trabajo se ve en crAIX. Para conversar dentro de crAIX, elija otra opción en
   **Ajustes**.

### Usar Claude Code

Está en **Ajustes**. La conversación se ve como un chat: mensajes, pasos, fotos, propuestas y archivos. Por debajo corre el Claude Code
oficial en su consola: lo que usted escribe se teclea ahí, y crAIX dibuja la respuesta leyendo el registro que Claude Code guarda en este
equipo. Las respuestas aparecen por párrafos completos, no letra por letra.

* **Cuando Claude pide elegir algo** (un permiso, una lista), se abre un recuadro con su consola. Se responde con el teclado o con los
  botones ↑ ↓ Intro Esc. crAIX no elige por usted.
* **Ver terminal**, bajo el cuadro de texto, muestra la consola completa.
* **Historial**: abrir una conversación solo la lee, sin gastar. Al escribir, Claude la retoma.
* El registro es un formato interno de Claude Code. Si una versión nueva lo cambia y algo no se ve, use **Ver terminal**.

Si falta algo, el panel muestra el paso. La primera vez, Claude Code pregunta
«Trust this folder?» por la carpeta `.craix\claude`, que crAIX creó vacía para esto: baje con ↓ hasta «Yes» y pulse Intro.

## Revisión con el agente

El botón **Revisar con el agente** hace siempre el mismo recorrido, sin conversar. Usted indica la zona (p. ej. «Bajo Cauca»), las
cámaras y qué revisar; antes de empezar ve cuántas imágenes gastará.

1. **Detecciones dudosas**: hasta 16 por imagen; las que no se distinguen, 4 por imagen. Lo claro no se envía.
2. **Especies claras** (SpeciesNet llega a especie con buena confianza): hasta 16 eventos por imagen, solo para comprobarlas.
3. **Especies con poca confianza**: 4 por imagen, en grande, con la escena y otra toma.
4. **Lo que usted rechaza y pide mirar más a detalle**: un caso por imagen, en varios momentos del video.
5. **Contar individuos con la IA** (apagado; se marca en «Qué revisar»): un archivo por imagen, a ciegas. Es lento y la IA suele equivocarse
   en manadas, así que lo normal es dejar el conteo de MegaDetector y corregirlo usted donde haga falta.

Se envían hasta 4 imágenes a la vez (`chat.consultas_a_la_vez`; con Ollama, una): mientras la IA contesta unas, crAIX prepara las otras.
Si el proveedor no lo acepta, sigue de a una.

Con cada imagen van las 5 predicciones de SpeciesNet, la zona, lo que una persona confirmó en el mismo evento y lo que usted ya
descartó. La IA describe primero los rasgos y después decide. No recibe la hora (el reloj de la cámara puede estar mal) ni una lista de
especies de la región, porque inclinaban la respuesta. Con poca confianza se le advierte que SpeciesNet puede fallar hasta de familia.

Un recorte donde SpeciesNet no ve un animal («en blanco») va en su propia casilla: nunca toma la especie de los demás de su evento. Si
no hay animal, se propone quitar solo ese recorte.

El país y el umbral son los que se ven en **Identificar especies**; el agente no los elige. Si una campaña quedó con el país mal escrito,
crAIX recalcula al abrirla las predicciones que nadie ha verificado, sin volver a correr SpeciesNet.

**Solo le llega lo que no coincide.** Si la IA ve lo mismo que crAIX (un animal, la especie), queda aceptado y no
hay nada que aprobar. La excepción son los archivos sin animales: que ni MegaDetector ni la IA vean algo no prueba que esté vacío (un colibrí
se les escapa a los dos), así que siguen pendientes hasta que usted los mire. En las detecciones usted es más rápido; el fuerte del agente son las especies.

**Los que salen juntos.** Varios animales a la vez en un video casi siempre son de la misma especie. crAIX se lo dice a la IA, y los que ella no
distingue solos van en la misma propuesta que sus compañeros, avisándolo. Si ve uno distinto, se conserva como distinto. Nada de esto se acepta
sin usted. Se apaga con `agente.manada_misma_especie: false`. A **Decisiones** llega:

* un animal que se le escapó a crAIX en un archivo «sin animales»; si crAIX no guardó dónde está, lo busca ahí mismo sin gastar otra imagen;
* algo que crAIX dio por animal y no lo es, también si se nota al identificar la especie;
* otro conteo u otra especie;
* una especie amenazada o que no se espera en el país, aunque coincidan; o una coincidencia de la que la IA está poco segura (menos de 60 %).

Lo aceptado por coincidencia queda a nombre de «IA · modelo», nunca de una persona, y no sirve para entrenar el lector. Está en
«Decididas» y se puede deshacer; entonces no se vuelve a aceptar solo. Para volver a recibir todo como propuesta:
`agente.aceptar_coincidencias: false` en `config/settings.yaml`.

Lo que usted rechaza no se vuelve a mirar ni se acepta en bloque, salvo que lo pida.

crAIX dirige el recorrido (`chat/direct.py`) y la IA solo contesta sobre cada imagen: no recibe historial ni herramientas, por eso
gasta menos que el chat y admite modelos más sencillos. Funciona con ChatGPT, clave de API u Ollama con un modelo que vea imágenes. En
las modalidades de Claude Code se usa el mismo orden por medio del MCP. Si lo pide en el chat («revise las especies de la 40 y la 45»),
el agente inicia este mismo recorrido con esas cámaras.

### La revisión no llena el chat

Es el mismo chat, pero los mosaicos no pasan por su memoria: la conversación solo conserva que la revisión se hizo. Lo que la IA vio y por qué queda
guardado en crAIX. Si usted pregunta después («¿por qué dijo puma en la 45?»), el agente lo ubica con `get_review_index` (por cámara,
archivo, especie o propuesta) y trae solo ese detalle.

* **ChatGPT, API y Ollama**: cada imagen es una consulta suelta (`chat/direct.py`).
* **Claude Code**: los mira un subagente propio de Claude Code (`chat/revisor.py`), hasta 4 a la vez y 4 mosaicos cada uno; al chat vuelve un
  renglón. Antes pasaban por la conversación: entre 157.000 y 468.000 tokens por mosaico en lo medido, casi todos releídos. Vale para las
  conversaciones que se abran o retomen desde ahora. Para volver a lo de antes: `chat.revision_aparte: false`.

Un mosaico que mira un revisor no se entrega a otro durante 6 minutos; si algo se interrumpe, lo que falte sigue pendiente. El gasto real se
ve con `scripts/medir_revision.py`, que solo lee los registros del equipo. **Falta medir** si con Claude Code acierta igual que antes.

## La pantalla acompaña al agente

Con **Seguir en pantalla** activo, crAIX muestra lo que el agente está mirando y el archivo o recorte de la propuesta abierta. Al aprobar,
rechazar o deshacer se actualizan de una vez los nombres, la lista y los contadores, y se abre solo el último recorte o archivo, aunque sean cien. Cuando no queda nada por decidir, **Revisar los rechazados** los abre uno por uno para resolverlos a mano; al terminar, crAIX vuelve a la primera especie para un **repaso rápido** de todas (A o Intro: está bien, siga), sin gastar IA. Al terminar una etapa pasa a la siguiente: Procesar → Revisar →
Identificar especies → Resumen. No cambia de vista si hay una ventana abierta o si usted hizo clic o escribió mientras tanto.

## Decidir sobre las propuestas

El agente propone y una persona decide. El aviso **El agente tiene N propuestas** sale en crAIX solo si algún agente trabajó en esa
campaña desde que se abrió el programa, también cuando se conversa en la app de Claude. **Revisar** las muestra de a una: foto, qué
cambia, por qué y la fiabilidad. Las que quedaron de antes están en **Ajustes → Decisiones**.

El porcentaje dice de dónde sale: «según la IA» es la confianza que declara el propio modelo; «según SpeciesNet» y «según
MegaDetector» son los puntajes de esos modelos. Ninguno es una probabilidad de acierto comprobada. Si no hay dato, no se muestra.

Arriba del panel está el recorrido: **Procesar → Revisar → Identificar → Confirmar → Informe**, con lo que falta en el paso actual.

Lo pendiente está siempre en una lista al final del chat, también en el inicio: ✓ aprueba, ✕ rechaza y **Aprobar todas** las aplica juntas
(si alguna tiene alerta, antes dice cuál). La misma especie propuesta varias veces es una sola decisión; **Decidir una por una** la separa. Si el
video tiene más individuos, **Aplicar a los N individuos del video** los cambia todos. Al aprobar, el panel izquierdo cambia de inmediato;
antes de eso, «Identificar especies» muestra «Propuesto: …» junto al individuo.

**Si usted sabe cuál es.** Cuando la IA se queda en la familia o el género («familia Trochilidae») o se equivoca, no hace falta rechazar ni
escribirle: ábrala y use **¿Sabe cuál es? Busque la especie…**. Al tocarlo salen las especies de ese mismo grupo, primero las ya confirmadas en
la campaña y las esperadas en el país; también se puede escribir otro nombre, común o científico. Al elegirla, **Aprobar** pasa a **Asignar**
(Intro elige, Intro asigna). Si no está en el diccionario, se agrega ahí mismo con el nombre común y el científico; la familia la pone crAIX.
Lo demás que la IA proponía sobre esos recortes se retira solo. No gasta tokens. Queda como identificación suya, con lo que había propuesto la IA anotado, y se puede deshacer.

Lo pendiente no frena el recorrido: las propuestas se acumulan en **Decisiones** y el agente sigue con lo demás. Ahí se marca cada una
(✓ aprobar, ✕ rechazar) y se aplican juntas. Las claras y las dudosas van en grupos separados; las ya decididas se pueden deshacer.
SpeciesNet empieza con las cámaras que ya tienen completa su revisión, sin esperar a las otras.

Los archivos que menciona el agente son enlaces: abren ese archivo en **Revisar**, en el segundo indicado. Los de una propuesta de especie abren **Identificar especies**, con el nombre propuesto en el recuadro (sin guardarlo). Las imágenes se abren a
pantalla completa; otro clic las acerca.

Las conversaciones con Claude Code también salen en el **Historial** y en el inicio («Siga donde iba»). Las guarda Claude Code; crAIX
anota su identificador, título y campaña (`~/.craix/claude_sesiones.json`), no lee su contenido, y las reabre con `claude --resume`.

**Aprobar todo** (o escribir «apruebo todo») muestra qué va a pasar y pide confirmar. Aplica las propuestas sin alertas y acepta los demás
archivos como los clasificó el modelo, a nombre de quien confirma. Lo que tiene alerta queda aparte. Escribirlo no aprueba nada por sí solo.

Al abrir el panel y al terminar cada respuesta aparece el paso que sigue, con su botón. Sale del estado de la campaña y no gasta tokens.

## Reportes con la plantilla de crAIX

Al pedir un reporte o informe, sale con el diseño de crAIX: encabezado con el logo, indicadores, especies con su foto y su barra, registro
clave, análisis y estatus de la campaña. El diseño, los datos, las gráficas y las fotos los pone crAIX; la IA solo dice qué quiere ver, en una
sola llamada, así que un reporte gasta muy pocos tokens. Sale en **PDF**, **Word**, **página web interactiva**, **imagen** o **Excel**.

Se puede pedir, por ejemplo: «el reporte de mayo en Word», «solo las cámaras 54 y 58», «solo aves», «agregue la gráfica de registros por mes»,
«ponga las fotos 05250013.MOV y 05250017.MOV», «use el puma como registro clave», «solo lo confirmado por una persona», «sin el análisis».

El encabezado y el estilo no cambian; lo demás se arma por bloques que se agregan, quitan, cambian o reordenan. Sobre un reporte ya hecho basta
con decir el cambio («quite el estatus», «fotos más grandes», «agregue una torta por especie y el mapa de las cámaras», «ahora en Word»): se
conserva todo lo demás.

| Bloque | Qué se puede pedir |
|---|---|
| Indicadores | Cuáles: especies, confianza, validados, registros, con animales, cámaras, días, amenazadas |
| Especies, actividad, tendencia, cámaras | En barras, columnas, torta o línea; cuántas especies; ocultar obs, porcentajes, miniaturas o notas |
| Gráfica o tabla a la medida | Cualquier dato de la campaña, con sus filtros |
| Fotos y registro clave | Cuáles o las mejores de cada especie; tamaño normal, grande o completa; la escena o solo el animal |
| Mapa de las cámaras | Fondo satelital, cartografía o sin fondo; tamaño del punto por registros o especies |
| Conservación, registros, análisis, estatus, textos | Con el título que se quiera |
| Libre | Lo que ningún otro bloque hace: la IA lo dibuja (sin programas ni enlaces) |

Con cada reporte el chat entrega también `identificacion_especies.csv`, la misma tabla de «Exportar tabla»: toda la campaña, al día con las
revisiones, y dice cuántos registros faltan por revisar. Al retocar un reporte solo vuelve a salir si la tabla cambió.

El mapa solo sale si se pide, porque muestra la ubicación real de las cámaras. Usa las ubicaciones ya aprobadas y los mismos mapas abiertos de
Analítica: al servicio del mapa se le pide el área visible, nunca fotos ni registros. Sin internet sale sobre fondo neutro. La IA no recibe esa imagen.

- En la página web cada especie se abre (horas, cámaras y fotos), se filtra por grupo y las fotos se amplían. Funciona sin internet y sin programas.
- Lo que no confirmó una persona se marca. La categoría de amenaza sale de la lista nacional que tiene crAIX; si la especie no está, no se pone nada.
- Nunca lleva archivos con personas, ni ubicaciones salvo que se pida el mapa. La confianza de MegaDetector es lo seguro que está el modelo, no su acierto.
- PDF e imagen usan Edge o Chrome del computador.

## Control de todo crAIX

El agente puede hacer lo mismo que los botones: guardar coordenadas y fechas de las cámaras, instalaciones, fallas, sensibilidad, entregas,
copias, tema… Lo que no cambia datos ocurre de una vez; lo que los cambia queda en la lista de abajo para aprobar y se puede deshacer.
Las coordenadas que usted escribe en el chat sí las ve la IA; las que ya están guardadas no se le entregan: en tablas y archivos salen ocultas.
No puede ver ni cambiar claves o cuentas, autorizar carpetas, cambiar sus propios permisos, aprobar por usted ni borrar fotos o videos.

## Modelo y consumo

**Conversaciones largas.** En cada consulta se reenvía toda la conversación. Con Claude Code, crAIX la hace resumir sola al llegar a 200 mil tokens
(`claude_resumir_desde`), y desde 120 mil aparece **Resumir para ahorrar** para hacerlo cuando usted quiera. En pantalla se sigue viendo todo. Resumir
también gasta una consulta grande: conviene al cambiar de tema, no a cada rato. Con ChatGPT y con clave de API se retiran solos los resultados viejos.

Arriba del chat se ve el modelo en uso y los tokens de la conversación. Al pulsarlo sale el detalle: esta conversación, hoy, 7 y 30 días, por
modelo. Son los tokens que informa el proveedor (leídos, incluida la conversación que se reenvía, y escritos). Con Claude Code
salen de su propio registro en este equipo y cuentan solo lo hecho dentro de crAIX (el total de la conversación no suma las tareas que Claude
encarga a otros agentes; los de hoy, 7 y 30 días sí). No cuenta la app de Claude ni conoce el saldo de su plan: para eso está «Ver cuánto
queda de su plan».

## Preguntas, informes y tablas

El agente puede consultar los datos de la campaña (archivos, identificaciones, especies, cámaras, decisiones, tablas ya generadas y
adjuntos), filtrarlos, agruparlos y hacer cuentas. Con eso responde preguntas y arma el documento que se le pida: «un Excel con los
pecaríes de la 046 y sus conteos», «un Word con la actividad por hora y fotos de los felinos». Formatos: Excel, Word, PDF, página web y
CSV; partes: textos, tablas, gráficas y fotos. Las cifras las pone crAIX desde los registros; los textos los escribe la IA.

El archivo se ve en el mismo chat, con **Ver en grande** y **Descargar** (Excel, Word, PDF, página web, CSV e imágenes). Cuando se trabaja en la app de Claude, sale en el panel del agente, en
«Archivo listo». También queda en `_craix_agente/exportados`. El PDF usa Edge o Chrome del computador, sin internet.

Las conversaciones ya empezadas también reciben las herramientas nuevas.

## Corregir un mensaje

El lápiz junto a cada mensaje permite cambiarlo sin escribirlo de nuevo. Al enviarlo, la IA olvida ese mensaje y lo que siguió, y la
conversación continúa desde ahí. Si la IA estaba trabajando, primero se detiene. Lo que ya se hizo en la campaña no se deshace: las
propuestas siguen en **Decisiones** y los trabajos iniciados siguen su curso; crAIX se lo avisa a la IA para que no los repita.

Con Claude Code lo hace el propio programa: el lápiz abre su lista de mensajes (`/rewind`) para elegir a cuál volver, y el texto queda en
el cuadro para corregirlo. En la terminal, el botón es **Corregir un mensaje**.

## Detener un proceso

**Detener** aparece arriba, junto al avance, en cualquier pestaña, y también en el chat. Lo hecho se conserva y se puede continuar.
La detección se hace una sola vez y anota de paso los posibles animales omitidos. «Buscando omitidos» (segunda pasada) solo corre si
usted la pide.

### Usar una clave de API

1. Cree la clave en <https://platform.claude.com>.
2. **Ajustes → Clave de API**, péguela y pulse **Comprobar y guardar**. crAIX la comprueba con una consulta sin costo antes de guardarla.
3. Elija el modelo.

La clave queda en el Administrador de credenciales de Windows (`crAIX/claude`). No se escribe en el proyecto y crAIX nunca la
muestra. Si no hay una guardada, se usa la variable de entorno `ANTHROPIC_API_KEY`. Claude Opus 5.6 exige que Anthropic conserve los
datos por 30 días. Si una solicitud es rechazada por seguridad, el servidor de Anthropic puede reintentarla con otro modelo de Claude.

### Usar Ollama

Abra Ollama con un modelo que use herramientas. Para revisar fotos debe tener visión; la lista avisa cuáles no. Los que razonan antes
de responder pueden tardar minutos, y todos comparten la tarjeta gráfica con MegaDetector.

## Qué puede hacer

Usa las mismas herramientas, permisos, protección de personas y bitácora que el servidor MCP ([mcp.md](mcp.md)), y el mismo orden para
gastar poco («Cuánto se ahorra»). En el chat de crAIX (API u Ollama):

* Trabaja solo en la carpeta que usted tiene elegida. Para cambiarla, escriba su dirección en el mensaje (abajo).
* No puede aprobar. Cada propuesta aparece con botones, y la decisión queda a su nombre. Escribir «apruébalo» no aprueba nada.
* No ejecuta comandos ni abre archivos del equipo, salvo los que usted adjunte.
* A los modelos locales se les dan menos herramientas, porque tienen menos memoria de contexto.

**Abrir otra campaña desde el chat.** Escriba la dirección en el mensaje: «quiero procesar esta campaña C:\Fotos\Tercer cambio». Sirve
con o sin comillas y con cualquier IA del panel. crAIX la pone en el buscador de la carpeta madre, la autoriza, empieza una conversación nueva
(la anterior queda en el historial) y envía su mensaje, sin gastar consultas en eso. Si no es claro que quiera cambiar de campaña, pregunta. Si la
carpeta no existe o no tiene cámaras, lo dice. El agente no puede autorizar carpetas por su cuenta. Las rutas de red (`\\equipo\…`) se eligen con
«Examinar».

**Adjuntos.** Pegue con Ctrl+V, arrastre o use el clip. En cada uno elija **La IA la ve** (se envía la imagen y gasta tokens) o
**Solo local** (MegaDetector y SpeciesNet la analizan en este equipo y la IA recibe solo el resultado). Los videos y documentos son
siempre locales. Lo pegado o arrastrado se copia en `_craix_agente\adjuntos\`; lo elegido con el clip se usa donde está.

**Dictar.** Pulse el micrófono, hable y vuelva a pulsarlo (Esc cancela; máximo 5 minutos). El texto queda en el cuadro para que lo revise: no
se envía solo. Lo hace Whisper en este equipo: el audio no se guarda ni sale a internet. La primera vez descarga el modelo a
`models\whisper` (1,6 GB con tarjeta gráfica, 0,5 GB sin ella; `voz_modelo` en `config\settings.yaml`) y después funciona sin conexión.
crAIX le enseña las palabras de `config\nombres_locales.csv` y los nombres de las cámaras: si escribe mal un nombre común, agréguelo ahí.

**Estado del equipo** (en Ajustes). Muestra CPU, memoria, tarjeta gráfica y el avance de los trabajos. Se mide en el equipo, sin consultar a la IA.

## Problemas frecuentes

| Mensaje | Qué hacer |
|---|---|
| «Esta página quedó desactualizada» | Recárguela con F5. Aparece si crAIX se reinició con la página abierta. |
| «Falta actualizar crAIX» | Ejecute `instalar.bat`. |

## Sonido

Al enviar una consulta silba un paujil de pico azul (*Crax alberti*). Se apaga en **Ajustes → Sonido**. Grabación de Christoph Moning en
Santander, Colombia ([iNaturalist 157636960](https://www.inaturalist.org/observations/157636960)), licencia
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), recortada y filtrada.

## Límites

En la sección `chat` de `config/settings.yaml`:

| Clave | Uso |
|---|---|
| `modo` | `suscripcion`, `api` o `local`. Se cambia en **Ajustes**. |
| `limite_usd` | Gasto aproximado por conversación antes de preguntar. Se revisa antes de cada consulta, así que puede pasarse un poco. |
| `max_pasos` | Consultas seguidas a la IA por mensaje. |
| `esfuerzo` | `low`, `medium` o `high`, solo Claude. |
| `modelos_preferidos` | Con qué modelo se empieza si aún no eligió uno, por una parte de su nombre. La revisión con el agente usa el mismo del chat, salvo que elija otro. |
| `ollama_contexto` | Memoria de contexto del modelo local. |
| `claude_resumir_desde` | Tamaño de la conversación, en tokens, al que Claude Code la resume solo. Mínimo 100000; con 0 decide él (cerca de 370 mil). |

El costo se calcula con precios de lista: la cifra oficial es la de la consola del proveedor.

Las conversaciones se guardan sin cifrar en `.craix\chats` de su usuario de Windows, con las imágenes que vio la IA. Se borran desde
**Historial**. No hay dictado por voz: el del navegador enviaría el audio a un servicio externo.

## Agregar otra IA

`src/craix/chat/providers.py`: una clase con `user`, `step`, `results`, `dump` y `load`, y su entrada en `Chat.status` y
`Chat._provider` (`service.py`).
