"""Manejo de la carpeta madre, las carpetas por camara y el movimiento de archivos."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings
from ..logging_setup import get_logger

logger = get_logger(__name__)

# Recortes que genera crAIX (Etapa 1 o revision humana). Si alguno quedo entre las fotos de una camara
# (por ejemplo al aplanar carpetas a mano), no es una captura y no se debe volver a procesar.
ROI_NAME = re.compile(r"_f\d+_(a\d+|revision\d*)_\d{8}_\d{6}(_dup\d+)?\.jpe?g$", re.IGNORECASE)


def is_roi_crop(path: Path) -> bool:
    return bool(ROI_NAME.search(path.name))


@dataclass
class CameraFolder:
    name: str
    path: Path
    pending_videos: list[Path]
    pending_images: list[Path]
    processed_videos: int
    processed_images: int

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "path": str(self.path),
            "pending_videos": len(self.pending_videos),
            "pending_images": len(self.pending_images),
            "processed_videos": self.processed_videos,
            "processed_images": self.processed_images,
        }


class FolderManager:
    """Centraliza las rutas de salida y los movimientos de archivos del pipeline."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.out = settings.output
        self.video_ext = tuple(e.lower() for e in settings.section("video")["extensions"])
        self.image_ext = tuple(e.lower() for e in settings.section("image")["extensions"])

    # --- listado ---------------------------------------------------------
    def _files(self, folder: Path, extensions: tuple[str, ...]) -> list[Path]:
        if not folder.is_dir():
            return []
        return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in extensions)

    def list_videos(self, folder: Path) -> list[Path]:
        return self._files(folder, self.video_ext)

    def list_images(self, folder: Path) -> list[Path]:
        return [p for p in self._files(folder, self.image_ext) if not is_roi_crop(p)]

    def stray_crops(self, folder: Path) -> list[Path]:
        """Recortes ROI que estan sueltos entre las fotos de la camara (se ignoran)."""
        return [p for p in self._files(folder, self.image_ext) if is_roi_crop(p)]

    def scan(self, data_folder: Path) -> list[CameraFolder]:
        """Lista las camaras (subcarpetas) de la carpeta madre con lo pendiente y lo ya procesado."""
        if not data_folder.is_dir():
            raise FileNotFoundError(f"La carpeta no existe: {data_folder}")
        cameras: list[CameraFolder] = []
        skip = self.settings.output_dir_names
        for sub in sorted(p for p in data_folder.iterdir() if p.is_dir()):
            if sub.name in skip or sub.name.startswith((".", "_")):
                continue
            processed_v = sum(len(self.list_videos(sub / self.out[k])) for k in self.result_dirs("video"))
            processed_i = sum(len(self.list_images(sub / self.out[k])) for k in self.result_dirs("image"))
            cameras.append(CameraFolder(
                name=sub.name, path=sub,
                pending_videos=self.list_videos(sub), pending_images=self.list_images(sub),
                processed_videos=processed_v, processed_images=processed_i,
            ))
        return cameras

    def result_dirs(self, kind: str) -> list[str]:
        """Claves de las carpetas de resultado de un tipo: con animales, sin animales y personas."""
        return [k for k in (f"detected_{kind}s", f"no_animals_{kind}s", f"people_{kind}s") if k in self.out]

    # --- salidas -----------------------------------------------------------
    def ensure_output_folders(self, camera_path: Path) -> None:
        for key in ("detected_videos", "no_animals_videos", "detected_images", "no_animals_images", "roi_images"):
            (camera_path / self.out[key]).mkdir(parents=True, exist_ok=True)

    def roi_folder(self, media_path: Path) -> Path:
        """Carpeta ROI_animal_images dentro de la carpeta de la camara."""
        return media_path.parent / self.out["roi_images"]

    def destination(self, media_path: Path, kind: str, has_animals: bool, has_person: bool = False) -> Path:
        """Con animales (aunque tambien salga una persona) · solo personas · vacio."""
        key = f"detected_{kind}s" if has_animals else f"people_{kind}s" if has_person else f"no_animals_{kind}s"
        return media_path.parent / self.out.get(key, key)

    @staticmethod
    def _unique(dest: Path) -> Path:
        if not dest.exists():
            return dest
        i = 1
        while True:
            candidate = dest.with_name(f"{dest.stem}_dup{i}{dest.suffix}")
            if not candidate.exists():
                return candidate
            i += 1

    def move(self, media_path: Path, kind: str, has_animals: bool, has_person: bool = False) -> Path:
        """Mueve el archivo a la carpeta correspondiente a su resultado (sin sobrescribir)."""
        folder = self.destination(media_path, kind, has_animals, has_person)
        folder.mkdir(parents=True, exist_ok=True)
        dest = self._unique(folder / media_path.name)
        shutil.move(str(media_path), str(dest))
        logger.debug(f"Archivo movido a: {dest}")
        return dest
