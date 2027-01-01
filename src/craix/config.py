"""Carga de la configuracion desde config/settings.yaml (sin variables de entorno)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .paths import project_root, resolve

DEFAULTS: dict[str, Any] = {
    "modelos_autorizados": [],              # huellas SHA-256 de modelos propios; los que trae crAIX ya se conocen (modelos.py)
    "server": {"host": "127.0.0.1", "port": 8765, "open_browser": True, "preload_model": True,
               "auto_exit_minutes": 3},
    "detector": {"model_path": "models/md_v5a.0.0.pt", "confidence_threshold": 0.5, "force_cpu": False, "fp16": True},
    "video": {
        "extensions": [".mp4", ".mov", ".avi"],
        "initial_skip_rate": 3,
        "max_skip_rate": 15,
        "frames_to_increase_skip": 3,
        "detections_to_confirm": 2,
        "grace_period_seconds": 3,
        "queue_size": 16,
        "count_individuals": True,
        "track_max_gap_seconds": 1.5,
        "track_min_hits": 2,
        "count_min_frames": 2,
        "dedupe_containment": 0.9,
        "count_max_skip_rate": 15,
        "summary_track_step": 2,
        "summary_track_step_cpu": 4,
        "count_stable_frames": 5,
    },
    "image": {"extensions": [".jpg", ".jpeg", ".png"], "save_roi": True},
    "roi": {"scale_factor": 1.5},
    "preview": {"max_width": 960, "jpeg_quality": 75},
    "output": {
        "detected_videos": "detected_videos",
        "no_animals_videos": "no_animals_videos",
        "detected_images": "detected_images",
        "no_animals_images": "no_animals_images",
        "people_videos": "people_videos",      # personas sin animal (p. ej. instalacion o retiro de la camara)
        "people_images": "people_images",
        "roi_images": "ROI_animal_images",
        "detections_json": "video_detections.json",
        "summary_csv": "resumen_etapa1.csv",
        "logs_folder": "_craix_logs",
        "rejected_roi": "ROI_descartados",
        "review_log": "revision_humana.csv",
    },
    "monitoring": {"resources": False},
    "species": {
        "model_dir": "models/speciesnet/v4.0.3a",
        "country": "COL",
        "threshold": 0.5,
        "batch_size": 16,
        "vistas_por_animal": 5,         # momentos del video que mira SpeciesNet ademas del recorte (0: solo el recorte)
        "force_cpu": False,
        "export_csv": "identificacion_especies.csv",
        "review_log": "revision_especies.csv",
        "custom_species": "config/especies_agregadas.csv",
    },
    # Agentes de IA por MCP (opcional; ver docs/mcp.md). crAIX funciona igual sin esto.
    "agente": {
        "modo": "propuesta",            # consulta | propuesta | ejecucion
        "auto_aprobar": [],             # tipos de propuesta NO criticos que se aprueban por politica (solo en ejecucion)
        "aceptar_coincidencias": True,  # si la IA mira y coincide con crAIX queda aceptado; solo se propone lo que no coincide
        "umbral_masivo": 20,            # aprobar mas archivos que esto de una vez exige validacion humana
        "personas": "proteger",         # proteger | difuminar | permitir
        "imagen_max": 1280,
        "jpeg_calidad": 80,
        "muestreo_aleatorio": 0.05,     # fraccion de vacios y de predicciones confiables que se audita
        "umbral_reanalisis": 0.15,
        "cuadros_reanalisis": 60,
        "lote_max": 50,
        "max_llamadas": 0,              # por sesion del cliente MCP (0 = sin limite)
        "max_imagenes": 0,
        "confianza_dudosa": 0.65,       # deteccion por debajo de esto: la mira la IA; el resto lo confirma la persona
        "dudas_max": 48,                # detecciones dudosas en mosaico por campaña (o el 10 % de los archivos, lo que sea mas)
        "cerca_max": 20,                # archivos sin revisar que la IA abre de a uno (o el 2 %); sin tope en revision completa
        "evento_minutos": 30,           # recortes de la misma camara y prediccion que se miran una sola vez
        "manada_misma_especie": True,   # los que salen a la vez en un video suelen ser de la misma especie: se le dice a la IA y se agrupan
        "regla_especie": 0.9,           # puntaje de SpeciesNet para proponer sin mirar (0 a 1; mayor que 1 = nunca)
        "auditoria_muestra": 20,        # recortes por auditoria: la IA los identifica a ciegas y se compara con la persona
        "par_min_casos": 10,            # con menos casos medidos de un par de especies no se aprende ninguna regla
        "par_acierto_min": 0.8,         # si la IA acierta menos que esto en un par, ese par va directo a la persona
        "fichas_de_rasgos": False,      # al mirar de cerca, envia a la IA las fichas de config/rasgos_confusos.yaml
        "pista_parecidos": False,       # al mirar de cerca, a que recortes ya confirmados por una persona se parece (en vez de las fichas)
        "opciones_cerradas": False,     # ademas, el top-5 y las especies ya confirmadas como opciones (incluye las fichas)
        "respuesta_corta": False,       # en el mosaico la IA contesta solo el nombre, sin rasgos ni confianza
        "especies_confusas": ["sus scrofa"],    # SpeciesNet las confunde con frecuencia: siempre se miran
        "minutos_inactivo": 30,
    },
    # Chat con IA dentro de crAIX (opcional; ver docs/chat.md). Usa los permisos y limites de `agente`.
    "chat": {
        "modo": "",                     # suscripcion | api | local; vacio: la persona aun no elige
        "proveedor": "claude",          # claude | ollama
        "modelo": "claude-opus-5-6",
        "esfuerzo": "medium",           # low | medium | high (solo Claude)
        "modelos_preferidos": ["sol"],  # el que se marca la primera vez, por una parte de su nombre; si no esta, el primero de la lista
        "consultas_a_la_vez": 4,        # imagenes que la revision directa envia a la vez (con Ollama, siempre 1)
        "limite_usd": 2.0,              # gasto aproximado por conversacion antes de preguntar (0 = sin limite)
        "max_pasos": 60,                # consultas seguidas a la IA por mensaje
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_contexto": 16384,
        "claude_resumir_desde": 200000,
        "revision_aparte": True,        # Claude Code: los mosaicos los miran subagentes y no llenan la conversacion
        "voz_modelo": "",               # dictado: turbo | small; vacio: turbo con tarjeta grafica, small sin ella
    },
    # Modulo de Analitica: mapas y fuentes externas. Nada se consulta sin que la persona lo pida.
    "analitica": {
        "mapa": {"proveedor": "", "url_teselas": "", "atribucion": "", "variable_clave": "", "max_zoom": 19,
                 "fecha_imagen": ""},
        "uicn": {"variable_token": "IUCN_API_TOKEN", "licencia_confirmada": False, "permite_cache": False,
                 "formato_cabecera": "{token}"},
        "species_plus": {"variable_token": "SPECIESPLUS_TOKEN"},
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


@dataclass
class Settings:
    raw: dict[str, Any] = field(default_factory=lambda: copy.deepcopy(DEFAULTS))
    source: Path | None = None

    # --- accesos comodos -------------------------------------------------
    def section(self, name: str) -> dict[str, Any]:
        return self.raw[name]

    @property
    def model_path(self) -> Path:
        return resolve(self.raw["detector"]["model_path"])

    @property
    def species_model_dir(self) -> Path:
        return resolve(self.raw["species"]["model_dir"])

    @property
    def output(self) -> dict[str, str]:
        return self.raw["output"]

    @property
    def output_dir_names(self) -> set[str]:
        o = self.output
        return {o["detected_videos"], o["no_animals_videos"], o["detected_images"],
                o["no_animals_images"], o.get("people_videos", "people_videos"), o.get("people_images", "people_images"),
                o["roi_images"], o["logs_folder"], o["rejected_roi"]}


def load_settings(path: str | Path | None = None) -> Settings:
    cfg_path = Path(path) if path else project_root() / "config" / "settings.yaml"
    data: dict[str, Any] = {}
    if cfg_path.exists():
        with open(cfg_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    return Settings(raw=_deep_merge(DEFAULTS, data), source=cfg_path if cfg_path.exists() else None)


def save_value(settings: Settings, section: str, key: str, value: Any) -> None:
    """
    Guarda un valor en config/settings.yaml sin perder los comentarios: cambia solo esa linea dentro de su
    seccion (o la agrega al final de la seccion). Tambien actualiza la configuracion en memoria.
    """
    import re
    settings.raw.setdefault(section, {})[key] = value
    path = settings.source or (project_root() / "config" / "settings.yaml")
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = text.splitlines()
    out, in_sec, done = [], False, False
    for i, line in enumerate(lines):
        if top := re.match(r"^([A-Za-z_]+):\s*(.*)$", line):       # cualquier clave sin sangria termina la seccion anterior
            if in_sec and not done:
                out.append(f"  {key}: {value}")
                done = True
            in_sec = top[1] == section and (not top[2] or top[2].startswith("#"))
        elif in_sec and not done and re.match(rf"^\s+{re.escape(key)}:", line):
            m = re.match(rf"^(\s+{re.escape(key)}:\s*)([^#]*?)(\s*#.*)?$", line)
            note = (m.group(3) or "").strip()          # con el valor vacio, el espacio antes de «#» queda en group(1)
            out.append(f"{m.group(1).rstrip()} {value}" + (f"   {note}" if note else ""))
            done = True
            continue
        out.append(line)
    if not done:
        if not in_sec:
            out.append(f"{section}:")
        out.append(f"  {key}: {value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
