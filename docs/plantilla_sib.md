# Plantilla SiB Colombia (eventos de muestreo): de dónde sale cada campo en crAIX

Objetivo: que crAIX entregue la plantilla Darwin Core de **eventos de muestreo** del SiB lo más
llena posible, sin digitar a mano lo que ya se sabe.

> Pendiente: validar contra el archivo oficial de la plantilla (v2.1, revisada en 2024-05,
> en biodiversidad.co/recursos/plantillas-dwc). Los nombres de columna de abajo son términos
> Darwin Core estándar; el orden y los campos obligatorios se ajustan cuando tengamos ese archivo.

## Estructura propuesta

```
Evento nivel 1   campaña / muestreo            (p. ej. "Bajo Cauca 2025-T2")
 └ Evento nivel 2   estación = cámara instalada  (OTMIN046, del día de instalación al de retiro)
    └ Evento nivel 3   registro independiente      (una especie, una ventana de tiempo configurable)
       └ Registro biológico (ocurrencia)            especie + número de individuos
```

## Origen de cada dato

Leyenda: **Auto** = crAIX lo llena solo · **Ficha** = se escribe una vez por cámara en la ficha
de estaciones · **Config** = se define una vez por proyecto · **Revisión** = sale de la revisión humana.

### Hoja de eventos

| Campo Darwin Core | Qué va | Origen |
|---|---|---|
| eventID | identificador único del evento | Auto |
| parentEventID | evento del nivel superior | Auto |
| samplingProtocol | "Fototrampeo" + protocolo | Config |
| samplingEffort | días-trampa de la estación | Auto (fechas de la ficha o primer/último archivo) |
| sampleSizeValue / sampleSizeUnit | esfuerzo en días-trampa | Auto |
| eventDate | rango de la estación / fecha-hora del registro | Auto (metadatos del video) |
| eventTime | hora del registro | Auto |
| habitat | cobertura donde está la cámara | Ficha |
| country / countryCode | Colombia / CO | Config |
| stateProvince / county | departamento / municipio | Ficha |
| locality | vereda, sitio | Ficha |
| decimalLatitude / decimalLongitude | coordenadas de la cámara | Ficha |
| geodeticDatum / coordinateUncertaintyInMeters | WGS84 / precisión del GPS | Config / Ficha |
| minimumElevationInMeters | altitud | Ficha |
| eventRemarks | modelo de cámara, altura, observaciones | Ficha |

### Hoja de registros biológicos

| Campo Darwin Core | Qué va | Origen |
|---|---|---|
| occurrenceID | identificador único | Auto |
| eventID | registro independiente al que pertenece | Auto |
| basisOfRecord | MachineObservation | Auto |
| occurrenceStatus | presente | Auto |
| individualCount / organismQuantity / organismQuantityType | individuos (máximo visto a la vez) | **Revisión** (conteo confirmado) |
| scientificName, taxonRank | especie o nivel alcanzado | Revisión de especie (etapa 2) |
| kingdom … genus, specificEpithet | taxonomía completa | Auto (tabla de referencia al elegir la especie) |
| vernacularName | nombre común | Auto (tabla de referencia) |
| identifiedBy / dateIdentified | revisor y fecha | Revisión |
| identificationVerificationStatus | verificado por persona / aceptado por IA, sin verificación de una persona / aceptado, sin constancia de quién | Auto |
| identificationRemarks | modelo, versión y confianza (SpeciesNet, MegaDetector) | Auto |
| recordedBy | equipo responsable de las cámaras | Config |
| associatedMedia | video o recorte de soporte | Auto |
| informationWithheld / dataGeneralizations | coordenadas generalizadas en especies sensibles | Auto (según categoría de amenaza) |
| sex, lifeStage, behavior | si la persona lo anota | Revisión (opcional) |

### Lo que no va en la plantilla de eventos, pero sí en el reporte

Categoría nacional de amenaza (Res. 0126 de 2024), categoría UICN, apéndice CITES y endemismo
van en el reporte de análisis y en la tabla de referencia de especies. En el SiB esa información
se asocia a las listas de especies, no a cada registro.

## Lo que falta por construir para llenarla

1. **Ficha de estaciones**: crAIX crea `estaciones.csv` en la carpeta madre con una fila por
   cámara y las columnas de la ficha en blanco; se llena una vez y se reutiliza.
2. **Conteo de individuos**: hecho en la etapa 1 (recorte por animal, máximo simultáneo, conteo
   confirmado en la revisión).
3. **Revisión de especie**: top 5 de SpeciesNet + búsqueda con autocompletado.
4. **Tabla de referencia de especies**: etiqueta de SpeciesNet ↔ nombre aceptado en Colombia,
   taxonomía, nombre común y estado de conservación.
5. **Eventos independientes**: ventana configurable por cámara y especie.
6. **Exportación**: plantilla del SiB (Excel) + Camtrap DP.
