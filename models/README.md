# Modelos

| Archivo | Uso | Origen |
|---|---|---|
| `md_v5a.0.0.pt` | MegaDetector v5a: detección animal / persona / vehículo (Etapa 1) | Copiado de `TRAP_CAMERA_AI_VISION/Testing_model/models/megadetector/` |
| `speciesnet/v4.0.3a/` | SpeciesNet: especie de cada animal (Etapa 3) | Ver [instalación](../README.md#instalación) |
| `comportamiento/` | Qwen3.5 4B, modelo multimodal que mira los videos y sugiere conductas, con llama.cpp | Lo descarga `instalar.bat` |
| `whisper/` | Dictado por voz | Se descarga al usar el micrófono |

Los pesos no se suben a Git (ver `.gitignore`). Para cambiar de modelo, ponga el archivo aquí y
ajuste `detector.model_path` en `config/settings.yaml`.

Los modelos propios YOLO (`yolo11m_mineros_v*`, `yolo12*`) siguen en `Testing_model/models/`.
Todavía no se usan en el flujo de producción (ver `docs/arquitectura.md`, siguientes pasos).
