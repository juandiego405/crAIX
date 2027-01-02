# Integridad de los datos: dos ediciones a la vez

Qué garantiza crAIX cuando dos procesos, dos pestañas o la persona y el agente cambian la misma campaña, y qué no.

## El fallo corregido

`detections_json.update` leía, modificaba y guardaba en operaciones separadas, protegidas solo dentro de un proceso. Dos procesos leían la misma versión y el último en guardar borraba lo del otro, sin error. Reproducido con datos sintéticos: 50 ediciones por proceso debían dejar `[50, 50, 100]` y dejaban `[35, 18, 53]`. Afectaba a la ruta general y a la de `files`/`crops` cuando no encontraba el archivo; la búsqueda directa (`_some`) ya era transaccional.

## Cómo funciona ahora

| Dato | Protección | Si hay choque |
|---|---|---|
| Registros (`_craix_datos.db`) | `update`: leer, cambiar y guardar en una transacción `BEGIN IMMEDIATE` | Espera su turno hasta 10 s; después, `Busy` y no cambia nada |
| Decisión larga sobre los registros | `versioned()` y `save(..., expected=versión)` | `Conflict`, no cambia nada. Para procesos; las pantallas usan la versión por registro |
| Decisión tomada en una pantalla (especie, aprobar, mover, sacar, agregar o quitar individuo, comportamiento) | La pantalla envía la versión que mostraba (`seen`) | `Stale` (409): crAIX muestra lo que hay y lo que eligió la persona, y ella decide |
| Formularios de Analítica (campaña, subperiodos, sitios, cámaras, instalaciones, fallas, criterio, ubicaciones) | La pantalla envía lo que mostraba y se compara dato por dato (`ecology/cambios.py`) | `Stale` (409). Solo si dos personas cambiaron el mismo dato; lo que el formulario no tocó se conserva |
| Ficha de Analítica (`proyecto.json`) | Número `revision` que sube en cada guardado | `Conflict` |
| Revisión humana (CSV, recortes y registro) | `one_at_a_time`: una decisión termina antes de la siguiente | La segunda se comprueba sobre lo que dejó la primera |
| Datos del agente, tiempos, taxonomía | Un solo crAIX por campaña en cada equipo (`storage/escritor.py`) | `InUse` antes de editar; mirar siempre se puede |
| El propio bloqueo no se puede comprobar (permisos, disco) | Sin certeza no se escribe; cada intento vuelve a comprobarlo | `LockUnavailable`; mirar siempre se puede |

Todos estos errores son `StoreError`. La pantalla recibe el texto; el código HTTP es 409, o 400 en las rutas que ya convertían los errores de datos.

## Transacciones y efectos externos

- El cambio (`fn`) se ejecuta **una sola vez**. Si la base se daña después de ejecutarlo no se repite: pudo mover un recorte.
- Los avisos (`on_save`) y la copia en JSON salen después de confirmar.
- Mover un recorte es un cambio de nombre en el mismo disco y va dentro de la transacción. Si no se guarda, vuelve a su sitio y se borra lo recién creado.
- **Diario de decisiones** (`storage/operaciones.py`, `_craix_operacion.jsonl`): cada decisión de la persona o del agente anota en disco lo que va a mover y la línea de trazabilidad *antes* de hacerlo. El registro se guarda con el número de la operación en la misma transacción. Tras un corte, al abrir la campaña o antes de la siguiente decisión: si el registro no se guardó, los archivos vuelven; si se guardó, se completa la trazabilidad. El diario guarda los bytes exactos de la línea y dónde empezaba: una línea a medias, aunque corte una letra con tilde, queda entera, y el diario se borra solo después de comprobarlo. Si alguien cambió el CSV entre tanto, se guarda una copia en los respaldos y se busca la línea por su identificador. Queda un aviso en Procesar. Si un archivo está en uso, el diario se conserva y no se acepta otra decisión hasta terminarlo.
- Videos y fotos: la detección usa el diario `traslados`, que `recover` termina o deshace al volver. Una segunda ventana no «recupera» lo que la primera está moviendo.
- Antes de decidir se comprueba que el CSV de trazabilidad se pueda escribir (Excel lo bloquea).

- Windows no deja reemplazar un archivo que otro está leyendo. Guardar y leer la ficha de Analítica se reintenta; antes fallaba con «Acceso denegado» (fue la causa de la prueba que se colgó).

## Pantalla desactualizada

La versión es una huella de lo que se ve: en especies, la decisión y lo que propone el modelo; en Revisar, la última línea de trazabilidad del archivo. Dos individuos distintos del mismo archivo no chocan, y elegir lo mismo que ya está tampoco. Sin `seen` (agente, versiones anteriores de la página) no se comprueba.

## Dos computadores sobre la misma carpeta

Un bloqueo del sistema no pasa de un equipo a otro. En una carpeta de red, OneDrive, Google Drive, Dropbox, Nextcloud o iCloud, el crAIX que
edita deja un aviso en `_craix_en_uso/<equipo>.json` y lo renueva cada 45 segundos (`storage/compartida.py`).

- Los demás ven «<equipo> la está editando: aquí solo puede mirar», y cualquier cambio se rechaza antes de escribir.
- Al cerrar crAIX el aviso se quita. Si el equipo se apagó de golpe, deja de contar a los 10 minutos.
- Si los dos empezaron antes de que la sincronización llevara el aviso, sigue el que empezó primero. Lo que el segundo alcanzó a guardar en esos
  minutos puede quedar como copia en conflicto de OneDrive.
- Los relojes de los equipos deben coincidir, con menos de 10 minutos de diferencia.
- El nombre del equipo queda en ese archivo mientras edita. En una carpeta local no se crea nada.

Es por turnos, no edición simultánea. Para trabajar a la vez, cada persona abre su propia carpeta con cámaras distintas.

`tests/test_carpeta_compartida.py` simula los dos equipos; no se ha probado con dos computadores reales.

## Compatibilidad

Las campañas que solo tienen JSON se convierten igual que antes, una sola vez aunque entren dos procesos. Las fichas sin `revision` cuentan como versión 0. No cambia el esquema de la base.

## Limitaciones

- **Dos usuarios de Windows en el mismo equipo**, en una carpeta local: no comparten bloqueos.
- **OneDrive sin sincronizar o sin internet:** el aviso entre equipos no llega (ver abajo).
- **Una versión anterior de crAIX abierta a la vez** no conoce el bloqueo.
- **Sin aviso de pantalla desactualizada:** restaurar un respaldo (reemplaza todo a propósito y deja copia) y confirmar un traslado, que se rechaza si la cámara ya tiene otra instalación.
- **El diario cubre las decisiones de Revisar y Especies.** Los archivos movidos en la detección usan `traslados`.
- **Cortes probados:** el proceso terminado de golpe. No se probó un corte de luz real; ahí depende también del disco.

## Trazabilidad: identificadores y propuesta de tabla

Cada línea de `revision_humana.csv` y `revision_especies.csv` lleva en la columna `operacion` un identificador único. Dos decisiones iguales son dos líneas. A las campañas anteriores se les agrega la columna en la siguiente decisión, con copia previa, y sin quitar las que tengan; sus líneas viejas la dejan vacía.

Medido con 100.000 líneas (26 MB):

| Operación | Tiempo | Memoria |
|---|---|---|
| Decidir una especie | 54 ms (50 con historial corto) | igual |
| Recuperar una línea a medias | 54 ms | menos de 0,1 MB |
| Recuperar si alguien cambió el CSV | 0,6 s | 11 MB |
| Leer el estado en Revisar (en cada decisión) | 0,6 s | 141 MB |

La última fila es la única que crece con el historial. **Propuesta, sin aplicar:** una tabla `decisiones` en `_craix_datos.db`.

- Columnas: `operacion` (clave), `registro`, `fecha`, `revisor`, `decision`, `anterior`, `nuevo` y el resto de la línea en JSON, con índices por registro y por revisor.
- La decisión y su línea se guardarían en la misma transacción. El diario solo haría falta para mover archivos.
- El CSV seguiría existiendo como copia que se actualiza sola, porque hoy se abre en Excel y lo leen Tiempos y el agente.
- Migración: importar los dos CSV una vez, comprobar que el número de líneas coincide y conservarlos como respaldo.
- Conviene hacerlo antes de PostgreSQL o cuando una campaña pase de unas 20.000 decisiones. Requiere aprobación, porque cambia el formato de la campaña.

## Pruebas

`tests/test_concurrencia.py`, con procesos reales y datos sintéticos: rutas general, `files`, `crops` y archivo ausente (100 ediciones cada una), campaña solo con JSON, 100 decisiones con versión, proceso cortado al guardar y al mover, base ocupada, segunda ventana y correcciones que fallan a mitad.

`tests/test_decisiones_cortadas.py`: cinco decisiones (corregir, deshacer, especie, quitar y devolver individuo) cortadas en hasta seis puntos cada una, comparando archivos, registros y trazabilidad; una línea cortada en cada byte posible; recuperación repetida; decisiones iguales; disco lleno; CSV abierto o cambiado desde Excel; pestañas y formularios desactualizados; bloqueo inaccesible.

`tests/datos/identificacion_especies.csv` es ficticio y reemplaza la entrega real en la prueba de ecología.
