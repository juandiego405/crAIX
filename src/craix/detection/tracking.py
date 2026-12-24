"""
Seguimiento de animales entre cuadros y conteo de individuos.

MegaDetector encuentra los animales en cada cuadro, pero no sabe que el pecari del cuadro 30 es el mismo
del cuadro 45. Este modulo:
  * une las cajas de cuadros sucesivos en "trayectorias" (una por animal candidato), por solapamiento
    y cercania, con una prediccion simple de movimiento para los animales que corren;
  * conserva el mejor recorte de cada trayectoria (misma regla de siempre: confianza x area);
  * calcula el conteo de individuos como el MAXIMO de animales vistos a la vez en un mismo cuadro
    (criterio de "numero minimo de individuos"). Las trayectorias pueden partirse si un animal se tapa
    o sale y vuelve a entrar; por eso el conteo NO es el numero de trayectorias.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


def iou(a: list[float], b: list[float]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def contained(small: list[float], big: list[float]) -> float:
    """Fraccion del area de `small` que cae dentro de `big`."""
    sx, sy, sw, sh = small
    bx, by, bw, bh = big
    ix = max(0.0, min(sx + sw, bx + bw) - max(sx, bx))
    iy = max(0.0, min(sy + sh, by + bh) - max(sy, by))
    area = sw * sh
    return (ix * iy) / area if area > 0 else 0.0


def dedupe(detections: list[dict], containment: float = 0.9) -> list[dict]:
    """
    Quita cajas repetidas del mismo animal (por ejemplo, una caja para el cuerpo y otra casi igual dentro).
    Se conserva la de mayor confianza. Solo aplica a cajas casi totalmente contenidas en otra.
    """
    kept: list[dict] = []
    for d in sorted(detections, key=lambda d: -d["conf"]):
        if any(contained(d["bbox"], k["bbox"]) >= containment and contained(k["bbox"], d["bbox"]) >= 0.5
               for k in kept):
            continue
        kept.append(d)
    return kept


@dataclass
class Track:
    id: int
    bbox: list[float]
    last_frame: int
    velocity: tuple[float, float] = (0.0, 0.0)  # desplazamiento del centro por cuadro
    frames: list[int] = field(default_factory=list)
    confs: list[float] = field(default_factory=list)
    # Caja en cada cuadro analizado: [cuadro, x, y, ancho, alto, confianza] (relativos 0-1).
    boxes: list[list[float]] = field(default_factory=list)
    best_score: float = 0.0
    best_frame_number: int = -1
    best_detection: dict | None = None
    best_image: np.ndarray | None = None

    @property
    def hits(self) -> int:
        return len(self.frames)

    def predicted(self, frame_no: int) -> list[float]:
        dt = frame_no - self.last_frame
        x, y, w, h = self.bbox
        return [x + self.velocity[0] * dt, y + self.velocity[1] * dt, w, h]

    def summary(self) -> dict:
        return {
            "id": self.id,
            "primer_frame": self.frames[0],
            "ultimo_frame": self.frames[-1],
            "frames_detectado": self.hits,
            "confianza_max": round(max(self.confs), 4),
            "frames": list(self.frames),
            "trayectoria": [list(b) for b in self.boxes],
        }


class Tracker:
    """
    Seguimiento por asignacion voraz (greedy): cada caja nueva se une a la trayectoria activa mas
    parecida (solapamiento con la posicion predicha o, si no hay solapamiento, cercania de centros).
    """

    def __init__(self, max_gap_frames: int, min_hits: int = 2, iou_min: float = 0.05,
                 distance_factor: float = 1.0):
        self.max_gap = max(1, int(max_gap_frames))
        self.min_hits = max(1, int(min_hits))
        self.iou_min = iou_min
        self.distance_factor = distance_factor
        self.tracks: list[Track] = []
        self._next_id = 1

    def _similarity(self, track: Track, det_bbox: list[float], frame_no: int) -> float:
        pred = track.predicted(frame_no)
        overlap = iou(pred, det_bbox)
        if overlap >= self.iou_min:
            return 1.0 + overlap  # siempre preferido frente a la sola cercania
        px, py = pred[0] + pred[2] / 2, pred[1] + pred[3] / 2
        dx, dy = det_bbox[0] + det_bbox[2] / 2, det_bbox[1] + det_bbox[3] / 2
        dist = math.hypot(px - dx, py - dy)
        size = max(pred[2], pred[3], det_bbox[2], det_bbox[3])
        limit = self.distance_factor * size
        # tamanos muy distintos no son el mismo animal
        area_ratio = (det_bbox[2] * det_bbox[3]) / max(pred[2] * pred[3], 1e-9)
        if dist > limit or not (0.25 <= area_ratio <= 4.0):
            return 0.0
        return 1.0 - dist / limit  # 0..1

    def update(self, detections: list[dict], frame_no: int,
               frame: np.ndarray | None = None) -> list[tuple[dict, Track]]:
        active = [t for t in self.tracks if frame_no - t.last_frame <= self.max_gap]
        pairs = []
        for ti, t in enumerate(active):
            for di, d in enumerate(detections):
                s = self._similarity(t, d["bbox"], frame_no)
                if s > 0:
                    pairs.append((s, ti, di))
        pairs.sort(reverse=True)
        used_t, used_d, assigned = set(), set(), {}
        for s, ti, di in pairs:
            if ti in used_t or di in used_d:
                continue
            used_t.add(ti)
            used_d.add(di)
            assigned[di] = active[ti]

        result = []
        for di, d in enumerate(detections):
            track = assigned.get(di)
            if track is None:
                track = Track(id=self._next_id, bbox=list(d["bbox"]), last_frame=frame_no)
                self._next_id += 1
                self.tracks.append(track)
            else:
                dt = max(frame_no - track.last_frame, 1)
                ox, oy = track.bbox[0] + track.bbox[2] / 2, track.bbox[1] + track.bbox[3] / 2
                nx, ny = d["bbox"][0] + d["bbox"][2] / 2, d["bbox"][1] + d["bbox"][3] / 2
                vx, vy = (nx - ox) / dt, (ny - oy) / dt
                track.velocity = (0.5 * track.velocity[0] + 0.5 * vx, 0.5 * track.velocity[1] + 0.5 * vy)
                track.bbox = list(d["bbox"])
                track.last_frame = frame_no
            track.frames.append(frame_no)
            track.confs.append(d["conf"])
            track.boxes.append([int(frame_no), *(round(float(v), 4) for v in d["bbox"]), round(float(d["conf"]), 3)])
            _, _, w_rel, h_rel = d["bbox"]
            score = d["conf"] * (w_rel * h_rel)
            if score > track.best_score:
                track.best_score = score
                track.best_frame_number = frame_no
                track.best_detection = d
                track.best_image = frame
            result.append((d, track))
        return result

    def confirmed(self) -> list[Track]:
        """Trayectorias con suficientes detecciones (descarta falsos positivos de un solo cuadro)."""
        good = [t for t in self.tracks if t.hits >= self.min_hits and t.best_detection is not None]
        good.sort(key=lambda t: t.frames[0])
        return good


def max_simultaneous(counts: list[int], min_frames: int = 2) -> int:
    """
    Mayor numero k de animales que aparecen a la vez en al menos `min_frames` cuadros analizados.
    Exigir mas de un cuadro evita que una caja duplicada en un solo cuadro infle el conteo. Si ningun
    valor se repite (videos muy cortos), se usa el maximo observado.
    """
    if not counts:
        return 0
    best = 0
    for k in range(1, max(counts) + 1):
        if sum(c >= k for c in counts) >= min_frames:
            best = k
    return best or max(counts)
