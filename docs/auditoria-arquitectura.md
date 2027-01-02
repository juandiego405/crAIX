# Auditoría de arquitectura de crAIX 0.4.2

[Atlas](atlas.md) · [Catálogo](catalogo-tecnico.md) · [Integridad](integridad.md)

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

**Resuelto el 2 de enero de 2027.** [conftest.py](../tests/conftest.py) fija el español antes de recolectar las pruebas. El fallo era de las pruebas, no de la ayuda. Con ese cambio, la suite completa dio 894 pruebas aprobadas y ninguna fallida. Los hallazgos 1, 3, 4 y 5 siguen abiertos.

## Alcance y límites

El inventario comprueba declaraciones, sin ejecutar cada ruta ni acreditar que esté habilitada. No se midió precisión con fauna real, rendimiento GPU, tráfico de proveedores ni recuperación en cortes físicos. Los diagramas describen el código de esta revisión. La previsualización final en GitHub queda pendiente.
