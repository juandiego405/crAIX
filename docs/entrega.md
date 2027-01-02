# Entregar crAIX y repetir pruebas

## Entregar como programa (sin código fuente)

Para entregar crAIX a otra entidad (por ejemplo, para pruebas) sin entregar el código:

1. En este equipo, con crAIX ya instalado (`instalar.bat`), haga doble clic en **`empaquetar.bat`**. Tarda entre 10 y 20
   minutos. Se construye fuera de OneDrive, en `C:\Users\<usuario>\crAIX_entrega_<versión>`, para que OneDrive no intente
   sincronizar varios GB mientras se escriben. Todo el detalle queda en `empaquetado.log` (en la carpeta del proyecto).
2. Se arma en `en_preparacion` y ahí mismo corre `crAIX.exe --verificar`, sin internet. Solo si pasa se convierte en la entrega:
   si algo falla, la anterior queda intacta. Para otra carpeta de salida, defina antes `CRAIX_DIST`.
3. Resultado:
   - `crAIX_entrega_0.4.2\crAIX\`: el programa completo (`crAIX.exe`, `config\`, `models\` y `LEEME.txt`). Se puede entregar esa
     carpeta tal cual.
   - `crAIX_entrega_0.4.2\instalador\`: si tiene **Inno Setup 6** instalado (gratuito), queda `crAIX_Setup_0.4.2.exe` más sus
     archivos `.bin`. Hay que entregar todos los archivos de esa carpeta juntos. Instala sin permisos de
     administrador, crea el ícono en el Escritorio y en el menú Inicio, y aparece en «Agregar o quitar programas».

**Listo para usar.** La entrega lleva todos los modelos: detección, especies, comportamiento y dictado. Quien la recibe no descarga nada aparte. Pesa unos 8 a 10 GB,
casi todo por los modelos y PyTorch con CUDA. Para una entrega sin los modelos de comportamiento y dictado (unos 5 GB menos), defina `CRAIX_LIGERO=1`. El equipo que la recibe no necesita Python, internet
ni CUDA, solo el driver de NVIDIA (sin GPU funciona en CPU). No se incluye ningún `.py` de crAIX, solo bytecode
compilado. Eso protege frente a una lectura casual, pero no frente a una descompilación experta; si hace falta más
protección, el siguiente paso sería ofuscar (por ejemplo, PyArmor). Tampoco se incluyen las pruebas ni
`restablecer_prueba`. Al actualizar con el instalador se conserva `config\settings.yaml` del usuario.

### Repetir pruebas: `restablecer_prueba.bat`

Deja una carpeta madre ya procesada como recién llegada de campo. Devuelve los videos e imágenes de
`detected_*` / `no_animals_*` a la raíz de cada cámara y borra lo que generó crAIX (recortes ROI,
`video_detections.json`, `predictions.db`, resumen, logs y trazabilidad de las revisiones) y toda la Analítica de
esa carpeta (`_craix_analitica`: campaña, ubicaciones, instalaciones, reportes y entregas). La carpeta queda con su
estructura original: solo las carpetas de cámara con sus videos e imágenes. Antes de borrar la Analítica guarda una
copia comprimida fuera de la carpeta de datos, en `crAIX\respaldos_restablecer`. Los videos e imágenes originales nunca se borran. Antes de hacer cambios muestra la lista de lo que va a borrar.
Al abrirlo se elige qué restablecer:

* **Todo el proceso**: lo anterior.
* **Solo las especies**: quita las predicciones de SpeciesNet, las especies confirmadas, lo que INGA hizo con ellas y el análisis de
  comportamiento, para repetir desde «Identificar especies». Conserva la detección, los recortes, la revisión de detecciones, los individuos
  agregados o quitados y la Analítica. Deja una copia comprimida en la misma carpeta de respaldos.

Ninguna de las dos borra lo que aprendió el lector («Se parece a…»), que está en su usuario de Windows.
Úselo solo sobre copias de prueba, no sobre una carpeta de producción ya validada.
