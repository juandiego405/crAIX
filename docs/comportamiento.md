# Analizar comportamiento

En **Resumen → Analizar comportamiento**, una IA mira los videos y sugiere qué hace cada animal: lleva algo en la boca, está con cría,
interactúa, come o bebe, busca en el suelo, corre, está en una rama, vuela, se rasca, mira a la cámara o se desplaza.

- Solo entran los **videos con la especie confirmada por una persona**. Lo que aceptó la IA no basta. Las fotos no se analizan.
- Todo queda como **sugerido** hasta que una persona lo confirma o lo corrige. El filtro «Comportamiento por confirmar» muestra primero lo
  destacado: algo en la boca, crías e interacciones.
- Si se detiene, lo analizado se conserva y la próxima vez sigue con lo que falta. Un video se repite solo si cambian su especie o su conteo.

## Con qué analizar

| | Costo | Qué sale del equipo |
|---|---|---|
| En este equipo | Gratis; descarga única de 3,4 GB | Nada |
| Claude | Por uso, con su clave | 8 cuadros y una ampliación por video |
| ChatGPT | De su suscripción | Lo mismo |

La ventana muestra el tiempo, los tokens y el valor aproximados antes de empezar. Son estimaciones: se ajustan con lo que tarde y gaste cada
análisis real en ese equipo. A la nube nunca sale la imagen de una persona si `agente.personas` lo impide.

## El modelo local

Qwen3.5 4B con llama.cpp (Vulkan). Se baja una vez a `models/comportamiento/` y se comprueba la huella SHA-256 de cada archivo; en un equipo
sin internet se puede copiar esa carpeta. Necesita unos 5 GB de memoria libre. Si crAIX empieza a procesar, el análisis se pausa y sigue después.

En una prueba con 17 videos encontró las 22 conductas que había e inventó dos. Es una prueba pequeña y de una sola región: por eso todo se
confirma.

## Qué pone crAIX y no la IA

Si el animal se desplaza, cuánto tiempo está a la vista y si hay varios sale de los recorridos y conteos de crAIX. Lo guardado está en
`_craix_agente/comportamiento.json`; **Descargar tabla** lo entrega en CSV, con una columna por conducta.
