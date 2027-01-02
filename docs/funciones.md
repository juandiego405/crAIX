# Todo lo que hace crAIX

Lista completa de funciones de la versión 0.4.2, escrita para quien evalúa, compara o describe crAIX. Cada punto existe en el programa. Lo que no hace está
[al final](#lo-que-craix-no-hace). Para aprender a usarlo, vea el [manual](uso.md).

## Ficha rápida

| | |
|---|---|
| Qué es | Programa de escritorio para campañas de fototrampeo, de la tarjeta de memoria al informe |
| Para quién | Biólogos, consultoras, reservas, universidades y áreas ambientales. No hay que programar |
| Dónde trabaja | En el computador de la persona. La pantalla se abre en el navegador, pero nada se publica en internet |
| Licencia | Código abierto, GPL-3.0 o posterior |
| Idiomas | Español, inglés, portugués y francés: pantalla, ayuda, especies e informes. INGA conversa en el idioma en que le escriban |
| Sistema | Windows 10 y 11. Linux, experimental. macOS, sin probar |
| Tarjeta gráfica | Recomendada (NVIDIA). Funciona sin ella, más lento |
| Entrada | Videos MP4, MOV y AVI; fotos JPG, JPEG y PNG; una subcarpeta por cámara |
| Salida | Excel, CSV, Word, PDF, HTML, PNG, plantillas del SiB Colombia, Darwin Core Archive, Camtrap DP 1.0.2, Timelapse y .zip de fotos y videos |
| Modelos | MegaDetector v5a, SpeciesNet 4.0.3a, Qwen3.5 4B (comportamiento) y Whisper (dictado), todos en el equipo |
| Autor | Juan Diego Sánchez Cardona, ingeniero mecatrónico del área de Tecnología de Mineros Aluvial S.A.S. BIC (Colombia) |
| Colaboración | Área de Ecosistemas de la misma compañía |

## 1. Procesar: detectar y contar

- Encuentra animales, personas y vehículos en videos y fotos con MegaDetector, y los separa en carpetas: con animales, sin animales y personas.
- En videos sigue a cada animal entre cuadros y guarda un recorte por individuo.
- Cuenta individuos con un criterio declarado: el máximo de animales visibles **a la vez**. No suma los que entran y salen.
- Muestra el avance en vivo, por cámara. Se puede detener y seguir después; retoma tras un cierre o un corte de luz.
- Permite revisar lo que ya salió mientras sigue procesando.
- Deja aparte los archivos dañados, con el motivo y un botón para reintentar. No cuentan como «sin animales».
- La sensibilidad se cambia desde la pantalla.

## 2. Revisar: la persona confirma

- Aprobar, o pasar un archivo entre «con animales» y «sin animales».
- Agregar un animal que la IA no vio: se detiene el video y se dibuja un recuadro por individuo.
- Quitar un individuo repetido y corregir el conteo.
- Aprobar muchos archivos de una vez, con resumen previo.
- Deshacer y rehacer cada decisión, con botones o teclado.
- Si dos ventanas deciden sobre lo mismo, avisa y no pisa la decisión anterior.

## 3. Identificar especies

- SpeciesNet propone la especie mirando varios momentos del mismo animal, con sus cinco mejores opciones.
- **Geocerca por país:** si la especie más probable no se espera en el país, sube a familia u orden. Colombia es el país inicial y se puede cambiar.
- Si la confianza no alcanza, responde género, familia, orden o clase en vez de adivinar.
- **«Se parece a…»:** memoria visual de los animales que una persona ya confirmó en ese equipo. Sugiere hasta tres especies, también de las agregadas a mano.
- Búsqueda por nombre común, local o científico, y diccionario propio para especies que SpeciesNet no conoce.
- Aplicar la misma especie a toda una manada del video.
- Cambiar el país o el umbral sin volver a correr el modelo.

## 4. Resumen

- Videos y fotos completos con el recuadro y el nombre de cada animal, siguiéndolo en el video.
- Filtros por especie, cámara y estado.
- Descarga de la tabla de resultados, y de cualquier foto o video con o sin recuadros y nombres.
- **Impacto de la IA:** cuánto acertó en cada fase frente a lo que decidió la persona.

### Comportamiento

- Un modelo multimodal local (Qwen3.5 4B, instalado por defecto en Windows) mira los videos sin internet y sugiere estas conductas: lleva algo en la boca, con cría, interactúan, come o bebe, busca en el suelo, corre, en rama o tronco, vuela,
  se rasca, acicala o marca, mira a la cámara, varios animales y se desplaza.
- Se hace para un video o para todos. También hay un análisis detallado por momentos con INGA.
- Todo queda como sugerido hasta que una persona lo confirma o corrige.

## 5. Analítica ecológica

Fórmulas y criterios en [analitica.md](analitica.md).

| Análisis | Qué entrega |
|---|---|
| Esfuerzo | Días-cámara y días-estación según instalación, retiro y fallas. Sin esas fechas dice «No calculable» |
| Eventos independientes | 30 minutos por defecto, ajustable, encadenado o anclado; compara varios umbrales |
| Abundancia relativa (IAR o RAI) | Eventos por 100 días, de la campaña y por sitio |
| Historia de detección | Matriz 1, 0 o NA por especie, sitio y ocasión, para modelos de ocupación |
| Uso observado | Ocupación ingenua |
| Comunidad | Riqueza, números de Hill, cobertura, rarefacción y acumulación |
| Actividad | Horario y fase diurna, crepuscular o nocturna según la altura del sol en cada sitio; calendario |
| Grupos | Tamaño de grupo observado por especie |
| Mapa | Cámaras, encuentros por especie y número de especies por cámara. Admite ortofotos propias |
| Conservación | Nombres por GBIF y lista nacional de especies amenazadas (Resolución 0126 de 2024). UICN y CITES, si la organización tiene credencial |
| Calidad | Pendientes, fechas estimadas, duplicados, archivos ilegibles y cámaras con el reloj dudoso |
| Campañas | Registro de todas las del equipo y comparación de la composición de especies entre dos |

- **Hora de las cámaras:** se corrigen varias a la vez escribiendo qué marcaban y la hora real. La original se conserva.
- **Ubicaciones:** del GPS de los archivos, a mano, en el mapa o desde Excel, CSV, GPX, KML o GeoJSON; en varios sistemas de coordenadas, incluido MAGNA-SIRGAS Origen Nacional.
- **Traslados, fallas, cebo, hábitat, altura** y demás condiciones de cada instalación.
- Cada cifra abre los registros que la sustentan.

## 6. Informes y entregas

- Informe con el logo de la organización: HTML, PDF, Word, PNG o Excel. Se puede pedir por especie, cámara o fechas.
- **Plantilla propia:** los colores salen del logo y se pueden cambiar, con vista previa. crAIX solo firma al pie.
- **Plantilla científica:** sobria, con secciones numeradas, métodos, versiones de los modelos y referencias.
- **Tablas para R y Excel:** un archivo con registros, eventos, esfuerzo, IAR, matriz de detección, covariables y curva de especies.
- **SiB Colombia:** llena las plantillas oficiales que usted carga, y antes señala lo que falta.
- **Darwin Core Archive** y **Camtrap DP 1.0.2** (el estándar que aceptan GBIF y camtrapR).
- **Timelapse:** archivo de reconocimiento importable.
- Coordenadas generalizables para proteger especies sensibles.

Nada se publica automáticamente, y la revisión de crAIX no reemplaza la del SiB.

## 7. INGA, el agente de IA

Es opcional. Detalle en [inga.md](inga.md).

- Mira lo dudoso, propone especie, individuo faltante, repetido o falso positivo, con razones y confianza. **La persona decide.**
- Responde preguntas sobre los datos, busca una especie en todas las campañas, hace gráficas, tablas e informes.
- Maneja la aplicación: ubicaciones, fechas, fallas, traslados, reglas de análisis, exportaciones y planes de varios pasos que la persona aprueba una vez.
- Recibe fotos, tablas y documentos adjuntos, y dictado por voz que se transcribe en el equipo.
- Mide su propio acierto contra registros ya confirmados, y muestra cuánto consume.
- Se conecta con ChatGPT, Claude, una clave de API, Claude Code o un modelo local de Ollama. Con Ollama las imágenes no salen del equipo.
- **Servidor MCP** con decenas de herramientas para usar crAIX desde Claude, ChatGPT u otro cliente. Lista completa: [referencia.md](referencia.md).

## 8. Trazabilidad y seguridad de los datos

- Línea de tiempo de quién decidió qué, cuándo, sobre qué archivo, si fue en bloque y si se deshizo. Distingue a la IA de las personas.
- Base SQLite por campaña. Una decisión queda completa o no queda, aunque se corte la luz. Ver [integridad.md](integridad.md).
- Respaldo de cada cambio en los datos de la campaña, con restauración.
- Carpetas compartidas por turnos: mientras un computador edita, los demás ven cuál es y solo miran.
- Los originales no se modifican ni se borran; al procesar se ordenan en subcarpetas de su cámara.
- Las claves se guardan en el almacén de credenciales de Windows.

## 9. Otras

- Registro del tiempo de trabajo e informe de ahorro **estimado** frente a tiempos manuales de referencia, que cada equipo puede calibrar.
- Cuatro idiomas. Las traducciones se hicieron con ayuda de IA; las correcciones son bienvenidas. Los nombres en inglés son los de SpeciesNet; en portugués y francés vienen de Wikidata, y donde no hay uno aparece el científico. Los archivos de datos y la trazabilidad se guardan siempre igual, sin importar el idioma.
- Los nombres de especies se buscan en cualquiera de los cuatro idiomas o por el nombre científico.
- Logo de la organización, modo oscuro, atajos de teclado y centro de ayuda sin internet, con buscador y recorrido.
- API local documentada, para integrarlo con otros programas.

## Privacidad

| Situación | Qué sale del equipo |
|---|---|
| Sin INGA | Ninguna foto ni video |
| INGA con un modelo local de Ollama | Ninguna foto ni video |
| INGA con Claude o ChatGPT | Las imágenes que INGA mira. Nunca las carpetas de personas; en los demás archivos marcados con personas se difuminan las que MegaDetector detecte |
| Actualizar fuentes de conservación | Solo nombres científicos |
| Mapa con fondo en línea | La petición de las imágenes del mapa de esa zona. Hay una opción sin fondo |

Una persona que MegaDetector no detecte no se difumina. crAIX ayuda a proteger datos, pero **no garantiza por sí solo el cumplimiento legal**: eso depende también de cómo cada
organización guarde y comparta sus archivos.

## Velocidad medida

En un portátil con Core i7-13620H y RTX 5060, MegaDetector tardó unos 0,06 segundos por foto con la tarjeta y unos 2 segundos sin ella. Es solo la detección: no incluye leer, mover ni
identificar la especie. Un video equivale a varias decenas de fotos.

## Lo que crAIX no hace

- No calcula densidad, tamaño de población ni ocupación corregida por detectabilidad. Entrega las tablas para hacerlo en R.
- No reconoce individuos por sus manchas ni los sigue entre videos.
- No permite edición simultánea de una campaña desde varios computadores, ni tiene servidor central o versión web.
- No une dos campañas en una. Sus tablas se juntan en Excel o R.
- No reentrena MegaDetector ni SpeciesNet con sus correcciones.
- No arrastra los bordes de un recuadro existente: se agrega el animal que falta o se quita el repetido. INGA sí puede proponer un recorte mejor.
- No crea clips resumidos: muestra los videos completos.
- No reemplaza al biólogo. Los modelos se equivocan, sobre todo de noche, de lejos y con especies parecidas.

## Cifras: cuáles son ciertas

Las únicas publicadas por el proyecto son las de **Velocidad medida** y la prueba de conductas de [comportamiento.md](comportamiento.md). **No hay un porcentaje oficial de ahorro de tiempo ni
de acierto**: dependen de cada campaña. crAIX permite medir los dos con datos propios, en «Impacto de la IA» y en el registro de tiempos.

## Preguntas que suelen responderse mal

| Pregunta | Respuesta |
|---|---|
| ¿Está en versión 0.1? | No. Es la 0.4.2 e incluye SpeciesNet y Analítica |
| ¿Hay que pasar a R para el esfuerzo y el RAI? | No, los calcula crAIX. R hace falta para modelos de ocupación o densidad |
| ¿Sube las fotos a la nube? | No. Solo las que mire INGA, si se conecta a Claude o ChatGPT |
| ¿Hay que pagar? | crAIX no cobra. INGA usa el plan o la clave de quien la conecte; con un modelo local no cuesta |
| ¿Dónde se corrige la hora de las cámaras? | En Analítica, Datos de la campaña |
| ¿Está solo en español? | No. También en inglés, portugués y francés |
| ¿Hay instalador? | Sí, con los modelos incluidos, pero se pide al autor: no está publicado en GitHub. Desde el código se instala con `instalar.bat` |
