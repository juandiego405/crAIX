# Modelos

| Archivo | Uso | Origen |
|---|---|---|
| `md_v5a.0.0.pt` | MegaDetector v5a: detección animal / persona / vehículo (Etapa 1) | Copiado de `TRAP_CAMERA_AI_VISION/Testing_model/models/megadetector/` |

Los pesos no se suben a Git (ver `.gitignore`). Para cambiar de modelo, ponga el archivo aquí y
ajuste `detector.model_path` en `config/settings.yaml`.

Los modelos propios YOLO (`yolo11m_mineros_v*`, `yolo12*`) siguen en `Testing_model/models/`.
Todavía no se usan en el flujo de producción (ver `docs/arquitectura.md`, siguientes pasos).
