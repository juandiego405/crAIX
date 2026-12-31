"""
¿Funciona todo en este equipo? Lo usan crAIX.exe --verificar (empaquetar.bat lo corre antes de entregar) y la ventana «Estado del sistema».

Cada pieza se prueba de verdad (se transforma una coordenada, se lee un video, se guarda un registro), porque una que falte en el
empaquetado debe descubrirse aqui y no en el equipo de otra persona.
"""

from __future__ import annotations

import socket
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np


class Warn(Exception):
    """Funciona sin esto, pero conviene saberlo."""


@contextmanager
def no_internet(tried: list[str]):
    """Corta las conexiones hacia afuera de este proceso: demuestra que lo local no necesita internet. Anota quien lo intento."""
    connect, look = socket.socket.connect, socket.getaddrinfo
    local = lambda h: str(h) in ("127.0.0.1", "::1", "localhost", "None", "")                                          # noqa: E731

    def no_connect(self, address):
        if isinstance(address, tuple) and not local(address[0]):
            tried.append(str(address[0]))
            raise OSError("sin internet (prueba)")
        return connect(self, address)

    def no_look(host, *a, **k):
        if not local(host.decode() if isinstance(host, bytes) else host):
            tried.append(str(host))
            raise socket.gaierror("sin internet (prueba)")
        return look(host, *a, **k)
    socket.socket.connect, socket.getaddrinfo = no_connect, no_look
    try:
        yield
    finally:
        socket.socket.connect, socket.getaddrinfo = connect, look


def online() -> bool | None:
    """Lo que dice Windows de la conexion, sin llamar a ningun sitio."""
    try:
        import ctypes
        return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(ctypes.c_ulong()), 0))
    except Exception:                                    # noqa: BLE001 - otro sistema
        return None


# ------------------------------------------------------------------ pruebas
def _interface(_):
    from .api import server
    static = Path(server.__file__).with_name("static")
    missing = [f for f in ("index.html", "app.js", "styles.css", "dark.css") if not (static / f).exists()]
    if missing:
        raise FileNotFoundError("faltan " + ", ".join(missing))


def _folder_picker(_):
    import tkinter  # noqa: F401  «Examinar» abre el selector de carpetas de Windows con tkinter
    from tkinter import filedialog  # noqa: F401


def _database(settings):
    from .storage import detections_json
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / settings.output["detections_json"]
        row = {"video_filepath": str(Path(tmp) / "CAM" / "detected_videos" / "ñandú 1.mp4"), "conteo": {"individuos_modelo": 1}}
        detections_json.update(path, lambda r: r.append(row))
        detections_json.mirror(path)
        if detections_json.load(path) != [row] or not path.exists():
            raise RuntimeError("lo guardado no quedó igual")
    return "guarda y lee"


def _video(_):
    import cv2
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "prueba.mp4")
        out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
        for i in range(12):
            out.write(np.full((240, 320, 3), i * 20, np.uint8))
        out.release()
        cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG)
        n = 0
        while cap.read()[0]:
            n += 1
        cap.release()
    if n != 12 or not cv2.imencode(".jpg", np.zeros((8, 8, 3), np.uint8))[0]:
        raise RuntimeError(f"se leyeron {n} de 12 cuadros")
    return f"OpenCV {cv2.__version__}"


def _analytics(_):
    from .ecology import catalogs, geo
    from .ecology.timeutil import valid_tz
    n = len(catalogs.divipola()["municipios"])
    if not n:
        raise FileNotFoundError("no se encontraron los municipios (DIVIPOLA)")
    if not valid_tz("America/Bogota"):
        raise RuntimeError("no se encontró la zona horaria America/Bogota (paquete tzdata)")
    return f"{n} municipios y zonas horarias"


def _coordinates(_):
    import pyproj
    from .ecology import geo
    if not (Path(pyproj.datadir.get_data_dir()) / "proj.db").exists():
        raise FileNotFoundError("falta proj.db")
    x, y = geo.to_projected(4.0, -73.0, 9377)            # el origen nacional: sus coordenadas estan fijadas por norma
    if abs(x - 5_000_000) > 0.01 or abs(y - 2_000_000) > 0.01:
        raise RuntimeError(f"transformación incorrecta en el origen nacional ({x:.2f}, {y:.2f})")
    back = pyproj.Transformer.from_crs(9377, 4326, always_xy=True).transform(*geo.to_projected(6.25, -75.56, 9377))
    if abs(back[0] + 75.56) > 1e-7 or abs(back[1] - 6.25) > 1e-7:
        raise RuntimeError("la transformación de ida y vuelta no da el mismo punto")
    return f"EPSG:9377 exacto (PROJ {pyproj.proj_version_str})"


def _species_files(settings):
    from .modelos import companions, label_order
    from .species.taxonomy import Taxonomy
    tax = Taxonomy(settings.species_model_dir)
    labels = [x for x in (tax.model_dir / tax.info["classifier_labels"]).read_text(encoding="utf-8").splitlines() if x.strip()]
    label_order(labels, tax.info)
    lost = [x for x in labels if x.split(";")[0].strip() not in tax.by_uuid]
    if lost:
        raise RuntimeError(f"{len(lost)} especies del clasificador no están en la taxonomía (p. ej. {lost[0].split(';')[-1]}): son de versiones distintas")
    if changed := companions(tax.model_dir, tax.info):
        raise Warn("distintos de los originales: " + ", ".join(changed))
    return f"versión {tax.version}, {len(labels)} etiquetas en su orden y en la taxonomía"


def _export_video(_):
    import imageio_ffmpeg
    exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
    if not exe.exists():
        raise Warn(f"falta {exe.name}")
    return "H.264 con audio"


def _templates(_):
    from .ecology.export import _templates_dir
    folder = _templates_dir()
    n = len(list(folder.glob("*.xlsx"))) if folder.exists() else 0
    if not n:
        raise Warn("no hay plantilla cargada; se puede cargar desde Analítica")
    return f"{n} plantilla(s)"


def _excel(_):
    import io
    import openpyxl
    book, out = openpyxl.Workbook(), io.BytesIO()
    book.active["A1"] = "ñ"
    book.save(out)
    if openpyxl.load_workbook(io.BytesIO(out.getvalue())).active["A1"].value != "ñ":
        raise RuntimeError("el archivo no se lee igual")


def _voice(_):
    from .chat.voz import ROOT
    if not ROOT.exists() or not any(ROOT.rglob("model.bin")):
        raise Warn("falta el modelo de voz: se baja una vez, desde el chat")
    return "en este equipo"


CHECKS = [("Interfaz", _interface), ("Selector de carpetas", _folder_picker), ("Base de datos", _database), ("Lectura de videos y fotos", _video),
          ("Etiquetas y taxonomía de especies", _species_files), ("Analítica", _analytics), ("Transformación de coordenadas", _coordinates),
          ("Archivos de Excel", _excel), ("Videos con recuadros", _export_video), ("Plantilla SiB", _templates), ("Dictado por voz", _voice)]


def run(settings, models=()) -> list[dict]:
    """`models`: [(nombre, fn(settings))] de los modelos, que cada quien carga a su manera. Estados: ok, aviso (se puede usar crAIX) y error."""
    out = []
    for name, fn in [*models, *CHECKS]:
        try:
            state, detail = "ok", fn(settings) or ""
        except Warn as exc:
            state, detail = "aviso", str(exc)
        except Exception as exc:                         # noqa: BLE001 - se informa cualquier fallo
            state, detail = "error", f"{type(exc).__name__}: {exc}"
        out.append({"nombre": name, "estado": state, "detalle": detail})
    return out
