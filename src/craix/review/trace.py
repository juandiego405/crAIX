"""
Trazabilidad de la revision humana: un CSV que solo crece. Lo escribe el diario de operaciones (storage/operaciones.py).

Cada decision queda en una fila con fecha, revisor, archivo, lo que dijo el modelo, lo que decidio
la persona y las rutas antes y despues. El estado actual de un archivo es su ultima fila.
"""

from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass
from pathlib import Path

from ..storage.operaciones import csv_lock


@dataclass
class ReviewEntry:
    fecha_hora: str
    revisor: str
    camara: str
    archivo: str                 # nombre actual del archivo (despues de la decision)
    tipo: str                    # video | imagen
    clasificacion_modelo: str    # con_animales | sin_animales (donde lo dejo crAIX)
    decision: str                # aprobado | corregido
    clasificacion_final: str     # con_animales | sin_animales
    ruta_anterior: str
    ruta_nueva: str
    recorte_roi: str
    segundo_video: str           # cuadro elegido como recorte al pasar a "con animales"
    comentario: str
    recuadro_roi: str = ""       # x,y,ancho,alto (0-1) dibujado por la persona, o "cuadro_completo"
    lote: str = ""               # identificador comun de una aprobacion en bloque
    deshace: str = ""            # en una fila "deshecho": numero(s) de la(s) fila(s) que revierte
    conteo_modelo: str = ""      # individuos que conto crAIX (maximo visto a la vez)
    conteo_final: str = ""       # individuos confirmados por la persona
    operacion: str = ""          # identificador unico de la fila (lo pone operaciones.note)

    @classmethod
    def now(cls, **kwargs) -> "ReviewEntry":
        return cls(fecha_hora=dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), **kwargs)


class ReviewLog:
    def __init__(self, path: Path):
        self.path = path

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        with csv_lock, open(self.path, "r", newline="", encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh, delimiter=";"))

    def active_rows(self) -> list[tuple[int, dict]]:
        """
        Decisiones vigentes: (numero de fila, fila). Las filas "deshecho" no cuentan, y las que fueron
        deshechas tampoco. El numero de fila es estable porque el archivo solo crece.
        """
        rows = self.read()
        undone: set[int] = set()
        for row in rows:
            if row.get("decision") == "deshecho" and row.get("deshace"):
                undone.update(int(x) for x in row["deshace"].split(",") if x.strip().isdigit())
        return [(i, r) for i, r in enumerate(rows, start=1)
                if r.get("decision") != "deshecho" and i not in undone]

    def latest_by_file(self) -> dict[tuple[str, str], dict]:
        """(camara, archivo) -> ultima decision vigente (si se deshizo, vuelve a contar la anterior)."""
        latest: dict[tuple[str, str], dict] = {}
        for _, row in self.active_rows():
            latest[(row["camara"], row["archivo"])] = row
        return latest

    def last_group(self, reviewer: str) -> list[tuple[int, dict]]:
        """Ultima decision vigente de esta persona; si fue una aprobacion en bloque, todo el bloque."""
        mine = [(i, r) for i, r in self.active_rows() if r.get("revisor", "").strip() == reviewer.strip()]
        if not mine:
            return []
        last_i, last = mine[-1]
        if last.get("lote"):
            return [(i, r) for i, r in mine if r.get("lote") == last["lote"]]
        return [(last_i, last)]
