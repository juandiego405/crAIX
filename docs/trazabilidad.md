# Trazabilidad: la línea de tiempo de la campaña

Pestaña **Trazabilidad**, arriba a la derecha. Muestra quién hizo qué, cuándo, sobre qué archivos, qué fue en bloque y qué se deshizo.
Los botones «Ver trazabilidad» de Revisar, Especies y Analítica llegan al mismo sitio, ya filtrado.

## De dónde sale

No se guarda nada nuevo: se arma al abrirla, leyendo lo que crAIX ya escribe. Por eso también funciona con campañas anteriores y sin internet.

| Registro | Qué aporta |
|---|---|
| `revision_humana.csv` | Aprobar, mover, corregir el conteo, reabrir y deshacer |
| `revision_especies.csv` | Aceptar, corregir, quitar, agregar o devolver individuos |
| `_craix_agente/bitacora.jsonl` | Propuestas y revisiones de INGA, rechazos, comportamiento, documentos y trabajos |
| `resumen_etapa1.csv` y la fecha de cada identificación | Lo que hicieron MegaDetector y SpeciesNet |
| Historial de la ficha de Analítica | Cambios en los datos de la campaña |

El código está en `src/craix/agent/historia.py` (arma y filtra) y `src/craix/api/static/trazabilidad.js` (pantalla). Ninguno escribe en los registros.

## Cómo se agrupa

- **En bloque:** un solo botón aprobó varios archivos (columna `lote`, origen `aceptacion_en_bloque` o una propuesta de INGA para varios recortes). Es un solo punto con todo su listado.
- **De a una:** decisiones iguales, de la misma persona, con menos de 10 minutos entre una y otra, se juntan, pero sin la señal de bloque.
- **Deshecho:** la decisión original se conserva tachada y queda enlazada con la que la deshizo.
- **Cambió después:** otra decisión posterior reemplazó a esa.
- **Propuesta y decisión:** se enlazan por el número de propuesta (`P-0012`).
- **Cifras:** cuentan detecciones y recortes con decisión vigente, sin repetir.

## Archivos, imágenes y enlaces

Los registros guardan la ruta del día en que se decidió. La línea de tiempo busca dónde está hoy cada archivo, por cámara y nombre. Si ya no está, queda el nombre sin imagen.
Las miniaturas se hacen al vuelo y viven en memoria; no dejan archivos en la campaña. «Abrir» lleva al archivo en su etapa más avanzada.

## Preguntarle a INGA

«Preguntar a INGA», en cada punto, deja escrita la pregunta. También se le puede preguntar directamente. Usa `get_traceability`, recibe solo texto y responde con un
enlace (`craix:trazabilidad/…`) que abre ese punto.

## Límites

- Los nombres son los que cada persona escribió en **Revisor**: crAIX no comprueba identidades. «Ana» y «Ana Gómez» salen como dos personas.
- Un CSV editado a mano cambia lo que se ve. No es una firma ni un registro a prueba de manipulación.
- Solo aparece lo que quedó registrado. El resumen de la detección trae cantidades por cámara, no el listado de archivos.
- Si se repite una identificación, solo se ve la fecha de la última.
- Con 20.000 decisiones, la primera apertura tardó 1,4 s en la prueba automática; después, 0,1 s mientras no haya cambios.
