"""
Soporte bibliografico de la metrica de ahorro de trabajo humano.

Estas referencias documentan tiempos reportados en la literatura para flujos DISTINTOS (tareas, herramientas,
especies y tipos de archivo diferentes). Sirven para contextualizar y, si se quiere, para fijar un tiempo con
procedencia «referencia bibliografica» citando la seccion. No se promedian entre si ni se presentan como un
promedio universal, y los supuestos operativos iniciales de crAIX NO provienen de ellas.
"""

REFERENCES = [
    {
        "id": "R1",
        "cita": "Whytock, R. C., et al. (2021). Robust ecological analysis of camera trap data labelled by a machine "
                "learning model. Methods in Ecology and Evolution, 12, 1080–1092.",
        "doi": "https://doi.org/10.1111/2041-210X.13576",
        "seccion": "2.5",
        "reporta": "Velocidad manual estimada por experiencia de 125–500 imágenes/hora (7,2–28,8 s por imagen).",
        "uso": "Es una estimación por experiencia de los autores, no un promedio universal medido. No extrapolar "
               "directamente a videos ni a un diligenciamiento completo de la tabla.",
    },
    {
        "id": "R2",
        "cita": "Hitchcock, K., et al. (2026). Optimizing the Accuracy and Efficiency of Camera Trap Image Analysis: "
                "Evaluating AI Model Performance and a Semi-Automated Workflow. Remote Sensing, 18(3), 502.",
        "doi": "https://doi.org/10.3390/rs18030502",
        "seccion": "2.2 y 3.3",
        "reporta": "3,2 s por imagen para clasificación humana en Timelapse, con etiquetas predefinidas y "
                   "herramientas de pegado rápido.",
        "uso": "No atribuir ese tiempo a un flujo manual que diligencie todos los campos de crAIX.",
    },
    {
        "id": "R3",
        "cita": "Petroni, L., Natucci, L., & Massolo, A. (2024). An Ecologist-Friendly R Workflow for Expediting "
                "Species-Level Classification of Camera Trap Images. Ecology and Evolution, 14, e70544.",
        "doi": "https://doi.org/10.1002/ece3.70544",
        "seccion": "3",
        "reporta": "12 h 29 min de etiquetado manual frente a 4 h 18 min de revisión de predicciones, además de "
                   "1 h 34 min de inferencia desatendida.",
        "uso": "Ejemplo metodológico de separación entre intervención humana y tiempo de cómputo. No transferir "
               "su porcentaje de ahorro a crAIX.",
    },
    {
        "id": "R4",
        "cita": "Marpegan, L., Campos Haedo, K., & Pozzi, C. (2026). Improving manual tagging of camera trap videos "
                "for wildlife studies: a visual assistance tool applied to the endangered huillin Lontra provocax. "
                "Wildlife Biology, e01539.",
        "doi": "https://doi.org/10.1002/wlb3.01539",
        "seccion": "Tabla 1",
        "reporta": "5,8 y 7,8 s por video para dos anotadores con CAICaT.",
        "uso": "Es un flujo de revisión asistida, no una línea base de trabajo completamente manual con registro "
               "exhaustivo en una tabla.",
    },
    {
        "id": "R5",
        "cita": "Card, S. K., Moran, T. P., & Newell, A. (1980). The Keystroke-Level Model for User Performance Time "
                "with Interactive Systems. Communications of the ACM, 23(7), 396–410.",
        "doi": "https://doi.org/10.1145/358886.358895",
        "seccion": "Tabla I (operadores K y M)",
        "reporta": "Tiempo por pulsación K = 0,20 s (mecanógrafo promedio) a 0,28 s (mecanógrafo promedio no "
                   "secretarial) y preparación mental M = 1,35 s antes de cada campo.",
        "uso": "Estima el tiempo de pasar a la hoja de cálculo cámara, archivo, fecha, hora, presencia y conteo de "
               "cada archivo, contando las teclas reales. No incluye buscar la fecha en el video ni corregir errores, "
               "así que es un piso conservador.",
    },
]

RULES = [
    "Cada tiempo indica su procedencia: referencia bibliográfica, supuesto operativo o medición propia del equipo.",
    "Los valores iniciales (10 s imagen vacía, 45 s imagen con animales, 20 s video vacío y 90 s video con "
    "animales) son SUPUESTOS OPERATIVOS SIN CALIBRAR: no provienen de estas publicaciones ni son promedios científicos.",
    "No se promedian resultados de distintos artículos para obtener un tiempo universal: sus tareas, herramientas, "
    "especies y tipos de archivo son diferentes.",
    "Cada tiempo guarda valor y unidad, tipo de archivo y duración, tareas incluidas y excluidas, herramienta del "
    "flujo de referencia, procedencia, referencia y sección y, si es medición propia, fecha, tamaño de muestra y "
    "experiencia del evaluador.",
    "No se asume que los estudios citados incluyan transcripción de metadatos, resolución taxonómica, consultas de "
    "conservación ni exportación Darwin Core: esas tareas requieren medición o supuestos adicionales explícitos, "
    "sin duplicarlas.",
    "Se prioriza la calibración propia con archivos representativos, midiendo el mismo resultado final y la misma "
    "calidad en el proceso manual y en crAIX.",
    "Sin calibración el resultado se titula «Ahorro estimado bajo supuestos configurables»; «Comparación con línea "
    "base manual medida» se reserva para mediciones documentadas.",
    "El reporte descargable incluye las referencias, los parámetros y la versión de la línea base para que "
    "cualquier persona pueda reconstruir el cálculo.",
]

PROVENANCE = {"supuesto": "Supuesto operativo", "referencia": "Referencia bibliográfica", "medicion": "Medición propia"}
