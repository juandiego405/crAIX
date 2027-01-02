<!-- Artículos del Centro de ayuda. Cada uno empieza con «# id | título | sección». Solo se escribe lo que crAIX hace de verdad.
     vista: pestaña donde F1 lo sugiere · ver: temas relacionados (artículos o funciones de ayuda.json) · {{…}}: práctica interactiva -->

# que-es | Qué hace crAIX | Primeros pasos
busca: que es crAIX para que sirve introduccion empezar primera vez resumen flujo etapas
vista: viewProcess
ver: carpetas, abrir-campana, etapa-bloqueada

crAIX convierte los videos y las fotos de sus cámaras trampa en registros de fauna revisados por una persona. Todo el análisis ocurre en su computador.

1. **Procesar.** MegaDetector separa los archivos con animales, vacíos y con personas.
2. **Revisar.** Usted confirma o corrige esa separación y el número de animales.
3. **Identificar especies.** SpeciesNet propone la especie de cada animal y usted la verifica.
4. **Resumen.** Ve los archivos completos con sus especies y descarga la tabla.
5. **Analítica.** Mapa, esfuerzo de muestreo, eventos, actividad y reportes.

> La IA propone y una persona decide. Los indicadores de especies usan solo registros verificados.

# carpetas | Cómo organizar las carpetas | Primeros pasos
busca: organizar carpetas estructura carpeta madre subcarpeta camara formatos mp4 mov avi jpg png no aparecen
vista: viewProcess
ver: abrir-campana, no-camaras, resultados

Use una **carpeta madre** con una subcarpeta por cámara. Dentro de cada una pueden ir videos y fotos mezclados.

```
Cambio de cámaras/     ← la carpeta que se elige
├── CAMARA01/
│   ├── 05160010.MOV
│   └── 05200004.JPG
└── CAMARA02/
```

- **Video:** .mp4, .mov y .avi
- **Imagen:** .jpg, .jpeg y .png

La campaña nace con esa carpeta. Si después agrega archivos, se suman a la misma campaña.

# sin-internet | Trabajar sin internet | Primeros pasos
busca: internet offline conexion desconectado campo sin red local descargar modelo
ver: privacidad, abrir-campana

crAIX trae incluidos sus modelos y funciona sin conexión, salvo lo que consulta servicios de internet:

| Función | Sin internet |
|---|---|
| Detectar, revisar e identificar especies | Sí |
| Resumen, analítica y esta ayuda | Sí |
| Memoria visual | Sí |
| Comportamiento en este equipo | Sí |
| Dictado por voz | Sí |
| INGA y comportamiento con ChatGPT o Claude | No |
| Capas de mapa externas | No |
| Actualizar las fuentes de conservación | No: hágalo antes de salir |

> Haga una prueba sin conexión antes de viajar. Si crAIX le ofrece descargar un modelo, esa instalación no lo trae: descárguelo una vez, con internet.

# retomar | Seguir otro día donde quedó | Primeros pasos
busca: retomar continuar guardar cerrar guardado avance pausa detener otro dia perder
ver: mover-campana, apagon

No hay que guardar: cada decisión queda escrita al instante en la carpeta de la campaña. Al abrir crAIX vuelve a la última carpeta, pestaña y archivo.

Puede detener el procesamiento cuando quiera. El archivo en curso no se mueve y al iniciar otra vez continúa con lo pendiente.

> Si cierra el navegador, crAIX se apaga solo a los 3 minutos, pero nunca mientras está procesando o identificando especies.

# confianza | Qué significa la confianza del modelo | Conceptos de monitoreo
busca: confianza certeza probabilidad porcentaje modelo ia seguro interpretar
vista: viewSpecies
ver: umbral, deteccion-clasificacion, falsos

Es un número entre 0 y 1 con el que el modelo ordena sus propias respuestas. Sirve para decidir qué mirar primero.

**No es la probabilidad de que el registro sea correcto.** Un modelo puede equivocarse con confianza alta, sobre todo con especies que vio poco al entrenarse, de noche o con el animal parcialmente tapado.

> La certeza científica la da la verificación de una persona, no el porcentaje.

# deteccion-clasificacion | Detectar no es identificar | Conceptos de monitoreo
busca: deteccion clasificacion diferencia megadetector speciesnet identificar
ver: confianza, speciesnet, falsos

Son dos preguntas distintas y las responden dos modelos:

| Pregunta | Modelo | Resultado |
|---|---|---|
| ¿Hay un animal y dónde? | MegaDetector | Un recuadro |
| ¿Qué animal es? | SpeciesNet | Una especie, o un grupo más amplio |

Por eso un animal puede estar bien detectado y mal identificado. Si no se detecta, no llega a la identificación.

# falsos | Falsos positivos y falsos negativos | Conceptos de monitoreo
busca: falso positivo negativo sensibilidad especificidad error omitido hojas sombra
vista: viewReview
ver: umbral, omitidos, confianza

- **Falso positivo:** el modelo señala un animal donde hay una hoja o una sombra. Cuesta tiempo de revisión, pero se nota.
- **Falso negativo:** hay un animal y el modelo no lo vio. Es más grave, porque el archivo queda entre los vacíos y nadie lo mira.

**Sensibilidad** es la parte de los animales reales que se detectan. **Especificidad** es la parte de los vacíos que se reconocen como vacíos. Subir una suele bajar la otra.

> Revise una muestra de los archivos sin animales. Es la única forma de saber cuánto se está omitiendo en su campaña.

# eventos | Qué es un evento independiente | Conceptos de monitoreo
busca: evento encuentro independiente episodio 30 minutos intervalo encadenado anclado registro repetido independencia
vista: viewEco
ver: abundancia, esfuerzo, individuos

Un animal que se queda diez minutos frente a la cámara puede generar muchos archivos, pero es una sola visita. Para no contarla varias veces, los registros de la **misma especie en la misma estación** se agrupan en eventos. En «Analítica» aparecen como «Encuentros independientes».

crAIX usa 30 minutos por defecto y permite dos formas de medirlos:

- **Encadenado:** empieza otro evento si pasó el intervalo desde el **último** registro.
- **Anclado:** empieza otro evento si pasó el intervalo desde el **primero**.

{{eventos}}

> El encadenado puede producir eventos muy largos. Diga siempre qué intervalo y qué modo usó: cambian el resultado.

# individuos | Individuos, recortes y registros | Conceptos de monitoreo
busca: individuo recorte registro archivo contar diferencia maximo simultaneo poblacion numero minimo
vista: viewReview
ver: conteo, eventos, abundancia

- **Recorte:** la foto de un animal seguido en un archivo. Si sale y vuelve, puede haber dos recortes del mismo animal.
- **Conteo:** el máximo de animales vistos **a la vez**. En los videos debe repetirse en al menos dos cuadros.
- **Evento:** una visita de la especie, que puede reunir varios archivos.

{{conteo}}

> Seis recortes no son seis individuos. Y el conteo mide el grupo visto, no el tamaño de la población.

# sesgos | Qué puede sesgar un muestreo | Conceptos de monitoreo
busca: sesgo limitaciones muestreo metodologia ausencia detectabilidad error interpretar resultados
vista: viewEco
ver: esfuerzo, abundancia, ocupacion

- **Ubicación.** Una cámara en un sendero, un saladero o junto al agua registra más de unas especies que de otras.
- **Tamaño y altura.** Los animales pequeños, lejanos o que se mueven en los árboles activan menos el sensor.
- **Esfuerzo desigual.** Una cámara que operó 60 días no se compara directamente con otra de 10.
- **Reloj mal puesto.** Desplaza los horarios de actividad. crAIX permite corregir la hora por instalación.
- **Revisión incompleta.** Lo pendiente no entra en los indicadores de especies.

> Que una especie no aparezca no prueba que esté ausente.

# glosario | Glosario | Conceptos de monitoreo
busca: glosario definicion termino significado roi megadetector speciesnet geocerca despliegue estacion iar rai gpu
ver: eventos, esfuerzo, confianza

| Término | Qué es |
|---|---|
| Carpeta madre | La carpeta de la campaña, con una subcarpeta por cámara |
| Conteo | Máximo de animales visibles a la vez en un archivo |
| Despliegue | Una cámara en un lugar, desde que se instala hasta que se retira |
| Días-cámara | Días que las cámaras estuvieron funcionando, sumados |
| Estación | El sitio de muestreo; puede tener más de una cámara |
| Evento independiente | Una visita de una especie a una estación |
| Geocerca | Regla que descarta especies que no se esperan en el país |
| GPU | La tarjeta gráfica; hace el análisis mucho más rápido |
| MegaDetector | Modelo que encuentra animales, personas y vehículos |
| Recorte (ROI) | La parte de la imagen donde está el animal |
| SpeciesNet | Modelo que propone la especie |
| Taxonomía | Clase, orden, familia, género y especie |
| Umbral | Confianza mínima para aceptar una respuesta del modelo |

# referencias | Referencias científicas | Conceptos de monitoreo
busca: referencias bibliografia articulos cita chao mackenzie sollmann iannarilli
ver: riqueza, eventos, ocupacion

- Chao, A. et al. (2014). *Ecological Monographs* 84:45–67. Números de Hill, rarefacción y cobertura.
- MacKenzie, D. I. et al. (2002). *Ecology* 83:2248–2255. Ocupación y detectabilidad.
- Sollmann, R. et al. (2013). *Journal of Applied Ecology* 50. Límites de los índices de abundancia relativa.
- Iannarilli, F. et al. (2022). *Ecology and Evolution* e9408. Independencia de registros y sesgo en actividad.

# umbral | Umbral de confianza de MegaDetector | Detección
busca: umbral confianza sensibilidad megadetector configurar 0,50 bajo alto detecta de mas
vista: viewProcess
ver: sensibilidad, falsos, no-detecta

Define cuánta confianza necesita MegaDetector para pasar un archivo a «con animales». Va de 0,10 a 0,90 y el valor recomendado es 0,50.

{{umbral}}

| Umbral | Qué pasa |
|---|---|
| Más bajo | Encuentra animales pequeños, lejanos o de noche, con más falsos positivos por revisar |
| Más alto | Menos falsos positivos, pero puede dejar pasar animales difíciles |

> Antes de cambiarlo, pruébelo con una cámara y mire también los vacíos. No se puede cambiar mientras se procesa.

# conteo-automatico | Cómo cuenta crAIX los animales | Detección
busca: conteo contar automatico seguimiento individuos manada grupo numero caja
vista: viewProcess, viewReview
ver: conteo, individuos

En los videos, crAIX sigue a cada animal entre cuadros y le pone un número a su recuadro. Guarda un recorte por animal seguido.

El conteo es el máximo de animales vistos a la vez en un cuadro y debe repetirse en al menos dos. En las fotos, cada recuadro es un animal.

Si el número no es correcto, cámbielo en «Revisar» antes de aprobar.

# resultados | Qué archivos deja crAIX | Detección
busca: resultados salida carpetas archivos generados json csv detected people roi donde quedan guardados
ver: mover-campana, tabla-especies

Dentro de cada cámara, los archivos quedan separados:

| Carpeta | Contenido |
|---|---|
| detected_videos, detected_images | Con animales |
| no_animals_videos, no_animals_images | Vacíos |
| people_videos, people_images | Con personas y sin animales |
| ROI_animal_images | Un recorte por animal |
| ROI_descartados | Recortes que la revisión pasó a «sin animales» |

En la carpeta madre quedan los registros: `_craix_datos.db` (lo que usa crAIX), `video_detections.json` (copia para otros programas), `revision_humana.csv` y `resumen_etapa1.csv`.

> No borre ni renombre `_craix_datos.db`: ahí están las revisiones de la campaña.

# linea-tiempo | Cómo leer la línea de tiempo | Revisión
busca: trazabilidad linea de tiempo quien aprobo cuando bloque masivo deshecho historia archivo auditoria responsable
vista: viewTrace
ver: trazabilidad, deshacer, aprobar-bloque, resultados

«Trazabilidad» cuenta lo que se ha hecho en la campaña, de lo más reciente a lo más antiguo. Se arma sola con los registros que crAIX ya guarda; usted no tiene que anotar nada.

**Qué dice cada punto**

- Quién lo hizo: una persona, INGA o crAIX. Cada uno tiene su color.
- Qué hizo, cuándo y en qué cámaras.
- Las primeras imágenes. El botón de los archivos abre el listado completo, aunque sean miles.
- Con qué está relacionado: la propuesta de INGA de la que viene, o la decisión que la deshizo.

| Señal | Significado |
|---|---|
| «En bloque» | Varios archivos aprobados con un solo botón. No significa que se miraran uno por uno |
| «Deshecho» | La decisión ya no vale. Se conserva para que se sepa que existió |
| «Cambió después» | Alguien decidió otra cosa más tarde sobre ese archivo |

Las decisiones de a una, seguidas y de la misma persona, se juntan en un solo punto. No llevan la señal de bloque.

**La historia de un archivo.** En cualquier listado, «Su historia» deja solo lo que ha pasado con ese archivo.

**Las cifras de arriba** cuentan decisiones que siguen vigentes: aprobar dos veces lo mismo no suma dos.

> Las tablas de siempre siguen ahí, para Excel o CSV: «Tabla de detecciones» y «Tabla de especies».

# atajos | Atajos de teclado | Revisión
busca: atajos teclado teclas rapido shortcut
vista: viewReview, viewSpecies, viewSummary
ver: revisar, deshacer

| Dónde | Tecla | Acción |
|---|---|---|
| Revisar | A | Aprobar |
| Revisar | M | Mover al otro grupo |
| Revisar | R | Reabrir |
| Especies | A o Intro | Aceptar |
| Especies | 1 a 5 | Elegir una opción de SpeciesNet |
| Especies | 6 a 8 | Elegir una de «Se parece a…» |
| Especies | X | Sacar un archivo sin animales |
| Especies | T | Aplicar a todos los individuos del video |
| Todas | ↑ ↓ | Cambiar de archivo |
| Todas | Ctrl+Z, Ctrl+Y | Deshacer y rehacer |
| Todas | F1 | Ayuda de la pantalla actual |

# omitidos | Recuperar un animal que la IA no vio | Revisión
busca: animal omitido recuperar no detecto vacio sin animales marcar recuadro dibujar falso negativo
vista: viewReview
ver: revisar, conteo, no-detecta

1. En «Revisar», muestre los archivos sin animales.
2. Pause el video en el cuadro donde mejor se vea el animal.
3. Pulse la tecla M y dibuje un recuadro alrededor de cada animal.
4. Pulse Intro para guardar. Esc cancela sin mover nada.

El archivo pasa a «con animales» y cada recuadro queda como un recorte para identificar la especie.

# speciesnet | Cómo identifica SpeciesNet | Especies
busca: speciesnet identificar especie funciona familia genero orden umbral sube animal sin identificar
vista: viewSpecies
ver: vistas, probabilidades, geocerca, pais

SpeciesNet mira el recorte y otros momentos del mismo animal en el video, y promedia lo que ve. Guarda sus cinco mejores opciones.

Si ninguna especie alcanza el umbral, crAIX suma las opciones por género, familia, orden y clase, y se queda con el primer nivel que lo alcance. Por eso a veces dice «familia» y no una especie: duda entre dos parecidas.

> Cambiar el país o el umbral después no vuelve a correr el modelo. Se recalcula al instante.

# vistas | Mirar varios momentos del mismo animal | Especies
busca: varias vistas multivista multiples fotos momentos angulos rapida media completa metodo protocolo cpu
vista: viewSpecies
ver: speciesnet, probabilidades, confianza

Un solo cuadro puede salir movido, tapado o de espaldas. Por eso SpeciesNet mira el recorte y otros momentos del video, y promedia sus respuestas. En las fotos solo hay un momento.

Se elige en «Configurar identificación»:

| Opción | Mira |
|---|---|
| Rápida | Solo el recorte |
| Media | El recorte y 2 momentos más |
| Completa | El recorte y 5 momentos más |

La opción es parte del método: cambiarla puede cambiar la especie propuesta. No depende de la tarjeta gráfica, que solo cambia cuánto tarda.

Use la misma en toda la campaña y dígala en su informe. Si hay recortes sin verificar identificados con otra, crAIX ofrece volver a identificarlos. Lo que ya verificó una persona no cambia.

# probabilidades | Cómo leer las cinco opciones | Especies
busca: cinco opciones probabilidades predicciones top 5 porcentaje interpretar sugerencias
vista: viewSpecies
ver: confianza, speciesnet, se-parece

- **Una opción muy por encima de las demás:** el modelo no duda. Compruébela igual.
- **Dos opciones parejas:** suelen ser especies parecidas. Busque el rasgo que las separa.
- **Todas bajas:** el recorte es difícil. Mire el video antes de decidir.

Los porcentajes comparan especies entre sí, porque una persona ya confirmó que hay un animal. Si SpeciesNet dudó de que lo hubiera, crAIX lo avisa: mire ese recorte con más cuidado.

Si no es ninguna, escriba el nombre común o científico en el buscador. Si no se puede saber, deje el nivel que sí es seguro, como género o familia.

# geocerca | País y geocerca | Especies
busca: geocerca pais region geografica colombia especie no esperada descarta
vista: viewSpecies
ver: pais, speciesnet, agregar-especie

SpeciesNet conoce especies de todo el mundo. La geocerca evita aceptar una que no se espera en el país elegido: en ese caso sube a familia u orden.

Trabaja por **país**, no por municipio ni por altitud. Que una especie pase la geocerca no significa que viva en su sitio de muestreo.

# se-parece | Memoria visual: Se parece a… | Especies
busca: se parece memoria visual aprende aprendizaje referencia similitud parecido confirmadas
vista: viewSpecies
ver: probabilidades, confianza, privacidad

Compara el animal pendiente con los que una persona ya confirmó y muestra hasta tres especies parecidas.

- **Sugiere, nunca decide.** No cambia ninguna predicción.
- **Solo aprende de personas.** Una predicción sin verificar no cuenta, y las aceptadas en bloque tampoco.
- **No hace trampa.** Deja por fuera el mismo video y lo de esa cámara a menos de 30 minutos.
- **Se queda en este equipo.** Reiniciar una campaña no borra lo aprendido.

Si nada se parece lo suficiente, no muestra nada. Mejora cuando confirma animales de cámaras y momentos variados.

> Parecerse no es ser. Dos especies del mismo género pueden verse casi iguales en un recorte.

# esfuerzo | Esfuerzo de muestreo | Analítica
busca: esfuerzo muestreo dias camara estacion trampa instalacion retiro no calculable falla
vista: viewEco
ver: fechas-camaras, abundancia, sesgos

Son los días que las cámaras estuvieron funcionando de verdad:

`días-cámara = horas activas de cada cámara ÷ 24, sumadas`

crAIX necesita la instalación, el retiro y las fallas escritos por una persona. No los deduce de la primera y la última foto, porque una cámara puede funcionar días sin registrar nada.

> Si dice «No calculable», faltan esas fechas.

# abundancia | Abundancia relativa (IAR o RAI) | Analítica
busca: abundancia relativa iar rai tasa indice eventos 100 dias densidad poblacion formula
vista: viewEco
ver: eventos, esfuerzo, sesgos

`eventos independientes de la especie × 100 ÷ días-cámara`

Permite comparar lugares o periodos con distinto esfuerzo. Por ejemplo, 6 eventos en 200 días-cámara son 3 eventos por cada 100 días.

> No es densidad ni número de animales. Tampoco sirve para decir que una especie abunda más que otra: unas se detectan con más facilidad.

# riqueza | Riqueza, diversidad y cobertura | Analítica
busca: riqueza diversidad hill shannon simpson cobertura rarefaccion acumulacion curva especies indice
vista: viewEco
ver: sesgos, esfuerzo, referencias

- **Riqueza (q = 0):** cuántas especies se confirmaron.
- **q = 1 y q = 2:** números de Hill. Dan cada vez más peso a las especies registradas con más frecuencia.
- **Cobertura:** qué tan completo parece el inventario. Cerca de 1, faltarían pocas especies por registrar con ese método.
- **Rarefacción:** cuántas especies se esperarían con menos muestreo. Sirve para comparar.

Se calculan con ocasiones en que se detectó cada especie, no con el número de fotos. Se necesitan al menos dos unidades de muestreo comparables.

> Solo cuentan los registros verificados a nivel de especie. Los que quedaron en familia o género no suman.

Un registro cuenta cuando la especie fue aceptada, por una persona o por la IA. Para usar solo lo confirmado por personas, elija **Más filtros → Especie confirmada por → Solo personas**.

# ocupacion | Uso observado u ocupación ingenua | Analítica
busca: ocupacion ingenua uso observado estaciones deteccion historia presencia ausencia
vista: viewEco
ver: sesgos, esfuerzo, referencias

`estaciones donde se detectó ÷ estaciones con dato`

- **1:** la especie se confirmó ese día.
- **0, «no apareció»:** la cámara funcionó al menos 12 horas y todo lo de ese día está revisado. El mínimo se cambia en **Encuentros → Historia de detección**.
- **NA, «sin dato»:** la cámara funcionó menos, falta algo por revisar o las fechas no cuadran.

Se llama ingenua porque no corrige el hecho de que un animal puede estar y no ser detectado. Un modelo de ocupación sí lo hace, pero crAIX no lo calcula: exige más estaciones, campañas y covariables.

# horarios | Patrones de actividad | Analítica
busca: actividad horario hora diurno nocturno crepuscular sol patron histograma
vista: viewEco
ver: actividad, eventos, sesgos

Muestra a qué hora empieza cada evento. La fase (diurna, crepuscular o nocturna) sale de la altura del sol en la ubicación de la cámara. Sin coordenadas se usan franjas aproximadas y crAIX lo indica.

> Con menos de 10 registros no se muestran porcentajes: no alcanza para describir un patrón.

# reloj | Una cámara quedó con la fecha u hora mal | Problemas
busca: reloj fecha hora mal desconfigurada offset desfase exif corregir atrasada adelantada 2015 2000 zona pilas
vista: viewEco
ver: fechas-camaras, hora-camaras, horarios

Pasa al cambiar las pilas o si nadie puso la fecha. Se corrige en varias cámaras a la vez:

1. Busque una foto en la que sepa la hora verdadera, por ejemplo la de la instalación.
2. En «Analítica», abra «Datos de la campaña» y pulse «Corregir la hora».
3. Escriba lo que marcaba la cámara y la hora real, y marque las cámaras con ese mismo error.

La tabla muestra cómo quedaría la primera captura antes de guardar. Las fotos no cambian: se conserva la hora original y los análisis usan la corregida.

crAIX avisa en «Pendientes» cuando la fecha de una cámara no va con las demás.

> La corrección vale para toda la instalación. Si el reloj se dañó a mitad de la campaña, registre dos instalaciones y corrija solo la segunda.

# dos-equipos | Varias personas en la misma campaña | Entregas
busca: varias personas dos computadores equipos compartida onedrive servidor nas red multiusuario simultaneo bloqueada en uso mirar
ver: mover-campana, retomar

- **En el mismo computador:** pueden abrir varias ventanas. crAIX avisa si otra persona ya cambió lo que está viendo.
- **Carpeta de OneDrive, servidor o NAS:** por turnos. Mientras un computador la edita, los demás ven arriba quién es y solo pueden mirar. Al cerrar crAIX allá, sigue el otro. Si ese equipo se apagó de golpe, queda libre en unos 10 minutos.
- **A la vez:** repartan las cámaras en carpetas madre distintas, una por persona.

> OneDrive tarda en sincronizar y sin internet no avisa. Antes de turnarse, espere a que termine de sincronizar.

# mover-campana | Llevar una campaña a otro equipo | Entregas
busca: mover campaña trasladar otro computador equipo copiar portatil disco respaldo copia seguridad renombrar proyecto
ver: resultados, retomar

Copie la **carpeta madre completa**, con todo lo que tiene dentro. En el otro equipo, ábrala desde «Procesar».

Las revisiones viajan en la carpeta, que se puede mover o renombrar sin perderlas. La memoria de «Se parece a…» no viaja: es de cada equipo.

> Copie con crAIX cerrado, para que no quede un archivo a medias. Esa misma copia sirve de respaldo.

# formatos | Qué formato de entrega usar | Entregas
busca: exportar formato sib darwin core camtrap dp timelapse fotos videos recuadros zip excel compartir entregar
vista: viewSummary, viewEco
ver: sib, tabla-especies, informe

| Para | Use |
|---|---|
| Analizar en R o Excel | «Tablas para R y Excel», en Reportes, Exportar y descargar |
| Una fila por animal | La tabla de «Resumen», en Excel o CSV |
| Publicar en el SiB Colombia | Plantillas SiB, en Reportes |
| Intercambiar datos de fototrampeo | Camtrap DP |
| Seguir en el programa Timelapse | Timelapse |
| Compartir fotos y videos | El .zip, con o sin recuadros |
| Presentar resultados | El reporte visual |

Los originales no se tocan. crAIX no publica nada por su cuenta y su validación no reemplaza la del SiB.

# inga | Quién es INGA y cómo funciona | INGA
busca: inga quien es que es como funciona agente asistente auxiliar biologo ia inteligencia artificial afinar mejorar resultados precision chat
ver: agente-que, inga-ejemplos, inga-limites, agente

INGA es el auxiliar biólogo de crAIX. Usted le escribe o le habla como a un compañero de trabajo, y se encarga de dos cosas: **afinar los resultados** y **manejar crAIX por usted**.

**Por qué los resultados quedan más finos**

Los modelos automáticos son rápidos, pero miran cada animal por separado. INGA vuelve sobre lo dudoso y lo mira como lo haría un biólogo:

| Lo que deja el proceso automático | Lo que hace INGA |
|---|---|
| Una especie con poca confianza | Revisa tamaño, silueta, patrón, cola y patas, y propone la especie con sus razones |
| Un animal sin detectar | Lo señala en el video y propone agregarlo |
| Un animal contado dos veces | Propone quitar el repetido |
| Una rama o una sombra tomada por animal | Propone sacarla |
| Una especie que no vive en la zona | La pone en duda y se la muestra |
| Un video con un comportamiento llamativo | Lo describe por momentos |

**Cómo funciona**

1. crAIX procesa la campaña en su equipo.
2. INGA revisa lo que quedó con dudas y compara con la zona, los demás registros del mismo momento y lo que usted ya confirmó.
3. Le deja propuestas con la foto, el cambio, el motivo y su confianza.
4. Usted aprueba, corrige o rechaza. Solo entonces cambian los datos, y se puede deshacer.

**Para empezar**

Pulse el botón INGA o la burbuja de abajo a la derecha, conecte su cuenta una sola vez y escriba lo que necesita. No hay que aprender comandos.

# agente-que | Todo lo que puede hacer INGA | INGA
busca: inga agente puede hacer acciones funciones ubicaciones especies comportamiento informes coordenadas fallas cambios permisos manejar controlar
ver: inga, inga-ejemplos, inga-limites

Lo que usted hace con los botones, puede pedírselo a INGA.

| Tema | INGA puede |
|---|---|
| Procesar | Iniciar, pausar y retomar cámaras, y decirle cómo va |
| Detecciones | Revisar dudosas, agregar un animal omitido, quitar un repetido, corregir un conteo |
| Especies | Identificar, corregir una o muchas, agregar una especie al diccionario, volver a dejar una pendiente |
| Comportamiento | Ver un video por partes y describir qué hace el animal y en qué segundo |
| Cámaras | Guardar ubicaciones, fechas, marca, modelo, altura, sitio, fallas y traslados |
| Campaña | Cambiar nombre, responsables, país, sensibilidad y reglas de análisis |
| Preguntas | Consultar, contar, filtrar y comparar sus datos, también entre campañas |
| Informes | Hacer PDF, Word, Excel, página web o imagen, con gráficas, mapas y fotos |
| Entregas | Preparar SiB Colombia, Darwin Core, Camtrap DP, Timelapse y el .zip de fotos |
| Conservación | Señalar especies amenazadas y actualizar su estado |
| Tiempo | Iniciar, pausar y corregir el registro de horas de trabajo |
| crAIX | Abrir una pestaña, cambiar a modo oscuro, explicar cómo se hace algo |

Lo que cambia datos queda para su aprobación. Lo demás, como un informe o una consulta, lo hace de una vez.

# inga-ejemplos | Ejemplos de lo que puede pedirle a INGA | INGA
busca: inga ejemplos pedir preguntar escribir frases mensajes ubicaciones especies comportamiento informe que le digo
ver: agente-que, inga, inga-limites

Escriba con sus palabras. Estos son ejemplos para copiar y adaptar.

**Un trabajo completo, sin estar pendiente**

- *Procese estas 4 cámaras, apruebe las detecciones y deme las sugerencias de especies.*
- *Me voy: haga todo hasta las sugerencias y yo las reviso al volver.*

Diga las cámaras y hasta dónde llegar. INGA arma un solo plan, usted lo aprueba una vez y corre completo. Lo que tenga alerta lo deja para usted.

**Ubicaciones y cámaras**

- *Agregue estas ubicaciones: CAM01, 4.6010, -74.0720; CAM02, 4.6055, -74.0790.*
- *Le adjunto un Excel con las coordenadas. Guárdelas en cada cámara.*
- *La cámara CAM01 se instaló el 3 de marzo y se retiró el 20 de abril.*
- *La CAM02 estuvo dañada del 10 al 15 de marzo por humedad.*

**Quién hizo qué**

- *¿Quién aprobó las detecciones de la CAM03?*
- *¿Qué se aprobó en bloque esta semana y cuántos archivos fueron?*
- *¿Qué ha pasado con el archivo 05250017.MOV?*
- *¿Qué decisiones se deshicieron y quién las deshizo?*

**Cambios de especies**

- *En la cámara CAM03, lo que dice venado es un pecarí de collar. Cámbielo.*
- *Revise los felinos dudosos y dígame en qué se fijó.*
- *¿Por qué dice puma en el video 05250017?*
- *Agregue al diccionario la especie que falta: Aotus lemurinus, marteja.*

**Detecciones y conteos**

- *En el video 05250015 creo que falta un zaino. Revíselo.*
- *Ese animal está contado dos veces.*
- *Revise los videos sin animales de la CAM04.*

**Comportamiento**

- *Analice a fondo el comportamiento de este video.*
- *¿En qué segundo aparece la cría?*
- *¿En qué videos hay animales comiendo?*

**Preguntas sobre sus datos**

- *¿Cómo va la campaña y qué falta por revisar?*
- *¿A qué horas se mueve más el ocelote?*
- *¿Qué especies amenazadas hay y en qué cámaras?*
- *Compare esta campaña con la anterior.*
- *Muéstreme los paujiles de todas mis campañas.*

**Informes y entregas**

- *Haga un informe en Word solo de mamíferos, con el mapa de cámaras.*
- *Las fotos más grandes, y agregue una gráfica por mes.*
- *Un Excel con los registros de pecarí y sus conteos.*
- *Prepare la entrega para el SiB.*

**Varios pasos seguidos, a su manera**

- *Cuando termine esta campaña, empiece con Campaña 05.*
- *Apruebe las detecciones, identifique las especies y luego revíselas para yo aprobar las sugerencias.*

INGA hace un paso a la vez y sugiere el siguiente. Si usted le pide varios seguidos, le muestra el plan, usted lo aprueba una vez y crAIX lo cumple en orden. Lo que tenga alerta siempre espera por usted.

**Manejar crAIX**

- *Procese las cámaras que faltan.*
- *Cambie el nombre de la campaña.*
- *Deshaga la última decisión.*
- *¿Dónde agrego las fechas de instalación?*

> El botón + de la barra de escribir sube archivos, agrega el que está viendo y trae varios de estos pedidos ya empezados.

# conectar-ia | Usar crAIX desde Claude, ChatGPT y otras IA | INGA
busca: conectar conexion mcp claude chatgpt codex dot duet cowork otra ia agente servidor comando app escritorio cuenta pro plan
ver: inga, inga-ejemplos, privacidad

No tiene que abrir INGA para pedirle algo a crAIX. También puede pedírselo a la IA que ya usa, desde su propio programa. Elija cuál y siga los dibujos:

{{conexion}}

**Qué se conecta solo**

| Con su cuenta de | Qué hace usted |
|---|---|
| ChatGPT, dentro de crAIX | Pulsa «Continuar con ChatGPT» y entra. Nada más |
| Claude, en su app | Pulsa «Con mi plan», cierra Claude y lo abre de nuevo |
| Claude Code, dentro de crAIX | Inicia sesión. Nada más |
| ChatGPT, en su app | Abre INGA, entra a «Ajustes», luego a «Usar crAIX desde otras IA», y pulsa «Conectar» |

**Qué puede pedir desde esos programas**

- *¿Cómo va mi campaña en crAIX y qué falta por revisar?*
- *Procese las cámaras que faltan y avíseme qué quedó dudoso.*
- *Haga con crAIX un informe de mamíferos en Word.*
- *Busque los paujiles de todas mis campañas.*

Puede unirlo con otros trabajos en el mismo mensaje: *saque de crAIX los registros de ocelote y redacte el párrafo de resultados.*

**Agentes que trabajan en internet, como Dot y Claude Duet**

crAIX vive en su computador y no se abre a internet. Un agente que trabaja en internet no lo ve por sí solo:

- **Dot** puede pedir trabajo a su computador si usted se lo permite en la app de ChatGPT. Aún no está comprobado con crAIX.
- **Claude Duet** recibe los archivos que usted descargue de crAIX: informes, tablas o fotos.
- **Cowork**, en la app de Claude, sí puede usar crAIX con la app abierta. Las tareas programadas corren en internet: no cuente con crAIX en ellas.

**Si no aparece**

1. Cierre ese programa por completo, también junto al reloj de Windows, y ábralo de nuevo.
2. Con Claude, pulse «No aparece en Claude», arrastre el archivo de crAIX a la ventana de Claude e instálelo.
3. Pregúntele: *¿ves las herramientas de crAIX?*

> Las fotos que mire esa IA se envían a su proveedor, igual que con INGA. Conecte solo programas de confianza.

# inga-limites | Qué no hace INGA y cuándo revisar con cuidado | INGA
busca: inga limites error equivoca equivocacion confianza no puede aprobar costo cuenta conexion internet
ver: inga, privacidad, agente-que

**No hace**

- No aprueba por usted ni reemplaza su criterio.
- No borra fotos ni videos.
- No ve sus claves ni abre carpetas que usted no haya autorizado.

**Revise con más cuidado cuando**

- La toma es de noche, lejana, movida o muestra solo una parte del animal.
- La especie se parece a otra: felinos pequeños, roedores y muchas aves.
- Es un animal raro para la zona o el primer registro de la campaña.

El porcentaje es la confianza que declara INGA. No es una probabilidad comprobada de acierto.

**Conexión y costo**

INGA necesita internet y una cuenta conectada: usa los límites de su plan. El resto de crAIX funciona sin internet y sin INGA.

# privacidad | Qué sale de su equipo | INGA
busca: privacidad datos salen enviar internet seguridad personas rostro imagenes proveedor openai anthropic
ver: sin-internet, agente-que

Sin INGA, sus fotos y videos no salen del computador.

Con ChatGPT o Claude, las imágenes que mira INGA van a ese proveedor. No se envía nada de las carpetas de personas, y en los demás archivos marcados con personas se difuminan las que MegaDetector encuentre. **Una persona que MegaDetector no vea no se difumina.**

# lento | El procesamiento es lento | Problemas
busca: lento demora demorado tarda mucho rendimiento velocidad acelerar optimizar congela
vista: viewProcess
ver: gpu-no, gpu, retomar

{{estado}}

1. Mire arriba a la derecha. Si dice «CPU», no se está usando la tarjeta gráfica: es la causa más común.
2. Al terminar, el cuadro «Rendimiento» dice qué marcó el ritmo.
3. Si fue la lectura de los archivos, copie la campaña a un disco interno. Los discos externos y las carpetas de red son más lentos.
4. Cierre otros programas pesados si queda poca memoria.

Sin tarjeta gráfica, cuente unos 2 segundos por foto. Déjelo de noche: si se detiene, sigue donde iba.

# gpu-no | No reconoce la tarjeta gráfica | Problemas
busca: gpu tarjeta grafica nvidia cuda no reconoce no funciona cpu driver controlador
vista: viewProcess
ver: gpu, lento

{{estado}}

- crAIX acelera con tarjetas **NVIDIA**. Con otras trabaja en CPU: funciona, pero más lento.
- Si tiene una NVIDIA y dice «CPU», actualice su controlador desde NVIDIA y reinicie el equipo.
- Si sigue igual, abra «Estado del sistema», guarde el informe y envíelo a quien le dio crAIX.

# no-detecta | No encuentra animales que sí están | Problemas
busca: no detecta no encuentra animales omite faltan vacios sensibilidad
vista: viewProcess, viewReview
ver: umbral, omitidos, falsos

1. Recupere ese animal a mano en «Revisar».
2. Si pasa seguido, baje un poco el umbral, por ejemplo a 0,35, y pruebe con una cámara.
3. Revise la imagen: lente sucio, vegetación muy cerca o animales muy lejanos son difíciles para cualquier modelo.

# no-camaras | No aparecen mis cámaras o archivos | Problemas
busca: no aparecen camaras vacia carpeta archivos no salen no encuentra videos lista
vista: viewProcess
ver: carpetas, abrir-campana

- Elija la carpeta que **contiene** las carpetas de las cámaras, no una cámara.
- Compruebe el formato: videos .mp4, .mov o .avi; fotos .jpg, .jpeg o .png.
- Si acaba de copiar archivos, pulse el botón de actualizar junto a la carpeta.

# danados | Videos dañados o que no se ven | Problemas
busca: video dañado negro corrupto cortado ilegible no abre no se ve reintentar error lectura decodificacion
vista: viewProcess
ver: no-camaras, resultados

Un archivo que no se puede leer **no cuenta como vacío**. Se queda en la carpeta de su cámara y aparece en «Cámaras» con el motivo y el botón «Reintentar».

Vuelva a copiarlo desde la tarjeta de memoria y reintente. Si tampoco abre en otro programa, el archivo está dañado.

# etapa-bloqueada | Una etapa tiene candado | Problemas
busca: bloqueada bloqueado candado no deja entrar pestaña etapa no abre resumen especies
vista: viewProcess, viewReview, viewSpecies
ver: que-es, aprobar-bloque

Las etapas se abren en orden:

- **Revisar:** cuando hay archivos procesados. Puede revisar mientras el resto se procesa.
- **Identificar especies:** al terminar la revisión. Después queda abierta.
- **Resumen:** cuando ya hay especies verificadas.

# apagon | Se fue la luz o se cerró crAIX | Problemas
busca: apagon luz se cerro cierra programa recuperar perdi reinicio bloqueo pagina desactualizada
ver: retomar, danados

Abra crAIX y la misma carpeta. Las decisiones guardadas siguen ahí, y si un movimiento quedó a medias se termina solo. Luego inicie otra vez para continuar con lo pendiente.

Si la página dice que quedó desactualizada, recárguela con F5.

# memoria | Falta memoria | Problemas
busca: memoria ram vram llena insuficiente comportamiento no hay memoria disponible
vista: viewSummary
ver: lento, comportamiento

El análisis de comportamiento en este equipo carga un modelo grande. Si dice que falta memoria:

1. Cierre el navegador que no use, videollamadas y otros programas pesados.
2. Espere a que termine el procesamiento o la identificación de especies.
3. Vuelva a intentarlo. También puede analizar con Claude o ChatGPT.

# acerca | Autoría, licencia y créditos | Acerca de
busca: autor licencia creditos version citar gpl quien hizo institucion mineros
ver: que-es, referencias

**crAIX** es de Juan Diego Sánchez Cardona, ingeniero mecatrónico del área de Tecnología de Mineros Aluvial S.A.S. BIC, con la colaboración del área de Ecosistemas.

Es software libre con licencia GPL-3.0 o posterior: se puede usar, estudiar, modificar y compartir. Se ofrece sin garantía.

- **MegaDetector:** licencia MIT
- **YOLOv5:** GPL-3.0
- **SpeciesNet:** Apache 2.0
- **Qwen3.5 4B:** Apache 2.0
- **llama.cpp:** MIT
- **Canto del paujil:** Christoph Moning, iNaturalist 157636960, CC BY 4.0

La versión instalada aparece en «Estado del sistema». Inclúyala si cita el programa.
