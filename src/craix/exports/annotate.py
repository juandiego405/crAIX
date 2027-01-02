"""
Fotos y videos para descargar, con o sin los recuadros de cada animal y con o sin el nombre de la especie.

* Los recuadros son los mismos que se ven en crAIX: en las fotos, el de cada animal; en los videos, la
  trayectoria de cada animal (interpolada entre los cuadros analizados, como en el visor) y, si no hay
  trayectoria, el recuadro del recorte alrededor del cuadro donde se tomó.
* El nombre es el verificado por una persona; si no hay verificación, el del modelo con su confianza.
* Nunca se modifica el original: se escribe una copia. Sin recuadros ni nombres se entrega el original tal cual.
* Videos: H.264 con el audio original si está instalado imageio-ffmpeg; si no, MPEG-4 (sin audio) con OpenCV.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..logging_setup import get_logger
from ..review.service import ReviewService
from ..storage import detections_json

logger = get_logger(__name__)

PALETTE = ["#2fa866", "#3b82c4", "#e8833a", "#9b59b6", "#d64550", "#14a3a3", "#c9a227", "#5b6ee1",
           "#e05fa0", "#7a8b3a", "#8d6e63", "#0f7c9c"]
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".mts"}


def _bgr(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return b, g, r


def color(n: int) -> str:
    return PALETTE[(max(1, int(n or 1)) - 1) % len(PALETTE)]


def box_at(a: dict, fr: int, fps: float, max_gap: float | None) -> list[float] | None:
    """Recuadro del animal en el cuadro `fr` (cuadros contados desde 1). Igual que overlay.js (CraixBoxes.at)."""
    fps = fps or 20
    tr = a.get("trayectoria") or []
    if tr:
        tol = max(3, round(fps * 0.15))
        if tr[0][0] - tol <= fr <= tr[-1][0] + tol:
            lo, hi = 0, len(tr) - 1
            while lo < hi:
                m = (lo + hi + 1) >> 1
                if tr[m][0] <= fr:
                    lo = m
                else:
                    hi = m - 1
            p0 = tr[lo]
            p1 = tr[lo + 1] if lo + 1 < len(tr) else None
            if p0[0] > fr or p1 is None:
                return list(p0[1:5])
            gap = p1[0] - p0[0]
            if gap <= (max_gap or fps * 1.5):
                t = (fr - p0[0]) / gap if gap else 0
                return [p0[i] + (p1[i] - p0[i]) * t for i in range(1, 5)]
            if fr - p0[0] <= tol:
                return list(p0[1:5])
            if p1[0] - fr <= tol:
                return list(p1[1:5])
    bb, f0 = a.get("megadetector_bbox"), a.get("frame_number")
    if bb and f0 and abs(fr - f0) <= round(fps * 0.6):
        return list(bb)
    return None


# fuentes con tildes y eñes (la que trae Pillow no tiene «í»): primero las de Windows, luego las de Linux/macOS
FONTS = ["segoeuib.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf"]


def _font(size: int):
    for name in FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


class Labeler:
    """Dibuja recuadros y etiquetas tipo pastilla (el rótulo se prepara una vez y se pega en cada cuadro)."""

    def __init__(self, width: int, height: int, boxes: bool, names: bool):
        self.w, self.h, self.boxes, self.names = width, height, boxes, names
        self.thick = max(2, round(min(width, height) / 300))
        self.font = _font(max(14, round(min(width, height) / 34)))
        self._cache: dict[tuple[str, str], np.ndarray] = {}

    def _pill(self, text: str, col: str) -> np.ndarray:
        key = (text, col)
        if key not in self._cache:
            l, t, r, b = self.font.getbbox(text)
            pad = max(4, self.font.size // 4)
            im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), col)
            ImageDraw.Draw(im).text((pad - l, pad - t), text, font=self.font, fill="white")
            self._cache[key] = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGBA2BGRA)
        return self._cache[key]

    def draw(self, frame: np.ndarray, entries: list[tuple[list[float], str, str]]) -> np.ndarray:
        """entries: (recuadro relativo [x, y, w, h], texto, color)."""
        placed: list[tuple[int, int, int, int]] = []          # rótulos ya puestos: no se tapan entre sí
        for bb, text, col in entries:
            x, y = int(bb[0] * self.w), int(bb[1] * self.h)
            x2, y2 = int((bb[0] + bb[2]) * self.w), int((bb[1] + bb[3]) * self.h)
            if self.boxes:
                cv2.rectangle(frame, (x, y), (x2, y2), _bgr(col), self.thick, cv2.LINE_AA)
            if self.names and text:
                pill = self._pill(text, col)
                ph, pw = pill.shape[:2]
                px = min(max(0, x), max(0, self.w - pw))
                py = y - ph if y - ph >= 0 else min(y + self.thick, max(0, self.h - ph))
                hit = lambda yy: any(px < r[2] and px + pw > r[0] and yy < r[3] and yy + ph > r[1] for r in placed)
                for cand in (py, y + self.thick, *(y + self.thick + k * ph for k in range(1, 6))):
                    cand = min(max(0, cand), max(0, self.h - ph))
                    if not hit(cand):
                        py = cand
                        break
                placed.append((px, py, px + pw, py + ph))
                roi = frame[py:py + ph, px:px + pw]
                pr = pill[:roi.shape[0], :roi.shape[1]]
                alpha = pr[:, :, 3:4].astype(np.float32) / 255.0
                roi[:] = (pr[:, :, :3] * alpha + roi * (1 - alpha)).astype(np.uint8)
        return frame


def _texts(animals: list[dict], labels: dict) -> dict[int, tuple[str, str]]:
    many = len(animals) > 1
    out = {}
    for k, a in enumerate(animals):
        aid = a.get("animal_id", k + 1)
        lb = labels.get(aid) or labels.get(str(aid)) or {}
        name = lb.get("nombre") or "Animal"
        ident = a.get("identificacion") or {}
        model = ident.get("modelo") or {}
        if not lb.get("verificado") and model.get("puntaje") is not None and lb.get("estado") == "prediccion":
            name += f" {round(float(model['puntaje']) * 100)} %"
        out[aid] = ((f"a{aid} · " if many else "") + name, color(aid))
    return out


def records(data_folder: Path, settings) -> dict[str, dict]:
    """Registros de video_detections.json por ruta normalizada (se lee una vez por descarga)."""
    jp = Path(data_folder) / settings.output["detections_json"]
    if not jp.exists():
        return {}
    return {detections_json._norm(r.get("video_filepath", "")): r for r in detections_json.load(jp)}


def labels_of(rec: dict | None, taxonomy) -> dict:
    """Especie de cada animal (verificada por una persona o, si no, la del modelo), como SpeciesReview.file_labels."""
    out = {}
    for k, a in enumerate(ReviewService.animals_of(rec)):
        ident = a.get("identificacion") or {}
        rev, model = ident.get("revision"), ident.get("modelo") or {}
        label = (rev or {}).get("etiqueta") or model.get("etiqueta")
        nom = "Animal"
        if label:
            t = taxonomy.taxon(label) if taxonomy is not None else None
            if t is not None:
                d = t.as_dict()
                if d.get("nivel") in ("ninguno", "reino"):
                    nom = "Animal sin identificar"
                else:
                    com = (d.get("nombre_comun") or "").strip()
                    nom = (com[:1].upper() + com[1:]) if com else (d.get("nombre_cientifico") or "Animal")
            else:
                parts = [x for x in str(label).split(";") if x.strip()]
                nom = parts[-1].strip().capitalize() if parts else "Animal"
        out[a.get("animal_id", k + 1)] = {"nombre": nom, "verificado": bool(rev),
                                          "estado": "verificado" if rev else ("prediccion" if label else "sin identificar")}
    return out


def _ffmpeg() -> str | None:
    try:
        import imageio_ffmpeg  # opcional
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def render(data_folder: Path, settings, rel: str, recs: dict, taxonomy, boxes: bool, names: bool, out_dir: Path,
           cancel=None) -> Path:
    """Escribe en out_dir la copia del archivo con lo pedido y devuelve su ruta (o el original si no hay nada que
    dibujar). `recs`: records(); `taxonomy`: para el nombre de la especie."""
    data_folder = Path(data_folder)
    src = (data_folder / rel).resolve()
    if data_folder.resolve() not in src.parents or not src.is_file():
        raise FileNotFoundError("Archivo fuera de la carpeta o inexistente.")
    rec = recs.get(detections_json._norm(src))
    animals = ReviewService.animals_of(rec)
    labels = labels_of(rec, taxonomy) if animals and names else {}
    if not (boxes or names) or not animals:
        return src
    texts = _texts(animals, labels)
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = "_recuadros" if boxes and not names else "_nombres" if names and not boxes else "_recuadros_nombres"
    if src.suffix.lower() not in VIDEO_EXT:
        frame = cv2.imdecode(np.fromfile(str(src), np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError(f"No se pudo leer {src.name}.")
        lab = Labeler(frame.shape[1], frame.shape[0], boxes, names)
        ents = [(a["megadetector_bbox"], *texts[a.get("animal_id", k + 1)]) for k, a in enumerate(animals)
                if a.get("megadetector_bbox")]
        out = out_dir / f"{src.stem}{tag}.jpg"
        ok, buf = cv2.imencode(".jpg", lab.draw(frame, ents), [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise ValueError("No se pudo escribir la imagen.")
        out.write_bytes(buf.tobytes())
        return out
    return _render_video(src, rec, animals, texts, settings, boxes, names, out_dir / f"{src.stem}{tag}.mp4", cancel)


def _render_video(src: Path, rec: dict, animals, texts, settings, boxes, names, out: Path, cancel) -> Path:
    cap = cv2.VideoCapture(str(src), cv2.CAP_FFMPEG)
    if not cap.isOpened():
        raise ValueError(f"No se pudo abrir {src.name}.")
    fps = cap.get(cv2.CAP_PROP_FPS) or (rec.get("conteo") or {}).get("fps") or 30
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    gap = float(settings.section("video").get("track_max_gap_seconds", 1.5)) * fps
    lab = Labeler(w, h, boxes, names)
    ff = _ffmpeg()
    proc = writer = None
    if ff:
        # cuadros por la entrada estándar; el audio se toma del original si lo tiene
        cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", f"{fps}",
               "-i", "-", "-i", str(src), "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(out)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        for fourcc in ("avc1", "mp4v"):
            writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*fourcc), fps, (w, h))
            if writer.isOpened():
                break
            writer.release()
            writer = None
        if writer is None:
            cap.release()
            raise ValueError("No hay un codificador de video disponible.")
    fr = 0
    try:
        while True:
            if cancel is not None and cancel.is_set():
                raise InterruptedError("Cancelado.")
            ok, frame = cap.read()
            if not ok:
                break
            fr += 1                                         # cuadros contados desde 1, como en la Etapa 1
            ents = []
            for k, a in enumerate(animals):
                bb = box_at(a, fr, fps, gap)
                if bb:
                    ents.append((bb, *texts[a.get("animal_id", k + 1)]))
            frame = lab.draw(frame, ents)
            if proc:
                proc.stdin.write(frame.tobytes())
            else:
                writer.write(frame)
    finally:
        cap.release()
        if proc:
            try:
                proc.stdin.close()
            except OSError:
                pass
            err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
            if proc.wait() != 0:
                out.unlink(missing_ok=True)
                raise ValueError(f"No se pudo codificar el video: {err[-300:]}")
        if writer is not None:
            writer.release()
    return out


def build_zip(data_folder: Path, settings, rels: list[str], taxonomy, boxes: bool, names: bool, out_zip: Path,
              progress=None, cancel=None) -> dict:
    """Zip con una carpeta por cámara. Devuelve el resumen."""
    recs = records(data_folder, settings) if (boxes or names) else {}
    tmp = out_zip.parent / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    done, errors = 0, []
    try:
        with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_STORED) as z:     # fotos y videos ya vienen comprimidos
            for i, rel in enumerate(rels):
                if cancel is not None and cancel.is_set():
                    raise InterruptedError("Cancelado.")
                if progress:
                    progress(i, len(rels), rel)
                try:
                    p = render(data_folder, settings, rel, recs, taxonomy, boxes, names, tmp, cancel)
                    cam = Path(rel).parts[0]
                    z.write(p, f"{cam}/{p.name}")
                    if p.parent == tmp:
                        p.unlink(missing_ok=True)
                    done += 1
                except InterruptedError:
                    raise
                except Exception as exc:                      # un archivo dañado no frena el lote
                    errors.append(f"{rel}: {exc}")
                    logger.warning(f"Descarga: no se pudo preparar {rel}: {exc}")
            if errors:
                z.writestr("NO_INCLUIDOS.txt", "\n".join(errors))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if progress:
        progress(len(rels), len(rels), "")
    return {"archivos": done, "errores": errors}
