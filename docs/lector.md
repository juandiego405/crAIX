# Lector local: «Se parece a…»

Una memoria de lo que confirma el biólogo, a partir de lo que ya ve SpeciesNet. **Sugiere, nunca decide: no cambia ninguna predicción.**

## «Se parece a…»

En «Identificar especies», bajo las sugerencias de SpeciesNet, salen hasta tres especies ya confirmadas por una persona a las que se parece el
recorte pendiente (teclas 6, 7 y 8). Al pasar por una foto se ve en grande junto al animal. No sale nada si nada se parece lo suficiente o si
solo repetiría lo que dice SpeciesNet.

- **Nunca se sugiere el mismo animal:** quedan por fuera el mismo recorte, el mismo video aunque esté copiado en otra cámara o campaña, y lo de
  esa cámara a menos de 30 minutos. Por eso volver a procesar un lote ya revisado no «recuerda» las respuestas.
- **Memoria:** hasta 500 recortes por especie, de encuentros variados (unos 5 KB cada uno; lo que pase de 256 MB, la mitad). Se sueltan al empezar a procesar.
- **Si cambia la versión de SpeciesNet,** los embeddings anteriores no se comparan con los nuevos: use `--completar`.

**Confirmación rápida:** «Confirmar lo que aceptó la IA» muestra una foto por visita del animal. «Sí» la suma a la memoria; «No» la devuelve a
pendientes; «No sé» la deja como estaba.

**La pista del agente** (`pista_parecidos`, apagada) le dice lo mismo a la IA en la mirada de cerca, solo con texto. Se mide con la auditoría
antes de encenderla; ver docs/mcp.md.

## Qué guarda

Al identificar especies, crAIX copia de la misma pasada de SpeciesNet el embedding de cada recorte (1280 valores, 5 KB). La especie se
copia cuando una persona la aprueba o la corrige, y se actualiza si la cambia o la deshace. Una predicción o una propuesta sin aprobar nunca
cuenta como etiqueta.

Está en `.craix\lector\memoria.db`, en su usuario de Windows y fuera de las campañas: **reiniciar una campaña no borra lo aprendido**. Esas
especies quedan archivadas hasta que alguien confirme otra cosa.

## Qué no se usa para entrenar

- **Repetidos:** recortes idénticos, también entre campañas. Se queda uno.
- **Aceptadas en bloque:** nadie las miró una por una.
- **Especies que no viven en el país** según la geocerca de SpeciesNet.
- **Lo que no llega a especie.**
- **Por confirmar:** recuperadas de una campaña reiniciada, sin saber cómo se aceptaron.

Los recortes de una cámara con menos de 30 minutos entre sí forman un encuentro: para saber si hay suficiente se cuentan encuentros, no recortes.

## Ver y completar

```
.venv\Scripts\python -m craix.lector
.venv\Scripts\python -m craix.lector --completar "C:\ruta\de\la\campaña"
.venv\Scripts\python -m craix.lector --medir
```

El primero muestra cuánto hay por especie y qué cámaras tienen los mismos recortes. El segundo calcula los embeddings de una campaña ya
revisada; no modifica la campaña. El tercero dice cuánto reconocería la memoria si cada recorte confirmado llegara nuevo desde otra cámara, y
cuánto acertaron las sugerencias que la persona tenía a la vista al identificar a mano (`sugerencias.db`).
