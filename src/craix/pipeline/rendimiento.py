"""
Cuanto tarda cada parte del procesamiento y que tan fluida va la vista en vivo. Medir no frena: es anotar un numero por cuadro.

Queda en _craix_logs/rendimiento_*.json al terminar cada corrida, para comparar equipos y versiones con datos y no con impresiones.
"""

from __future__ import annotations

import math
import threading
import time

_STEP = math.log(1.05)                                   # casillas de 5 %: un percentil sale con ese error, sin guardar cada valor


class Times:
    """Duraciones en segundos. Ocupa lo mismo con mil valores que con diez millones."""

    def __init__(self):
        self.n, self.total, self.top, self._bins = 0, 0.0, 0.0, {}

    def add(self, seconds: float) -> None:
        self.n += 1
        self.total += seconds
        self.top = max(self.top, seconds)
        k = int(math.log(max(seconds, 1e-6) / 1e-6) / _STEP)
        self._bins[k] = self._bins.get(k, 0) + 1

    def percentile(self, p: float) -> float:
        left = self.n * p / 100
        for k, n in sorted(self._bins.copy().items()):
            left -= n
            if left <= 0:
                return min(self.top, 1e-6 * math.exp((k + 0.5) * _STEP))
        return self.top

    def ms(self) -> dict:
        return {"media": round(self.total / self.n * 1000, 2), "p95": round(self.percentile(95) * 1000, 2),
                "p99": round(self.percentile(99) * 1000, 2), "maximo": round(self.top * 1000, 2), "veces": self.n} if self.n else {}


# lo que se mide, en el orden en que ocurre
PARTS = {"lectura": "Leer el video", "espera": "Esperar un cuadro", "modelo": "MegaDetector", "seguimiento": "Seguir y contar",
         "vista": "Dibujar la vista en vivo", "retraso": "Del modelo a la vista lista", "envio": "Del modelo al navegador",
         "entre_cuadros": "Entre cuadros de la vista", "cambio": "Entre un archivo y otro", "recortes": "Guardar recortes", "guardar": "Guardar y mover"}
# Las que van una detras de otra y si marcan el ritmo; leer y dibujar van en otros hilos, a la vez.
IN_LINE = {"espera": "la lectura del archivo", "modelo": "MegaDetector (la GPU o el procesador)", "seguimiento": "el seguimiento y conteo",
           "recortes": "guardar los recortes", "guardar": "guardar y mover los archivos (el disco)"}
PAUSES = (0.25, 0.5, 1.0)                                # segundos sin cuadro nuevo dentro de un mismo video


class Performance:
    def __init__(self):
        self.times = {k: Times() for k in PARTS}
        self.started = time.perf_counter()
        self.files = self.dropped = self.queue_full = self.queue_seen = 0
        self.video_s = self.analysis_s = self.ram = self.vram = 0.0
        self.queue = 0
        self.pauses = dict.fromkeys(PAUSES, 0)
        self.ram_free = math.inf
        self.vram_pc = 0.0
        self._shown, self._media, self._sent = 0.0, None, 0
        self._stop: threading.Event | None = None
        self._cuda(reset=True)

    def add(self, part: str, since: float) -> float:
        """Anota lo que paso desde `since` y devuelve la hora, para medir lo siguiente."""
        now = time.perf_counter()
        self.times[part].add(now - since)
        return now

    def seen(self, waiting: int) -> None:
        self.queue_seen += 1
        self.queue_full += waiting >= max(1, self.queue - 1)

    def shown(self, since: float, media: str = "") -> None:
        """Un cuadro de `media` quedo listo para la pantalla; `since`: cuando lo entrego el modelo. Una pausa cuenta por larga que sea; el
        paso de un archivo a otro se anota aparte."""
        now = self.add("retraso", since)
        if self._shown and media == self._media:
            gap = now - self._shown
            self.times["entre_cuadros"].add(gap)
            for limit in PAUSES:
                self.pauses[limit] += gap > limit
        elif self._shown:
            self.times["cambio"].add(now - self._shown)
        self._shown, self._media = now, media

    def sent(self, seq: int, since: float) -> None:
        """El cuadro salio hacia la pagina. Con dos pestañas abiertas cuenta la primera."""
        if seq > self._sent and since:
            self._sent = seq
            self.add("envio", since)

    def file_done(self, video_s: float = 0.0, analysis_s: float = 0.0) -> None:
        self.files += 1
        self.video_s += video_s
        self.analysis_s += analysis_s
        self.sample()

    # ------------------------------------------------------------------ memoria: su pico es a mitad del video, no al terminar
    def sample(self) -> None:
        import psutil
        self.ram = max(self.ram, psutil.Process().memory_info().rss / 1e9)
        self.ram_free = min(self.ram_free, psutil.virtual_memory().available / 1e9)
        self.vram = max(self.vram, self._cuda())
        try:
            import torch
            if torch.cuda.is_available():
                free, total = torch.cuda.mem_get_info()
                self.vram_pc = max(self.vram_pc, (total - free) / 1e9)
        except Exception:                                # noqa: BLE001 - es informativo
            pass

    def start(self) -> None:
        self._stop = threading.Event()

        def loop(stop):
            while not stop.wait(1.0):
                self.sample()
        threading.Thread(target=loop, args=(self._stop,), name="craix-memoria", daemon=True).start()

    def stop(self) -> None:
        if self._stop:
            self._stop.set()

    @staticmethod
    def _cuda(reset: bool = False) -> float:
        try:
            import torch
            if not torch.cuda.is_available():
                return 0.0
            if reset:
                torch.cuda.reset_peak_memory_stats()
            return torch.cuda.max_memory_reserved() / 1e9
        except Exception:                                # noqa: BLE001 - es informativo
            return 0.0

    def summary(self) -> dict:
        t, elapsed = self.times, time.perf_counter() - self.started
        fps = lambda x: round(x.n / x.total, 1) if x.total else 0.0                                                    # noqa: E731
        busy = t["modelo"].total + t["seguimiento"].total + t["espera"].total
        line = {k: t[k].total for k in IN_LINE}
        whole = sum(line.values())
        top = max(line, key=line.get)
        # esperar cuadros es tiempo perdido por el modelo: con un cuarto ya vale la pena mirar el disco. Si nada domina, no se inventa una causa
        if whole >= 1 and line["espera"] > 0.25 * whole:
            top = "espera"
        slow = IN_LINE[top] if whole >= 1 and (top == "espera" or line[top] >= 0.5 * whole) else "nada en especial: el tiempo se reparte" if whole >= 1 else ""
        return {"archivos": self.files, "duracion_videos_s": round(self.video_s, 1), "tiempo_s": round(elapsed, 1),
                "velocidad": round(self.video_s / self.analysis_s, 2) if self.analysis_s else 0.0,
                "cuadros_por_segundo": round(t["modelo"].n / busy, 1) if busy else 0.0, "vista_por_segundo": fps(t["entre_cuadros"]),
                "cuadros_no_mostrados": self.dropped, "cola": self.queue,
                "cola_llena_pct": round(100 * self.queue_full / self.queue_seen) if self.queue_seen else 0,
                "ram_gb": round(self.ram, 2), "vram_gb": round(self.vram, 2),
                "ram_libre_minima_gb": round(self.ram_free, 2) if self.ram_free < math.inf else None, "vram_equipo_gb": round(self.vram_pc, 2),
                "pausas": {f"mas_de_{int(k * 1000)}_ms": n for k, n in self.pauses.items()},
                "limita": slow, "reparto_pct": {PARTS[k]: round(100 * v / whole) for k, v in line.items()} if whole else {},
                "partes_ms": {PARTS[k]: v.ms() for k, v in t.items() if v.n}}
