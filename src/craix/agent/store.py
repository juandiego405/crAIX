"""
Persistencia del agente dentro de la carpeta madre, en _craix_agente/ (nunca dentro de una camara):

  propuestas.json     estado actual de cada propuesta (escritura atomica)
  bitacora.jsonl      todo lo que hizo el agente y lo que decidio cada persona; solo crece
  evidencia/          imagenes exactas que vio quien aprueba (y los recortes preliminares)
  senales.json        resultado del reanalisis con MegaDetector (posibles omitidos)
  revisados.json      lo que el agente ya reviso sin hallazgos (para no gastar presupuesto dos veces)
  trabajos.json       trabajos de larga duracion
"""

from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path

from ..storage.detections_json import swap
from ..storage.escritor import claim

FOLDER = "_craix_agente"
_lock = threading.RLock()


def now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class AgentStore:
    def __init__(self, data_folder: Path):
        self.root = Path(data_folder) / FOLDER
        self.lock = _lock

    def _read(self, name: str, default):
        p = self.root / name
        if not p.exists():
            return default
        return json.loads(p.read_text(encoding="utf-8"))   # dañado: se informa, no se pisa con uno vacio

    def _write(self, name: str, data) -> None:
        claim(self.root.parent)
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / (name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        swap(tmp, self.root / name)

    # ------------------------------------------------------------------ propuestas
    def proposals(self) -> dict[str, dict]:
        with _lock:
            return self._read("propuestas.json", {})

    def next_id(self) -> str:
        nums = [int(k[2:]) for k in self.proposals()]
        return f"P-{max(nums or [0]) + 1:04d}"

    def save_proposal(self, *many: dict) -> None:
        with _lock:
            data = self.proposals()
            data.update({p["id"]: p for p in many})
            self._write("propuestas.json", data)

    # ------------------------------------------------------------------ bitacora
    def log(self, event: str, who: str, **extra) -> None:
        claim(self.root.parent)
        with _lock:
            self.root.mkdir(parents=True, exist_ok=True)
            row = {"fecha": now(), "evento": event, "quien": who, **{k: v for k, v in extra.items() if v is not None}}
            with open(self.root / "bitacora.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def history(self) -> list[dict]:
        p = self.root / "bitacora.jsonl"
        if not p.exists():
            return []
        with _lock, open(p, encoding="utf-8") as fh:
            return [json.loads(ln) for ln in fh if ln.strip()]

    # ------------------------------------------------------------------ evidencia
    def save_evidence(self, name: str, jpeg: bytes) -> str:
        d = self.root / "evidencia"
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(jpeg)
        return name

    def evidence(self, name: str) -> Path:
        p = self.root / "evidencia" / Path(name).name
        if not p.is_file():
            raise FileNotFoundError(name)
        return p

    # ------------------------------------------------------------------ tablas simples
    def table(self, name: str) -> dict:
        with _lock:
            return self._read(f"{name}.json", {})

    def update_table(self, name: str, values: dict) -> None:
        with _lock:
            data = self.table(name)
            data.update(values)
            self._write(f"{name}.json", data)

    def drop_row(self, name: str, key: str) -> dict | None:
        """Quita una fila y la devuelve (None si no estaba)."""
        with _lock:
            data = self.table(name)
            row = data.pop(key, None)
            if row is not None:
                self._write(f"{name}.json", data)
            return row
