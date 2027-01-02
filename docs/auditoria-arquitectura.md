# Auditoría de arquitectura de crAIX 0.4.2

[Atlas](atlas.md) · [Catálogo](catalogo-tecnico.md) · [Integridad](integridad.md)

## Segunda revisión · Evidencia experimental en `5d8fcf5`

**Corregido el 2 de enero de 2027.** Lo que sigue describe el comportamiento anterior, en `5d8fcf5`. Ahora:

- Cada registro y cada evento dicen quién confirmó la especie: una persona, una persona y la IA, solo la IA, o sin constancia. No depende del orden de los recortes, y la fecha es la de quien firma.
- Camtrap DP usa `human` si una persona confirmó la especie, `machine` si solo la aceptó la IA, y deja vacío el método si no consta quién.
- **Hallazgo adicional:** Darwin Core y la plantilla del SiB escribían siempre «verificado por persona». Ahora dicen si solo la aceptó la IA. El archivo para Timelapse tampoco lo distinguía: la confianza 1 queda solo para lo confirmado por una persona.
- Analítica permite usar solo lo confirmado por personas. Lo demás pasa a NA en la matriz, nunca a 0.
- Las tablas indican la fuente del conteo, y la mediana es la convencional.
- Un fallo al leer los registros se informa como error, no como campaña vacía.

Lo comprueban las pruebas finales de [test_ecology.py](../tests/test_ecology.py). Con esto quedan atendidos los hallazgos 1 y 3 de la primera revisión; siguen abiertos el 4 y el 5.

Se reprodujeron cinco escenarios sintéticos con el [diagnóstico de procedencia](../scripts/auditar_procedencia.py). Desde la raíz, con las dependencias de desarrollo instaladas, ejecutar `python -B scripts/auditar_procedencia.py`. Utiliza los datos de prueba de [test_ecology.py](../tests/test_ecology.py), una carpeta temporal y un ZIP en memoria. Imprime mediciones para comparar versiones. El código de salida por sí solo no certifica los resultados.

### Prioridad alta · Autoría de observaciones y eventos Camtrap DP

Se simuló la importación de filas de CSV de un solo video de *Crax alberti*, una estación y 50 días-cámara. Todos los recortes tenían estado aceptado. Ana revisó el 27 de mayo y la IA el 28. El código construyó observaciones, episodios y tasas y se leyeron los métodos de clasificación de `observations.csv` en el ZIP resultante.

| Revisores por orden de entrada | Revisor agregado | Fecha agregada | Método del archivo | Método del evento |
| --- | --- | --- | --- | --- |
| IA | IA | 28 de mayo | machine | human |
| Ana | Ana | 27 de mayo | human | human |
| Sin nombre | Vacío | 28 de mayo | human | human |
| Ana, IA | Ana | 28 de mayo | human | human |
| IA, Ana | IA | 28 de mayo | machine | human |

En los cinco casos se obtuvo una observación, un evento y una tasa de 2 eventos por 100 días-cámara. La tasa es aritméticamente coherente con incluir todos los aceptados. Para describirla como validada exclusivamente por personas se necesita un filtro de procedencia adicional. El ensayo empieza en las filas de entrada a Analítica. No mide la frecuencia de estos casos en campañas reales.

- [Agrupación](../src/craix/ecology/dataset.py) toma el primer revisor y la fecha máxima de forma independiente. Así puede asociar a Ana con una fecha que corresponde a la IA. Al invertir las filas se conserva la evidencia y cambia la clasificación exportada.
- [Exportación](../src/craix/ecology/export.py#L568) fija `human` para el evento. El método a nivel de archivo depende del prefijo del primer revisor. Un campo vacío termina como humano.
- **Criterios de aceptación propuestos.** Conservar la relación entre decisión, responsable y fecha. La atribución debe ser independiente del orden. Una IA como única fuente debe conservar su origen en ambos niveles. Para los casos mixtos y desconocidos, acordar cómo representar la evidencia según la versión del esquema de exportación. No inferir revisión humana por ausencia de nombre.

### Prioridad media · Procedencia de conteos y mediana

En el escenario de dos recortes, el conteo de origen CSV sin constancia de revisión llegó como 2 al campo [grupo_max_revisado](../src/craix/ecology/episodes.py#L105). El valor puede ser válido, pero el nombre del campo sugiere una garantía que se perdió al agregar. Conservar la fuente del conteo separada de la validación de especie.

Con dos grupos de tamaños 1 y 5, [metrics.groups](../src/craix/ecology/metrics.py#L188) devolvió 5. La mediana convencional es 3. La implementación elige el valor central superior para muestras pares. Si esa es la regla metodológica, identificarla explícitamente como mediana superior. En caso contrario, usar la mediana convencional y cubrir muestras vacías, pares e impares.

### Prioridad media · Fallos de lectura y pruebas de idioma

Al sustituir únicamente la carga de registros en [Stage3Runner._records](../src/craix/pipeline/stage3.py#L171), tanto una carga correcta vacía como un `PermissionError` simulado devolvieron `[]`. Se confirmó la pérdida de la distinción en este método. No se simuló un fallo de disco real ni se constató pérdida de datos.

En español pasaron las 209 pruebas de `test_ecology.py`, `test_ayuda.py` y `test_idioma.py`. Al forzar portugués durante la recolección de las dos familias indicadas en la primera auditoría se repitieron 48 fallos y 34 aciertos, con 51 casos fuera de la selección. Esta revisión fue focalizada y no volvió a ejecutar la suite completa.

## Primera revisión · Arquitectura y contratos

**Base revisada** — `f9371f8` de `interfaz-fase-1`. Revisión estática dirigida de las rutas de procesamiento, almacenamiento, analítica y asistencia, con inventario automático y ejecución de pruebas. Las prioridades expresan impacto potencial. Las observaciones de código no demuestran por sí solas un incidente en producción.

## Hallazgos que requieren decisión

### 1. Alta para informes que exigen validación humana

En [dataset.py](../src/craix/ecology/dataset.py#L231) el campo `verificado` depende de `estado in VERIFIED`. [VERIFIED](../src/craix/ecology/dataset.py#L33) incluye `aceptado` y `corregido`. La construcción de observaciones utiliza ese campo. El revisor se almacena aparte. [Comportamiento por lote](../src/craix/comportamiento/servicio.py#L80) además descarta el prefijo de IA. [Propuestas](../src/craix/agent/proposals.py) distingue aprobaciones por política y por persona.

**Consecuencia posible.** Una observación marcada como verificada no acredita por sí sola que una persona examinó el recorte. Las reglas de procedencia pueden cambiar la población usada para emitir un indicador.

**Comprobación recomendada.** Crear una campaña sintética con tres recortes del mismo taxón, uno aceptado por IA, otro por una persona y otro en bloque. Seguir cada uno desde la decisión hasta la tabla exportada. Documentar la política elegida y distinguir aprobación, origen y revisión individual en el informe.

### 2. Alta para campañas con datos sensibles

La declaración de operación local del README era demasiado amplia. [Comportamiento](../src/craix/comportamiento/servicio.py#L32) admite proveedores remotos y un plan de Claude. [Chat](../src/craix/chat/service.py), [revisión directa](../src/craix/chat/direct.py) y clientes MCP pueden llevar evidencia a un proveedor según la configuración.

**Cambio documental aplicado.** La portada y las preguntas frecuentes distinguen inferencia local, intercambio de evidencia con IA y sincronización. No se instrumentó el tráfico de red. Para verificar un perfil sin salida de datos, probar una campaña ficticia con los modelos instalados y observar las conexiones por proceso y proveedor.

### 3. Media para recuperación y diagnóstico

[Stage3Runner._records](../src/craix/pipeline/stage3.py#L171) captura `Exception` y devuelve una lista vacía. Sus consumidores pueden recibir el mismo resultado cuando una carga falla y cuando no hay registros.

**Comprobación recomendada.** Simular por separado un error de lectura y una campaña vacía en las pruebas de estado de cámara. Comprobar que la interfaz informa del fallo, preserva los datos existentes y permite reintentar. Considerar capturar excepciones específicas y propagar el diagnóstico.

### 4. Media para la atribución de decisiones

El [guard del agente](../src/craix/agent/api.py#L923) comprueba el host local. La [ruta de persona](../src/craix/agent/api.py#L970) procesa acciones de aprobación y configuración. El [cliente interno](../src/craix/chat/tools.py#L60) rechaza esas acciones. Esta separación guía al agente y presupone un equipo local de confianza. El nombre declarado como revisor no constituye autenticación individual.

**Recomendación.** Documentar el modelo de confianza de equipos compartidos. Si el proyecto exige atribución comprobable, vincular las decisiones sensibles a una sesión identificada y añadir pruebas de autorización por función.

### 5. Media para la evolución de MCP

La [tabla de operaciones](../src/craix/agent/api.py#L920) incorpora los métodos públicos de `AgentOps` por introspección. Las herramientas de [FastMCP](../src/craix/mcp_server/server.py) se declaran aparte. Sus cantidades pueden diferir legítimamente.

**Recomendación.** Revisar los cambios del inventario junto con las pruebas de modo, carpeta y autorización. Una prueba de contrato debería detectar métodos públicos imprevistos y verificar que cada operación de escritura aplica la política apropiada.

### 6. Documentación histórica

El documento de arquitectura anterior proponía integrar SpeciesNet en el futuro y describía JSON como contrato de trabajo. [Stage3Runner](../src/craix/pipeline/stage3.py) ya ejecuta la clasificación y [detections_json.py](../src/craix/storage/detections_json.py) mantiene SQLite con copia JSON diferida. Se conservó el texto original identificado como antecedente.

## Evidencia de verificación

| Control | Resultado |
| --- | --- |
| Inventario estático | 129 módulos Python, 209 rutas HTTP y WebSocket declaradas, 77 operaciones de agente, 80 herramientas MCP, 32 archivos principales de interfaz y 46 módulos de prueba. |
| `python -B -m pytest -q -p no:cacheprovider --tb=short --disable-warnings` | 846 pasaron y 48 fallaron en 757,08 s. Los fallos corresponden a la ayuda localizada. |
| `tests/test_ayuda.py` aislado en español | 133 pasaron. |
| Dos familias de pruebas de ayuda con portugués forzado en memoria | 48 fallaron, 34 pasaron y 51 quedaron fuera de la selección. |
| `tests/test_chat.py` y `tests/test_chatgpt.py` aislados | 48 pasaron. Son repeticiones de parte de la suite, no casos adicionales. |

### Diagnóstico reproducible de localización

En [test_ayuda.py](../tests/test_ayuda.py#L23) los parámetros de las pruebas se construyen al importar el módulo. [ayuda.py](../src/craix/agent/ayuda.py) elige los textos según el idioma activo. El aislamiento de [conftest.py](../tests/conftest.py) se aplica al ejecutar cada prueba, después de la recolección. Por ejemplo, la suite intentó encontrar `Processar` en las fuentes españolas de la interfaz.

Se reprodujo el mismo patrón de 48 fallos seleccionando portugués solo en memoria antes de recolectar las dos familias de pruebas. Para comprobar el caso sin guardar preferencias, desde la raíz con el entorno activo en PowerShell se puede ejecutar lo siguiente.

```powershell
python -B -c "import sys, pytest; sys.path.insert(0, 'src'); from craix import idioma; idioma._asked.set('pt'); raise SystemExit(pytest.main(['-p','no:cacheprovider','--tb=no','-q','tests/test_ayuda.py','-k','everything_the_guide_names_exists or articles_only_name_what_exists']))"
```

**Recomendación.** Fijar español al construir las comprobaciones contra HTML y JavaScript fuente. Probar las traducciones contra los textos renderizados de cada idioma. Esta auditoría dejó intactas las pruebas y el código de ejecución.

**Resuelto el 2 de enero de 2027.** [conftest.py](../tests/conftest.py) fija el español antes de recolectar las pruebas. El fallo era de las pruebas, no de la ayuda. Con ese cambio, la suite completa dio 894 pruebas aprobadas y ninguna fallida. El estado de los demás hallazgos está en la segunda revisión.

## Alcance y límites

El inventario comprueba declaraciones, sin ejecutar cada ruta ni acreditar que esté habilitada. No se midió precisión con fauna real, rendimiento GPU, tráfico de proveedores ni recuperación en cortes físicos. Los diagramas describen el código de esta revisión. La previsualización final en GitHub queda pendiente.
