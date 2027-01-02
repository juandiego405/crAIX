# Cambios

Solo lo que nota quien usa crAIX. El detalle técnico está en el historial de Git.

## Sin publicar

- **Tablas para R y Excel**: eventos independientes, esfuerzo, IAR por sitio, matriz de detección 1/0/NA, covariables y curva de especies.
- **Corregir la hora** de varias cámaras a la vez, y aviso cuando la fecha de una cámara no va con las demás. Ya se pueden corregir desfases de años.
- **Carpetas compartidas** (OneDrive, servidor, NAS): mientras un computador edita, los demás solo miran y ven quién es.
- Trazabilidad como línea de tiempo.
- INGA: identidad propia, sigue un flujo pedido paso a paso, y sus sugerencias se cierran solas cuando la persona decide.
- Conexión automática con Claude y ChatGPT, con guía ilustrada.
- Análisis de comportamiento de un solo video y análisis detallado.
- El modelo local que analiza el comportamiento se instala por defecto: `instalar.bat` también lo descarga.
- Logo de cada organización.
- **Idiomas**: español, inglés, portugués y francés, en la pantalla, la ayuda, las especies y los informes. También se lo puede pedir a INGA.
- **Plantilla de informes**: con el logo y los colores de la organización, o científica. crAIX firma al pie.
- **Informes más sobrios**: hoja blanca, líneas finas y el color de la organización solo donde hace falta. Del logo sale solo el símbolo, sin el fondo que trajera y con
  sus colores de siempre.
- Si corrige uno de los recortes que INGA agrupó, su sugerencia sigue abierta y dice cuántos faltan.
- **Quién confirmó cada especie**: Analítica, el SiB, Darwin Core, Camtrap DP y Timelapse distinguen lo que confirmó una persona de lo que solo aceptó la IA, y se puede
  trabajar solo con lo primero. Antes las entregas lo marcaban todo como verificado por una persona.
- Si no se pueden leer los registros de una campaña, crAIX lo avisa en vez de mostrarla vacía.
- Resumen: más espacio para la lista de archivos.
- Si pidió un plan a INGA (por ejemplo, solo 3 cámaras), el botón principal es **Aprobar el plan y empezar**. Antes decía «Procesar ahora» y arrancaba todas las cámaras.
- El comportamiento por confirmar sale en el chat de INGA: se aprueba o rechaza todo junto o video por video.
- Los informes en PDF ya no fallan después de tener crAIX abierto un rato; si Edge no puede, se usa Chrome.
- Los botones de decisión de INGA ya no quedan pegados.
- El análisis de comportamiento usa siempre la especie confirmada, toma la dirección del recorrido medido por crAIX y se escribe en el idioma de la pantalla.
- El análisis de comportamiento muestra su barra de avance en Resumen aunque se cierre la ventana.
- Instalador experimental para Linux.

## 0.4.2

- Registros en SQLite: más rápido y sin perder datos en un corte de luz.
- Dos ediciones a la vez ya no se pisan.
- «Se parece a…»: memoria visual de las especies confirmadas.
- Análisis de comportamiento con un modelo local.
- Centro de ayuda con buscador.
