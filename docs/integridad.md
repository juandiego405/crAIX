# Integridad de los datos: dos ediciones a la vez

Qué garantiza crAIX cuando dos procesos, dos pestañas o la persona y el agente cambian la misma campaña, y qué no.

## El fallo corregido

`detections_json.update` leía, modificaba y guardaba en operaciones separadas, protegidas solo dentro de un proceso. Dos procesos leían la misma versión y el último en guardar borraba lo del otro, sin error. Reproducido con datos sintéticos: 50 ediciones por proceso debían dejar `[50, 50, 100]` y dejaban `[35, 18, 53]`. Afectaba a la ruta general y a la de `files`/`crops` cuando no encontraba el archivo; la búsqueda directa (`_some`) ya era transaccional.

## Cómo funciona ahora

| Dato | Protección | Si hay choque |
|---|---|---|
| Registros (`_craix_datos.db`) | `update`: leer, cambiar y guardar en una transacción `BEGIN IMMEDIATE` | Espera su turno hasta 10 s; después, `Busy` y no cambia nada |
| Decisión larga sobre los registros | `versioned()` y `save(..., expected=versión)` | `Conflict`, no cambia nada. Para procesos; las pantallas usan la versión por registro |
| Decisión tomada en una pantalla (especie, aprobar, mover, sacar, quitar individuo) | La pantalla envía la versión que mostraba (`seen`) | `Stale` (409): crAIX muestra lo que hay y lo que eligió la persona, y ella decide |
| Ficha de Analítica (`proyecto.json`) | Número `revision` que sube en cada guardado | `Conflict` |
| Revisión humana (CSV, recortes y registro) | `one_at_a_time`: una decisión termina antes de la siguiente | La segunda se comprueba sobre lo que dejó la primera |
| Datos del agente, tiempos, taxonomía | Un solo crAIX por campaña en cada equipo (`storage/escritor.py`) | `InUse` antes de editar; mirar siempre se puede |
| El propio bloqueo no se puede comprobar (permisos, disco) | Sin certeza no se escribe; cada intento vuelve a comprobarlo | `LockUnavailable`; mirar siempre se puede |

Todos estos errores son `StoreError`. La pantalla recibe el texto; el código HTTP es 409, o 400 en las rutas que ya convertían los errores de datos.

## Transacciones y efectos externos

- El cambio (`fn`) se ejecuta **una sola vez**. Si la base se daña después de ejecutarlo no se repite: pudo mover un recorte.
- Los avisos (`on_save`) y la copia en JSON salen después de confirmar.
- Mover un recorte es un cambio de nombre en el mismo disco y va dentro de la transacción. Si no se guarda, vuelve a su sitio y se borra lo recién creado.
- **Diario de decisiones** (`storage/operaciones.py`, `_craix_operacion.jsonl`): cada decisión de la persona o del agente anota en disco lo que va a mover y la línea de trazabilidad *antes* de hacerlo. El registro se guarda con el número de la operación en la misma transacción. Tras un corte, al abrir la campaña o antes de la siguiente decisión: si el registro no se guardó, los archivos vuelven; si se guardó, se completa la trazabilidad. Queda un aviso en Procesar. Si un archivo está en uso, el diario se conserva y no se acepta otra decisión hasta terminarlo.
- Videos y fotos: la detección usa el diario `traslados`, que `recover` termina o deshace al volver. Una segunda ventana no «recupera» lo que la primera está moviendo.
- Antes de decidir se comprueba que el CSV de trazabilidad se pueda escribir (Excel lo bloquea).

- Windows no deja reemplazar un archivo que otro está leyendo. Guardar y leer la ficha de Analítica se reintenta; antes fallaba con «Acceso denegado» (fue la causa de la prueba que se colgó).

## Pantalla desactualizada

La versión es una huella de lo que se ve: en especies, la decisión y lo que propone el modelo; en Revisar, la última línea de trazabilidad del archivo. Dos individuos distintos del mismo archivo no chocan, y elegir lo mismo que ya está tampoco. Sin `seen` (agente, versiones anteriores de la página) no se comprueba.

## Compatibilidad

Las campañas que solo tienen JSON se convierten igual que antes, una sola vez aunque entren dos procesos. Las fichas sin `revision` cuentan como versión 0. No cambia el esquema de la base.

## Limitaciones

- **Dos equipos sobre la misma carpeta de OneDrive o de red:** no comparten bloqueos. Tampoco dos usuarios de Windows en el mismo equipo.
- **Una versión anterior de crAIX abierta a la vez** no conoce el bloqueo.
- **Sin aviso de pantalla desactualizada:** los formularios de la ficha de Analítica, el comportamiento y agregar individuos. Las aprobaciones en bloque solo tocan lo que siga pendiente.
- **El diario cubre las decisiones de Revisar y Especies.** Los archivos movidos en la detección usan `traslados`.
- **Cortes probados:** el proceso terminado de golpe. No se probó un corte de luz real; ahí depende también del disco.

## Pruebas

`tests/test_concurrencia.py`, con procesos reales y datos sintéticos: rutas general, `files`, `crops` y archivo ausente (100 ediciones cada una), campaña solo con JSON, 100 decisiones con versión, proceso cortado al guardar y al mover, base ocupada, segunda ventana y correcciones que fallan a mitad.

`tests/test_decisiones_cortadas.py`: cinco decisiones (corregir, deshacer, especie, quitar y devolver individuo) cortadas en hasta cinco puntos cada una, comparando archivos, registros y trazabilidad; pestañas desactualizadas; bloqueo inaccesible.

`tests/datos/identificacion_especies.csv` es ficticio y reemplaza la entrega real en la prueba de ecología.
