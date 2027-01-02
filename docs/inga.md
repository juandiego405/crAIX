<p align="center"><img src="../src/craix/api/static/inga.svg" width="180" alt="Logo de INGA: una guama con un chip en el centro, circuitos y hojas"></p>

# INGA, el auxiliar biólogo de crAIX

INGA es el agente de inteligencia artificial que trabaja dentro de crAIX. Usted le escribe o le habla como a un compañero de trabajo, y se encarga de dos cosas:

1. **Afinar los resultados.** Vuelve sobre lo que los modelos dejaron con dudas, lo mira con detalle y propone la corrección con sus razones.
2. **Manejar crAIX por usted.** Casi todo lo que se hace con los botones se le puede pedir: ubicaciones, especies, comportamiento, informes, entregas, ajustes.

No firma nada: **INGA propone y el biólogo decide**. Es opcional: sin INGA, crAIX procesa, clasifica y analiza igual.

## De dónde sale el nombre

La imagen de crAIX es el paujil de pico azul, *Crax alberti*. *Inga*, el guamo, es una de las plantas de las que se alimenta. De ahí el nombre: INGA es lo que nutre
a crAIX. El logo es una guama con sus hojas y, en el centro, un chip del que salen circuitos.

## Por qué los resultados quedan más finos

Los modelos automáticos son rápidos, pero miran cada animal por separado y siempre responden algo. INGA aporta la segunda mirada:

| Lo que deja el proceso automático | Lo que hace INGA |
|---|---|
| Una especie con poca confianza, o solo la familia | Revisa tamaño, silueta, patrón, cola y patas, y apunta a la especie. Si no alcanza, lo dice |
| Un animal que MegaDetector no vio | Lo señala en el cuadro y propone agregarlo |
| El mismo animal contado dos veces | Propone quitar el repetido |
| Una rama, una sombra o un reflejo tomados por animal | Propone sacarlos |
| Una especie que no se espera en la zona | La pone en duda y la deja para que usted la valide |
| Varios individuos de una manada, unos claros y otros no | Usa los claros para orientar los dudosos, y lo avisa |
| Un video llamativo con una descripción corta | Lo ve por partes y describe el comportamiento por momentos |

## Quién hace qué

crAIX no es un solo modelo. Cada parte hace lo que mejor sabe:

| Quién | Qué hace | Dónde trabaja |
|---|---|---|
| **MegaDetector** | Encuentra animales, personas y vehículos, y cuenta | En su equipo |
| **SpeciesNet** | Sugiere la especie de cada individuo | En su equipo |
| **Qwen** | Da una mirada rápida al comportamiento | En su equipo |
| **INGA** | Afina lo dudoso, explica, propone, responde, informa y maneja crAIX | Con su cuenta conectada |
| **La persona** | Aprueba, corrige, rechaza y responde por el resultado | En el campo y en la pantalla |

## Cómo trabaja

```mermaid
flowchart LR
  A[Fotos y videos] --> B[MegaDetector y SpeciesNet]
  B --> C{¿Está claro?}
  C -- Sí --> F[La persona confirma]
  C -- Dudoso --> D[INGA mira y propone]
  D --> E{La persona decide}
  E -- Aprueba o corrige --> G[Registro con trazabilidad]
  E -- Rechaza --> G
  F --> G
  G --> H[Analítica e informes]
```

1. **Se ubica.** Lee en qué va la campaña: qué falta procesar, revisar o identificar. No necesita abrir imágenes para eso.
2. **Escoge qué mirar.** Cada imagen cuesta, así que se concentra en lo de poca confianza y una muestra de lo demás. Varias fotos van juntas en un mosaico.
3. **Mira como un biólogo.** Tamaño, silueta, patrón, cola, patas, hábito y fauna esperable en la zona. Primero describe los rasgos y después nombra la especie.
   Si no alcanza para especie, baja a género o familia y lo dice.
4. **Contrasta.** Compara con lo que sugirió SpeciesNet, con lo ya confirmado en el mismo evento y con la zona que usted indicó.
5. **Propone.** Deja el cambio con su confianza y sus razones. En las revisiones por mosaico, si coincide con crAIX queda aceptado a nombre de la IA, nunca de una persona,
   y usted lo puede confirmar o deshacer. Las especies amenazadas o inesperadas siempre pasan por usted.
6. **Espera su decisión.** Usted aprueba, corrige o rechaza en **Decisiones**. Mientras tanto, sigue con lo demás.

## Todo lo que puede pedirle

Escriba con sus palabras. Los ejemplos son para copiar y adaptar.

**Procesar**

- «Procese las cámaras que faltan.»
- «¿Cómo va el procesamiento?» · «Páuselo y siga con la CAM03.»

**Su propia receta**

INGA hace un paso a la vez y sugiere el siguiente: no arranca SpeciesNet por su cuenta. Si usted quiere que siga solo, dígale los pasos:

- «Cuando termine esta campaña, empiece con Campaña 05, apruebe las detecciones, identifique las especies y luego revíselas para yo aprobar las sugerencias.»

Le muestra el plan, usted lo aprueba una vez y crAIX lo cumple en ese orden, sin gastar tokens entre pasos. Lo que se aprueba en el plan queda a su nombre; lo que tenga
alerta espera por usted. Se puede cancelar en cualquier momento. Si crAIX se cierra a mitad, al volver le ofrece continuar.

**Detecciones y conteos**

- «En este video creo que falta un zaino. Revíselo.»
- «Ese animal está contado dos veces.»
- «Revise los videos sin animales de la CAM04.»

**Especies**

- «En la CAM03, lo que dice venado es un pecarí de collar. Cámbielo.»
- «Revise los felinos dudosos y dígame en qué se fijó.»
- «¿Por qué dice puma en este video?»
- «Agregue al diccionario la especie que falta: *Aotus lemurinus*, marteja.»

**Comportamiento**

- «Analice a fondo el comportamiento de este video.»
- «¿En qué segundo aparece la cría?»
- «¿En qué videos hay animales comiendo?»

**Ubicaciones y cámaras**

- «Agregue estas ubicaciones: CAM01, 4.6010, -74.0720; CAM02, 4.6055, -74.0790.»
- «Le adjunto un Excel con las coordenadas. Guárdelas en cada cámara.»
- «La CAM01 se instaló el 3 de marzo y se retiró el 20 de abril.»
- «La CAM02 estuvo dañada del 10 al 15 de marzo por humedad.»
- «La CAM05 cambió de sitio el 2 de abril.»
- «Ponga marca, modelo y altura a estas cámaras.»

**Preguntas sobre los datos**

- «¿Qué falta por revisar?»
- «¿A qué horas se mueve más el ocelote?»
- «¿Qué especies amenazadas hay y en qué cámaras?»
- «Compare esta campaña con la anterior.»
- «Muéstreme los paujiles de todas mis campañas.»

**Informes y tablas**

- «Un informe en Word solo de mamíferos, con el mapa de cámaras.»
- «Las fotos más grandes, y agregue una gráfica por mes.»
- «Un Excel con los registros de pecarí y sus conteos.»

**Entregas**

- «Prepare la entrega para el SiB Colombia.» · «Expórtelo en Camtrap DP.»
- «Un .zip con las fotos de felinos.»

**Ajustes y uso de crAIX**

- «Cambie el nombre de la campaña y los responsables.»
- «Use 60 minutos entre eventos.» · «Cambie el país a Perú.»
- «Registre dos horas de revisión de ayer.»
- «Ponga el modo oscuro.» · «Deshaga la última decisión.»
- «¿Dónde agrego las fechas de instalación?»

Lo que cambia datos queda como propuesta para su aprobación. Lo demás, como una consulta o un informe, lo hace de una vez.

## Un día de trabajo con INGA

1. Usted procesa la campaña. MegaDetector separa lo que tiene animales.
2. Abre INGA con el botón de arriba o la burbuja de abajo a la derecha. En el botón **+** elige **Revisar con INGA**. Le dice en qué zona están las cámaras; antes de empezar ve cuántas imágenes gastará.
3. INGA recorre lo dudoso. Usted puede seguir trabajando: la pantalla muestra lo que va mirando.
4. En **Decisiones** usted ve cada propuesta con la foto, qué cambia, por qué y con cuánta confianza.
5. Un video le llama la atención: pulsa **Análisis detallado con INGA** y el resultado queda en la tarjeta del video, como sugerencia.
6. Pide el informe. Salen los datos registrados en crAIX, con lo no confirmado señalado.

## Lo que INGA no hace

- **No reemplaza al biólogo.** Su análisis es una sugerencia hasta que una persona la confirma.
- **No aprueba por usted**, aunque se lo escriba en el chat. Se aprueba con los botones.
- **No borra fotos ni videos**, no ve sus claves, no autoriza carpetas ni cambia sus propios permisos.
- **No inventa cifras en los informes.** Los números los pone crAIX desde los registros; INGA redacta los textos, y conviene leerlos antes de entregar.

## Cuándo desconfiar

INGA se equivoca. Mire con más cuidado cuando:

- la toma es nocturna, lejana, movida o muestra solo una parte del animal;
- la especie se parece a otra, como sucede con los pequeños felinos, los roedores y muchas aves;
- el animal es raro para la zona o sería el primer registro de la campaña;
- describe un comportamiento de pocos segundos o una interacción entre individuos.

El porcentaje que muestra es la confianza que declara el modelo, **no una probabilidad comprobada de acierto**. Para saber cuánto acierta en sus propias
imágenes, use la medición de acierto ([cómo se hace](mcp.md#auditoría-cuánto-acierta-la-ia)).

## Privacidad y costo

- INGA usa internet y su cuenta de Claude o ChatGPT. Las imágenes que mira **salen de su equipo** hacia ese proveedor. Los videos completos no se envían.
- No se envía nada de las carpetas de personas. En los demás archivos marcados con personas se difuminan las que MegaDetector encuentre; una que no vea no se difumina.
- Las coordenadas guardadas de las cámaras no se le entregan. Las que usted escriba en el chat, sí las ve.
- Usa los límites de su plan. El consumo se ve en **Consumo**.
- Todo lo demás (MegaDetector, SpeciesNet, el análisis rápido de comportamiento y el dictado) viene incluido en crAIX y trabaja en su equipo, sin costo.

## Trazabilidad

La pestaña **Trazabilidad** muestra en una línea de tiempo lo que propuso INGA, quién lo decidió y qué se deshizo. También se le puede preguntar: «¿quién aprobó esto?»,
«¿qué se aprobó en bloque?», «¿qué ha pasado con este archivo?». Responde con un enlace que abre ese punto. Vea [trazabilidad.md](trazabilidad.md).

De cada propuesta queda qué modelo la hizo, qué vio, sus razones y su confianza, quién decidió y cuándo. Lo que solo aceptó la IA aparece como
«IA · modelo», no con el nombre de una persona, y se puede deshacer.

## Cómo mencionar a INGA en un informe

INGA no es autor ni validador. Una forma clara de mencionarla en la metodología:

> Las detecciones se hicieron con MegaDetector y las identificaciones preliminares con SpeciesNet, en crAIX. Los registros dudosos se revisaron con
> INGA, el agente de IA de crAIX (modelo: ____). Las identificaciones fueron verificadas por ____.

Use la última frase solo si una persona verificó todos los registros del informe.

## Para programadores

Quien solo usa crAIX puede saltarse esta parte.

- INGA es un papel, no un modelo: las reglas, los permisos y las herramientas son los mismos con cualquiera. El modelo se elige en **Ajustes**: un plan de Claude o ChatGPT,
  una clave de API (pago por uso) o un modelo local de Ollama. El acierto cambia según el modelo, y cada propuesta guarda cuál la hizo.
- También se puede usar desde Claude Code u otro cliente MCP.
- En el código, la configuración y los archivos se llama `agente` (`agente.modo`, `_craix_agente`), para no romper campañas anteriores.
- [Modalidades, decisiones y consumo](chat.md) · [Permisos y conexión MCP](mcp.md) · [Comportamiento](comportamiento.md)
