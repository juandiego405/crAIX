"""Carga de la configuracion desde config/settings.yaml (sin variables de entorno)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .paths import project_root, resolve

DEFAULTS: dict[str, Any] = {
    "server": {"host": "127.0.0.1", "port": 8765, "open_browser": True, "preload_model": True,
               "auto_exit_minutes": 3},
    "detector": {"model_path": "models/md_v5a.0.0.pt", "confidence_threshold": 0.5, "force_cpu": False},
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
        "threshold": 0.65,
        "batch_size": 16,
        "force_cpu": False,
        "export_csv": "identificacion_especies.csv",
        "review_log": "revision_especies.csv",
        "local_names": "config/nombres_locales.csv",
        "custom_species": "config/especies_agregadas.csv",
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
        if re.match(r"^[A-Za-z_]+:\s*(#.*)?$", line):
            if in_sec and not done:
                out.append(f"  {key}: {value}")
                done = True
            in_sec = line.split(":")[0] == section
        elif in_sec and not done and re.match(rf"^\s+{re.escape(key)}:", line):
            m = re.match(rf"^(\s+{re.escape(key)}:\s*)([^#]*?)(\s*#.*)?$", line)
            out.append(f"{m.group(1)}{value}{m.group(3) or ''}")
            done = True
            continue
        out.append(line)
    if not done:
        if not in_sec:
            out.append(f"{section}:")
        out.append(f"  {key}: {value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
