"""Registro opcional de CPU, RAM, GPU y VRAM durante el procesamiento."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import psutil


class ResourceMonitor:
    def __init__(self, log_file: Path, interval: float = 1.0):
        self.log_file = log_file
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._start = 0.0
        self._proc = psutil.Process()

    def _loop(self) -> None:
        try:
            import torch
            has_gpu = torch.cuda.is_available()
        except Exception:
            torch, has_gpu = None, False
        with open(self.log_file, "a", encoding="utf-8") as fh:
            while not self._stop.is_set():
                gpu = vram = 0.0
                if has_gpu:
                    try:
                        gpu = float(torch.cuda.utilization(0))
                        vram = torch.cuda.memory_allocated(0) / 1024 ** 2
                    except Exception:
                        pass
                fh.write(f"{time.time() - self._start:<12.1f}{psutil.cpu_percent():<10.1f}"
                         f"{psutil.virtual_memory().percent:<10.1f}"
                         f"{self._proc.memory_info().rss / 1024 ** 2:<18.2f}{gpu:<10.1f}{vram:<12.2f}\n")
                fh.flush()
                self._stop.wait(self.interval)

    def start(self) -> None:
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_file, "w", encoding="utf-8") as fh:
            fh.write(f"{'Tiempo (s)':<12}{'CPU (%)':<10}{'RAM (%)':<10}{'Memoria (MB)':<18}"
                     f"{'GPU (%)':<10}{'VRAM (MB)':<12}\n")
        self._start = time.time()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        with open(self.log_file, "a", encoding="utf-8") as fh:
            fh.write(f"\nTiempo total de ejecucion: {time.time() - self._start:.2f} segundos\n")
