# Integridad de los datos: dos ediciones a la vez

Qué garantiza crAIX cuando dos procesos, dos pestañas o la persona y el agente cambian la misma campaña, y qué no.

## El fallo corregido

`detections_json.update` leía, modificaba y guardaba en operaciones separadas, protegidas solo dentro de un proceso. Dos procesos leían la misma versión y el último en guardar borraba lo del otro, sin error. Reproducido con datos sintéticos: 50 ediciones por proceso debían dejar `[50, 50, 100]` y dejaban `[35, 18, 53]`. Afectaba a la ruta general y a la de `files`/`crops` cuando no encontraba el archivo; la búsqueda directa (`_some`) ya era transaccional.

## Cómo funciona ahora

| Dato | Protección | Si hay choque |
|---|---|---|
| Registros (`_craix_datos.db`) | `update`: leer, cambiar y guardar en una transacción `BEGIN IMMEDIATE` | Espera su turno hasta 10 s; después, `Busy` y no cambia nada |
| Decisión larga sobre los registros | `versioned()` y `save(..., expected=versión)` | `Conflict`, no cambia nada. Disponible; ninguna pantalla lo usa todavía |
| Ficha de Analítica (`proyecto.json`) | Número `revision` que sube en cada guardado | `Conflict` |
| Revisión humana (CSV, recortes y registro) | `one_at_a_time`: una decisión termina antes de la siguiente | La segunda se comprueba sobre lo que dejó la primera |
| Datos del agente, tiempos, taxonomía | Un solo crAIX por campaña en cada equipo (`storage/escritor.py`) | `InUse` antes de editar; mirar siempre se puede |

Los tres errores son `StoreError`. La pantalla recibe el texto; el código HTTP es 409, o 400 en las rutas que ya convertían los errores de datos.

## Transacciones y efectos externos

- El cambio (`fn`) se ejecuta **una sola vez**. Si la base se daña después de ejecutarlo no se repite: pudo mover un recorte.
- Los avisos (`on_save`) y la copia en JSON salen después de confirmar.
- Mover un recorte es un cambio de nombre en el mismo disco y va dentro de la transacción. Si no se guarda, `moving` lo devuelve a su sitio y borra lo recién creado.
- Videos y fotos: la detección usa el diario `traslados`, que `recover` termina o deshace al volver. Una segunda ventana no «recupera» lo que la primera está moviendo.
- Antes de decidir se comprueba que el CSV de trazabilidad se pueda escribir (Excel lo bloquea).

## Compatibilidad

Las campañas que solo tienen JSON se convierten igual que antes, una sola vez aunque entren dos procesos. Las fichas sin `revision` cuentan como versión 0. No cambia el esquema de la base.

## Limitaciones

- **Dos equipos sobre la misma carpeta de OneDrive o de red:** no comparten bloqueos. Tampoco dos usuarios de Windows en el mismo equipo.
- **Una versión anterior de crAIX abierta a la vez** no conoce el bloqueo.
- **Corte de luz justo al corregir una decisión en «Revisar»:** los errores se deshacen, pero ese traslado no pasa por el diario. El archivo puede quedar movido y sin anotar.
- **Pantalla desactualizada:** si dos pestañas deciden la especie del mismo recorte, vale la última y las dos quedan en el CSV. Avisarlo exige que la pantalla envíe la versión que mostraba.

## Pruebas

`tests/test_concurrencia.py`, con procesos reales y datos sintéticos: rutas general, `files`, `crops` y archivo ausente (100 ediciones cada una), campaña solo con JSON, 100 decisiones con versión, proceso cortado al guardar y al mover, base ocupada, segunda ventana y correcciones que fallan a mitad.
