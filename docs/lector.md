# Lector local (fase 1: reunir con qué aprender)

Un clasificador pequeño que aprenderá la fauna de la zona con lo que confirma el biólogo, a partir de lo que ya ve SpeciesNet. **Por ahora
solo reúne datos: no cambia ninguna predicción.**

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
```

El primero muestra cuánto hay por especie y qué cámaras tienen los mismos recortes. El segundo calcula los embeddings de una campaña ya
revisada; no modifica la campaña.
