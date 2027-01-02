"""Uso del equipo y avance de los trabajos, leidos en este equipo. No consulta a ninguna IA."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time

_lock = threading.Lock()
_gpu: tuple[float, dict | None] = (0.0, None)


def gpu() -> dict | None:
    global _gpu
    with _lock:
        if time.monotonic() - _gpu[0] < 1.5 and _gpu[0]:
            return _gpu[1]
        out, exe = None, shutil.which("nvidia-smi")
        if exe:
            try:
                r = subprocess.run([exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                                    "--format=csv,noheader,nounits"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                name, *nums = [v.strip() for v in r.stdout.splitlines()[0].split(",")]
                use, used, total, temp = [float(v) if v.replace(".", "", 1).isdigit() else None for v in nums]
                out = {"nombre": name, "uso": use, "vram_mb": used, "vram_total_mb": total, "temperatura": temp}
            except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
                out = None
        _gpu = (time.monotonic(), out)
        return out


def read(svc) -> dict:
    import psutil
    mem, tasks = psutil.virtual_memory(), []
    job = svc.jobs.visible
    if job is not None and job.status in ("en_cola", "cargando_modelo", "procesando"):
        d = job.to_dict(log_since=1 << 60)
        tasks.append({"nombre": "Detección" if job is svc.jobs.current else "Reanálisis", "avance": d["progress"],
                      "transcurrido_s": d["elapsed_s"], "falta_s": d["eta_s"], "detalle": d["current_file"] or d["message"]})
    if svc.stage3.is_running():
        d = svc.stage3.current.to_dict()
        frac = d["done"] / d["total"] if d["total"] else 0
        tasks.append({"nombre": "Identificación de especies", "avance": frac, "transcurrido_s": d["elapsed_s"],
                      "falta_s": round(d["elapsed_s"] * (1 - frac) / frac) if frac > 0.02 else None, "detalle": f"{d['done']} de {d['total']}"})
    return {"cpu": psutil.cpu_percent(None), "ram_pct": mem.percent, "ram_gb": round(mem.used / 1e9, 1),
            "ram_total_gb": round(mem.total / 1e9, 1), "gpu": gpu(), "tareas": tasks}
