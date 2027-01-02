# Analizar comportamiento

En **Resumen → Analizar comportamiento**, una IA mira los videos y sugiere qué hace cada animal: lleva algo en la boca, está con cría,
interactúa, come o bebe, busca en el suelo, corre, está en una rama, vuela, se rasca, mira a la cámara o se desplaza.

- En **Analizar comportamiento** solo entran los **videos con la especie confirmada por una persona**. Lo que aceptó la IA no basta. El análisis
  detallado de un video sí acepta cualquiera que diga «Verificado». Las fotos no se analizan.
- Todo queda como **sugerido** hasta que una persona lo revisa en la tarjeta **Comportamiento**, bajo los individuos del video. **Corregir** cambia
  las conductas y la descripción; **Eliminar** borra el análisis (no el video), que queda por analizar y anotado en la bitácora.
  **Ctrl+Z** y **Ctrl+Y** deshacen y rehacen esas decisiones mientras crAIX siga abierto. El filtro «Comportamiento por confirmar» muestra primero lo
  destacado: algo en la boca, crías e interacciones.
- Si se detiene, lo analizado se conserva y la próxima vez sigue con lo que falta. Un video se repite solo si cambian su especie o su conteo.

## Mirada rápida o análisis detallado

- **Analizar este video**, en la tarjeta de cada video, hace la misma mirada rápida a uno solo, en este equipo. Acepta cualquier video que diga
  «Verificado». **Analizar otra vez** lo repite: si una persona ya lo revisó, lo suyo no cambia; aparecen los dos y ella elige.
  Mientras corre, una barra muestra el avance: con un solo video es una estimación según lo que tarda en este equipo y solo se llena al
  terminar. Si la persona pasó a otro archivo o etapa, un aviso con **Ver y confirmar** queda en pantalla hasta que lo cierre.
- **Analizar comportamiento** es para muchos videos: la IA ve unos pocos cuadros de cada uno. Sirve para encontrar los interesantes, pero puede
  pasar por alto detalles.
- **Análisis detallado con INGA**, en la tarjeta de cada video, abre el chat con el pedido ya escrito. Mira ese video por partes; la
  persona lo revisa y lo envía. Al terminar, INGA lo guarda con `propose_behavior` en la misma tarjeta, como sugerencia: resumen, conductas y
  detalle por momentos. La persona lo confirma, lo corrige o lo elimina. Reemplaza una sugerencia anterior (queda en la bitácora), pero nunca lo ya
  revisado por una persona: ahí aparecen los dos y ella elige. Envía imágenes a la IA conectada y usa tokens.

## Con qué analizar

| | Costo | Qué sale del equipo |
|---|---|---|
| En este equipo | Gratis; viene incluido (3,4 GB, una sola descarga si se instaló desde el código) | Nada |
| Claude | Del cupo de su plan (Claude Code) | Los mismos cuadros en una sola imagen por video |
| Claude con clave de API | Por uso; solo aparece si hay una clave guardada | 8 cuadros y una ampliación por video |
| ChatGPT | De su suscripción | Lo mismo |

La ventana muestra el tiempo, los tokens y el valor aproximados antes de empezar. Son estimaciones: se ajustan con lo que tarde y gaste cada
análisis real en ese equipo. A la nube nunca sale la imagen de una persona si `agente.personas` lo impide.

## El modelo local

Qwen3.5 4B con llama.cpp (Vulkan). Se baja una vez a `models/comportamiento/` y se comprueba la huella SHA-256 de cada archivo; en un equipo
sin internet se puede copiar esa carpeta. Con una tarjeta NVIDIA que tenga unos 5 GB libres necesita 1,4 GB de RAM libre; sin ella, 5 GB. Si crAIX empieza a procesar, el análisis se pausa y sigue después.

En una prueba con 17 videos encontró las 22 conductas que había e inventó dos. Es una prueba pequeña y de una sola región: por eso todo se
confirma.

## Qué pone crAIX y no la IA

Si el animal se desplaza, cuánto tiempo está a la vista y si hay varios sale de los recorridos y conteos de crAIX. Lo guardado está en
`_craix_agente/comportamiento.json`; **Descargar tabla** lo entrega en CSV, con una columna por conducta.
