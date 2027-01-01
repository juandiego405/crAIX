"""
crAIX - Restablecer carpeta de prueba.

Deja una carpeta madre como si nunca se hubiera procesado, para repetir pruebas de crAIX:
  * Saca los videos e imagenes de detected_videos, no_animals_videos, detected_images, people_* y
    no_animals_images, y los devuelve revueltos a la raiz de cada camara (OTMIN...).
  * Borra lo que genero crAIX en la prueba anterior: recortes de ROI_animal_images, resultados
    (video_detections.json, predictions.db, resumen_etapa1.csv, predictions.json...), _craix_logs
    la trazabilidad de la revision humana (revision_humana.csv, revision_especies.csv,
    identificacion_especies.csv, ROI_descartados) y los respaldos _respaldo_reset_* que dejaban
    versiones anteriores de este script.
  * Borra toda la Analitica de la carpeta (_craix_analitica): campana, ubicaciones, instalaciones, reportes,
    entregas SiB y caches. La carpeta queda con la estructura original: solo las carpetas de camara con sus
    videos e imagenes. Antes de borrar se guarda una copia comprimida de _craix_analitica FUERA de la carpeta
    de datos, en crAIX/respaldos_restablecer/, por si se necesita recuperar algo.

Los videos e imagenes originales NUNCA se borran: solo vuelven a la raiz de su camara.

Tambien se puede restablecer SOLO LAS ESPECIES, para repetir pruebas desde «Identificar especies» sin volver a detectar: se quitan las
predicciones de SpeciesNet, las especies confirmadas o corregidas, las propuestas y mosaicos de especies del agente y el analisis de
comportamiento. Se conserva todo lo anterior: la deteccion, los recortes, la revision de detecciones, los individuos agregados o quitados
y la Analitica. Antes se guarda una copia comprimida en crAIX/respaldos_restablecer/.

Uso:
  doble clic en restablecer_prueba.bat           (ventana para elegir la carpeta)
  python restablecer_prueba.py "C:\\ruta\\carpeta madre" [--especies] [--solo-ver]
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

MEDIA_EXT = {".mp4", ".mov", ".avi", ".jpg", ".jpeg", ".png"}
SOURCE_SUBFOLDERS = ["detected_videos", "no_animals_videos", "detected_images", "no_animals_images",
                     "people_videos", "people_images"]
ROI_SUBFOLDER = "ROI_animal_images"
REJECTED_SUBFOLDER = "ROI_descartados"
ROOT_RESULTS = ["video_detections.json", "consolidated_predictions.json",
                "final_predictions_with_all_details.json", "predictions.db",
                "resumen_etapa1.csv", "revision_humana.csv", "_craix_logs",
                "tiempos_craix.json", "_craix_reportes", "revision_especies.csv", "identificacion_especies.csv",
                "timelapse_reconocimiento_crAIX.json"]
# Analitica: se borra entera (con copia comprimida fuera de la carpeta de datos).
ANALYTICS = "_craix_analitica"
ANALYTICS_LISTS = {"estaciones": "sitios", "georreferencias": "coordenadas", "despliegues": "instalaciones",
                   "equipos": "camaras registradas", "fallas": "fallas"}
BACKUP_DIR = Path(__file__).resolve().parents[1] / "respaldos_restablecer"
REGISTRY = Path(__file__).resolve().parents[1] / "config" / "campanas.json"
CAMERA_RESULTS = ["predictions.json"]
# Recortes generados por crAIX que quedaron entre las fotos (no son capturas de la camara).
ROI_NAME = re.compile(r"_f\d+_(a\d+|revision\d*)_\d{8}_\d{6}(_dup\d+)?\.jpe?g$", re.IGNORECASE)


@dataclass
class Plan:
    data_folder: Path
    moves_to_root: list[tuple[Path, Path]] = field(default_factory=list)   # (origen, destino)
    to_delete: list[Path] = field(default_factory=list)                    # generado por crAIX
    cameras: dict[str, int] = field(default_factory=dict)                  # camara -> archivos que vuelven
    locations: dict[str, int] = field(default_factory=dict)                # lista de proyecto.json -> elementos

    def summary(self) -> str:
        lines = [f"Carpeta: {self.data_folder}", ""]
        if not self.cameras:
            lines.append("No se encontraron camaras con subcarpetas de resultados.")
        for cam, n in self.cameras.items():
            lines.append(f"  {cam}: {n} archivos vuelven a la raiz")
        lines.append("")
        lines.append(f"Total que vuelve a la raiz: {len(self.moves_to_root)}")
        if self.to_delete:
            lines.append("")
            lines.append("Se borra (generado por crAIX, se vuelve a crear al procesar):")
            for p in self.to_delete:
                rel = p.relative_to(self.data_folder)
                lines.append(f"  - {rel}" + ("/" if p.is_dir() else ""))
        if any(self.locations.values()):
            lines.append("")
            lines.append("Analitica que se borra (_craix_analitica):")
            for key, label in ANALYTICS_LISTS.items():
                if self.locations.get(key):
                    lines.append(f"  - {self.locations[key]} {label}")
            lines.append(f"  (copia comprimida en {BACKUP_DIR})")
        return "\n".join(lines)

    @property
    def has_work(self) -> bool:
        return bool(self.moves_to_root or self.to_delete or any(self.locations.values()))


def _unique(dest: Path, taken: set[Path]) -> Path:
    """Evita sobrescribir si dos subcarpetas tienen un archivo con el mismo nombre."""
    candidate, i = dest, 1
    while candidate.exists() or candidate in taken:
        candidate = dest.with_name(f"{dest.stem}_r{i}{dest.suffix}")
        i += 1
    taken.add(candidate)
    return candidate


def build_plan(data_folder: Path) -> Plan:
    if not data_folder.is_dir():
        raise FileNotFoundError(f"La carpeta no existe: {data_folder}")
    plan = Plan(data_folder=data_folder)
    taken: set[Path] = set()

    for cam in sorted(p for p in data_folder.iterdir() if p.is_dir() and not p.name.startswith(("_", "."))):
        count = 0
        for sub in SOURCE_SUBFOLDERS:
            folder = cam / sub
            if not folder.is_dir():
                continue
            for f in sorted(folder.rglob("*")):
                if f.is_file() and f.suffix.lower() in MEDIA_EXT:
                    if ROI_NAME.search(f.name):
                        plan.to_delete.append(f)       # recorte suelto: no vuelve como foto
                        continue
                    plan.moves_to_root.append((f, _unique(cam / f.name, taken)))
                    count += 1
        for f in sorted(cam.iterdir()):
            if f.is_file() and ROI_NAME.search(f.name):
                plan.to_delete.append(f)

        for sub in (ROI_SUBFOLDER, REJECTED_SUBFOLDER):
            if (cam / sub).is_dir():
                plan.to_delete.append(cam / sub)
        for name in CAMERA_RESULTS:
            if (cam / name).exists():
                plan.to_delete.append(cam / name)
        if count or any((cam / sub).is_dir() for sub in SOURCE_SUBFOLDERS + [ROI_SUBFOLDER, REJECTED_SUBFOLDER]):
            plan.cameras[cam.name] = count

    for name in ROOT_RESULTS:
        if (data_folder / name).exists():
            plan.to_delete.append(data_folder / name)
    plan.to_delete += sorted(p for p in data_folder.glob("_respaldo_reset_*") if p.is_dir())
    # cualquier otra carpeta o archivo de crAIX en la raiz (_craix_analitica, _craix_logs, _craix_reportes...)
    for p in sorted(data_folder.iterdir()):
        if p.name.lower().startswith("_craix") and p not in plan.to_delete:
            plan.to_delete.append(p)
    proj = _read_project(data_folder)
    if proj:
        plan.locations = {k: len(proj.get(k) or []) for k in ANALYTICS_LISTS}
        plan.locations["_"] = 1          # aunque no tenga ubicaciones, la Analitica existe y se borra
    return plan


def _read_project(data_folder: Path) -> dict | None:
    import json
    path = data_folder / ANALYTICS / "proyecto.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def backup_analytics(data_folder: Path) -> Path | None:
    """Copia comprimida de _craix_analitica fuera de la carpeta de datos (crAIX/respaldos_restablecer)."""
    import datetime as dt
    src = data_folder / ANALYTICS
    if not src.is_dir():
        return None
    BACKUP_DIR.mkdir(exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    base = BACKUP_DIR / f"{data_folder.name}_analitica_{stamp}"
    return Path(shutil.make_archive(str(base), "zip", root_dir=str(data_folder), base_dir=ANALYTICS))


def mark_registry(campaign_id: str | None, backup: Path | None, registry: Path | None = None) -> None:
    """Deja constancia en el registro de campañas de crAIX (config/campanas.json): la campaña no se borra del
    registro, queda marcada como restablecida con la ruta de su copia."""
    import datetime as dt
    import json
    import os
    registry = registry or REGISTRY
    if not campaign_id or not registry.is_file():
        return
    try:
        data = json.loads(registry.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for c in data.get("campanas", []):
        if c.get("id") == campaign_id:
            now = dt.datetime.now().isoformat(timespec="seconds")
            c["restablecida"] = now
            c.setdefault("eventos", []).append({
                "fecha": now, "tipo": "restablecer",
                "detalle": "Carpeta restablecida a su estructura original" + (f"; copia de la Analítica en {backup}" if backup else ""),
                **({"copia": str(backup)} if backup else {})})
    tmp = registry.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, registry)


def _only_generated(path: Path) -> bool:
    """Seguridad: una carpeta de recortes o de respaldo no debe contener videos originales."""
    if path.name in (ROI_SUBFOLDER, REJECTED_SUBFOLDER):
        return not any(f.suffix.lower() in {".mp4", ".mov", ".avi"} for f in path.rglob("*") if f.is_file())
    return True


def _retry(fn, attempts: int = 4, wait: float = 1.0):
    """Windows/OneDrive a veces bloquean un archivo unos segundos (sincronizando, generando miniaturas)."""
    for k in range(attempts):
        try:
            return fn()
        except PermissionError:
            if k == attempts - 1:
                raise
            time.sleep(wait)


def craix_running(ports=range(8765, 8776)) -> int | None:
    """Puerto de una copia de crAIX abierta en este equipo (o None)."""
    import json
    import urllib.request
    for port in ports:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.4) as r:
                if json.loads(r.read().decode("utf-8")).get("app") == "craix":
                    return port
        except Exception:
            continue
    return None


def craix_page_open(port: int) -> bool:
    """¿Hay una pestaña de crAIX abierta? (la pestaña avisa al servidor cada 20 s)."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.6) as r:
            age = json.loads(r.read().decode("utf-8")).get("pagina_s")
        return age is not None and age < 50
    except Exception:
        return False


def close_craix(port: int, wait_s: float = 8.0) -> str | None:
    """Cierra crAIX para que suelte los videos. Devuelve un mensaje si no se pudo (por ejemplo, procesando)."""
    import json
    import urllib.error
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown", data=b"", method="POST")
    try:
        urllib.request.urlopen(req, timeout=3).read()
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8")).get("detail") or str(exc)
        except Exception:
            return str(exc)
    except Exception:
        pass
    end = time.time() + wait_s
    while time.time() < end:
        if craix_running([port]) is None:
            time.sleep(0.5)          # que Windows termine de soltar los archivos
            return None
        time.sleep(0.3)
    return "crAIX no se cerró a tiempo."


def execute(plan: Plan, log=print) -> list[tuple[Path, str]]:
    """
    Mueve y borra lo del plan. Un archivo en uso no detiene todo: se sigue con los demas y se devuelve la
    lista de los que fallaron. Si algun archivo no pudo volver a la raiz, NO se borran los resultados
    (video_detections.json, recortes...), para no dejar la carpeta a medias: basta con repetir.
    """
    failed: list[tuple[Path, str]] = []
    for src, dst in plan.moves_to_root:
        if not src.exists():
            continue
        try:
            _retry(lambda: shutil.move(str(src), str(dst)))
        except OSError as exc:
            failed.append((src, getattr(exc, "strerror", None) or str(exc)))
    if failed:
        names = "\n".join(f"  - {p.parent.parent.name}\\{p.parent.name}\\{p.name}" for p, _ in failed[:12])
        more = f"\n  ... y {len(failed) - 12} mas" if len(failed) > 12 else ""
        log(f"{len(plan.moves_to_root) - len(failed)} archivos volvieron a la raiz, pero {len(failed)} estan en uso "
            f"por otro programa y no se pudieron mover:\n{names}{more}\n\n"
            "Cierre crAIX (y cualquier reproductor con esos videos), espere a que OneDrive termine de "
            "sincronizar y vuelva a pulsar Restablecer: continua con lo que falta. "
            "Los resultados aun no se borraron.")
        return failed
    backup = None
    campaign_id = ((_read_project(plan.data_folder) or {}).get("proyecto") or {}).get("id")
    if (plan.data_folder / ANALYTICS).is_dir():
        try:
            backup = backup_analytics(plan.data_folder)
        except OSError as exc:
            log(f"No se pudo guardar la copia de la Analitica ({exc}); no se borro nada de ella.")
            plan.to_delete = [p for p in plan.to_delete if p.name != ANALYTICS]
    deleted = 0
    for p in plan.to_delete:
        if not p.exists():
            continue
        try:
            if p.is_dir():
                if not _only_generated(p):
                    log(f"Se omitio {p.name}: contiene videos, revisela a mano.")
                    continue
                _retry(lambda: shutil.rmtree(p))
            else:
                _retry(p.unlink)
            deleted += 1
        except OSError as exc:
            failed.append((p, getattr(exc, "strerror", None) or str(exc)))

    # Quita las subcarpetas que quedaron vacias (crAIX las vuelve a crear).
    removed = 0
    for cam in plan.data_folder.iterdir():
        if not cam.is_dir() or cam.name.startswith(("_", ".")):
            continue
        for sub in SOURCE_SUBFOLDERS + [ROI_SUBFOLDER]:
            folder = cam / sub
            if folder.is_dir():
                for d in sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True):
                    if not any(d.iterdir()):
                        try:
                            d.rmdir()
                        except OSError:
                            pass
                if not any(folder.iterdir()):
                    try:
                        folder.rmdir()
                        removed += 1
                    except OSError:
                        pass
    try:
        mark_registry(campaign_id, backup)
    except OSError:
        pass
    msg = (f"Listo: {len(plan.moves_to_root)} archivos devueltos a la raiz, "
           f"{deleted} elementos generados borrados, {removed} subcarpetas vacias eliminadas."
           + (f"\nCopia de la Analitica: {backup}" if backup else ""))
    if failed:
        msg += ("\n\nNo se pudieron borrar (en uso): " + ", ".join(p.name for p, _ in failed)
                + ". Cierre lo que los tenga abiertos y vuelva a Restablecer.")
    log(msg)
    return failed


# ---------------------------------------------------------------------------- solo las especies
RECORDS, AGENT = "video_detections.json", "_craix_agente"
SPECIES_FILES = ["revision_especies.csv", "identificacion_especies.csv", "timelapse_reconocimiento_crAIX.json"]
# Del agente: lo que solo habla de especies se borra; en lo compartido con las detecciones se quitan esas filas.
SPECIES_AGENT = ["acercar.json", "descartadas.json", "comportamiento.json", "auditorias.json"]
SPECIES_PROPOSALS = {"especie", "especie_lote", "aceptar_especies", "especie_nueva", "no_es_animal"}


def _records():
    """Los registros se leen y guardan con el mismo modulo de crAIX (base de datos y copia en JSON)."""
    src = str(Path(__file__).resolve().parents[1] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from craix.storage import detections_json
    return detections_json


def _agent_rows(data_folder: Path) -> dict[str, tuple[dict, int]]:
    """{archivo del agente: (lo que queda, cuantas filas de especies se quitan)}"""
    import json
    keep = {"propuestas.json": lambda k, v: v.get("tipo") not in SPECIES_PROPOSALS, "mosaicos.json": lambda k, v: v.get("fase") != "especies",
            "revisados.json": lambda k, v: not k.startswith("especies|")}
    out = {}
    for name, fn in keep.items():
        path = data_folder / AGENT / name
        if path.is_file():
            rows = json.loads(path.read_text(encoding="utf-8"))
            left = {k: v for k, v in rows.items() if fn(k, v or {})}
            if len(left) < len(rows):
                out[name] = left, len(rows) - len(left)
    return out


@dataclass
class SpeciesPlan:
    data_folder: Path
    predicted: int = 0                  # recortes con prediccion de SpeciesNet
    confirmed: int = 0                  # de esos, con una especie decidida
    rows: dict[str, int] = field(default_factory=dict)
    to_delete: list[Path] = field(default_factory=list)
    detected: bool = False

    @property
    def has_work(self) -> bool:
        return bool(self.predicted or self.confirmed or self.rows or self.to_delete)

    def summary(self) -> str:
        lines = [f"Carpeta: {self.data_folder}", ""]
        if not self.detected:
            return "\n".join([*lines, "Esta carpeta todavia no tiene detecciones de crAIX: no hay especies que restablecer."])
        if not self.has_work:
            return "\n".join([*lines, "No hay nada de especies que borrar: ya esta lista para «Identificar especies»."])
        names = {"propuestas.json": "propuestas de especies del agente", "mosaicos.json": "mosaicos de especies", "revisados.json": "marcas de «ya mirado» por la IA"}
        lines += ["Se borra (solo especies):", f"  - {self.predicted} recortes con prediccion de SpeciesNet",
                  f"  - {self.confirmed} especies confirmadas o corregidas"]
        lines += [f"  - {n} {names[k]}" for k, n in self.rows.items()]
        lines += [f"  - {p.relative_to(self.data_folder)}" for p in self.to_delete]
        return "\n".join([*lines, "", "Se conserva: videos e imagenes en su sitio, deteccion, recortes, revision de detecciones, individuos",
                          "agregados o quitados, zona, Analitica y reportes ya creados.", "", f"Antes se guarda una copia comprimida en {BACKUP_DIR}"])


def build_species_plan(data_folder: Path) -> SpeciesPlan:
    if not data_folder.is_dir():
        raise FileNotFoundError(f"La carpeta no existe: {data_folder}")
    plan, store = SpeciesPlan(data_folder), _records()
    path = data_folder / RECORDS
    plan.detected = path.exists() or store.database(path).exists()
    if not plan.detected:
        return plan
    for rec in store.load(path):
        for a in rec.get("animales") or [rec.get("roi_detection") or {}]:
            ident = a.get("identificacion") or {}
            plan.predicted += bool(ident.get("modelo"))
            plan.confirmed += bool(ident.get("revision"))
    plan.rows = {k: n for k, (_, n) in _agent_rows(data_folder).items()}
    plan.to_delete = [p for p in [*(data_folder / n for n in SPECIES_FILES), *(data_folder / AGENT / n for n in SPECIES_AGENT)] if p.is_file()]
    return plan


def backup_species(data_folder: Path) -> Path:
    """Registros, trazabilidad y datos del agente tal como estaban (sin videos ni recortes)."""
    import datetime as dt
    import zipfile
    store = _records()
    store.flush()
    BACKUP_DIR.mkdir(exist_ok=True)
    out = BACKUP_DIR / f"{data_folder.name}_especies_{dt.datetime.now():%Y%m%d_%H%M%S}.zip"
    files = [data_folder / RECORDS, store.database(data_folder / RECORDS), data_folder / "revision_humana.csv", *(data_folder / n for n in SPECIES_FILES)]
    if (data_folder / AGENT).is_dir():
        files += [p for p in (data_folder / AGENT).iterdir() if p.suffix in (".json", ".jsonl")]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            if p.is_file():
                z.write(p, p.relative_to(data_folder).as_posix())
    return out


def execute_species(plan: SpeciesPlan, log=print) -> list[tuple[Path, str]]:
    """Primero la copia: si no se puede guardar, no se toca nada. Si algo queda en uso, repetir termina lo que falta."""
    if not plan.detected or not plan.has_work:
        log(plan.summary())
        return []
    folder, store = plan.data_folder, _records()
    from craix.storage import escritor
    escritor.claim(folder)
    try:
        return _clear_species(plan, folder, store, log)
    finally:
        escritor.release(folder)                 # esta ventana sigue abierta y crAIX vuelve a abrirse: la campaña es suya


def _clear_species(plan: SpeciesPlan, folder: Path, store, log) -> list[tuple[Path, str]]:
    import datetime as dt
    import json
    import os
    backup = backup_species(folder)

    def clean(records):
        for rec in records:
            for a in [*(rec.get("animales") or []), *(rec.get("animales_eliminados") or []), rec.get("roi_detection") or {}]:
                a.pop("identificacion", None)
        return True
    store.update(folder / RECORDS, clean)
    store.flush()
    failed: list[tuple[Path, str]] = []
    for name, (left, _) in _agent_rows(folder).items():
        path = folder / AGENT / name
        tmp = path.with_name(name + ".tmp")
        try:
            tmp.write_text(json.dumps(left, ensure_ascii=False, indent=1), encoding="utf-8")
            _retry(lambda: os.replace(tmp, path))
        except OSError as exc:
            failed.append((path, getattr(exc, "strerror", None) or str(exc)))
    for p in plan.to_delete:
        try:
            _retry(lambda: p.unlink(missing_ok=True))
        except OSError as exc:
            failed.append((p, getattr(exc, "strerror", None) or str(exc)))
    if (folder / AGENT).is_dir():
        with open(folder / AGENT / "bitacora.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"fecha": f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}", "evento": "especies_restablecidas", "quien": "restablecer_prueba",
                                 "recortes": plan.predicted, "confirmadas": plan.confirmed, "copia": str(backup)}, ensure_ascii=False) + "\n")
    log(f"Listo: {plan.predicted} recortes quedaron sin especie. La deteccion y su revision se conservan.\nCopia: {backup}"
        + ("\n\nNo se pudieron cambiar (en uso): " + ", ".join(p.name for p, _ in failed) + ". Cierrelos y repita." if failed else ""))
    return failed


# ---------------------------------------------------------------------------- ventana
def reopen_craix(page_open: bool) -> bool:
    """
    Vuelve a abrir crAIX tal como lo abre el acceso directo (pythonw + crAIX.pyw, sin ventana de consola) después
    de haberlo cerrado para restablecer. Si había una pestaña abierta, no se abre otra: esa se recarga sola.
    """
    import subprocess
    root = Path(__file__).resolve().parents[1]
    pyw = root / "scripts" / "crAIX.pyw"
    exe = next((c for c in (Path(sys.executable).with_name("pythonw.exe"), root / ".venv" / "Scripts" / "pythonw.exe")
                if c.exists()), None)
    args = ["--reinicio"] if page_open else []
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        if exe and pyw.exists():
            subprocess.Popen([str(exe), str(pyw), *args], cwd=str(root), creationflags=flags, close_fds=True)
            return True
        bat = root / "crAIX.bat"
        if bat.exists():
            subprocess.Popen(["cmd", "/c", "start", "", str(bat), *args], cwd=str(root),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return True
    except OSError:
        pass
    return False


def run_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext

    root = tk.Tk()
    root.title("crAIX - Restablecer carpeta de prueba")
    root.geometry("720x560")
    state = {"folder": None}
    what = tk.StringVar(value="todo")

    def log(msg: str) -> None:
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("end", msg)
        box.configure(state="disabled")

    def preview() -> Plan | None:
        if not state["folder"]:
            return None
        try:
            plan = (build_species_plan if what.get() == "especies" else build_plan)(state["folder"])
        except Exception as exc:
            log(f"Error: {exc}")
            run_btn.configure(state="disabled")
            return None
        log(plan.summary())
        run_btn.configure(state="normal" if plan.has_work else "disabled")
        return plan

    def choose() -> None:
        path = filedialog.askdirectory(title="Seleccione la carpeta madre (la que contiene las OTMIN)")
        if path:
            state["folder"] = Path(path)
            folder_lbl.configure(text=str(state["folder"]))
            preview()

    def run() -> None:
        plan = preview()
        if not plan:
            return
        # crAIX abierto (aunque sea sin ventana, en segundo plano) puede tener videos en uso: se reinicia solo
        # (se cierra, se restablece y vuelve a abrirse; la pestaña que estaba abierta se recarga sola).
        port = craix_running()
        species = isinstance(plan, SpeciesPlan)
        if not messagebox.askyesno(
            "Confirmar",
            f"Se borran las especies de {plan.predicted} recortes ({plan.confirmed} ya confirmadas o corregidas) y lo que el agente hizo con ellas.\n\n"
            "Se conservan la detección, los recortes y la revisión de detecciones. Queda una copia comprimida en crAIX\\respaldos_restablecer.\n"
            + ("\ncrAIX está abierto: se reiniciará solo (unos segundos) y su página se actualizará sola.\n" if port is not None else "")
            + "\n¿Continuar?" if species else
            f"Se devolveran {len(plan.moves_to_root)} archivos a la raiz de cada camara.\n"
            f"Se borraran {len(plan.to_delete)} elementos generados por crAIX "
            "(recortes, resultados, logs y respaldos viejos).\n"
            + ("Tambien se borra toda la Analitica de esta carpeta (campana, ubicaciones, instalaciones, "
               "reportes y entregas). Queda una copia comprimida en crAIX\\respaldos_restablecer.\n"
               if any(plan.locations.values()) else "") + "\n"
            "Los videos e imagenes originales no se borran.\n"
            + ("crAIX está abierto: se reiniciará solo (unos segundos) y su página se actualizará sola.\n"
               if port is not None else "") + "\n"
            "¿Continuar?"):
            return
        closed = page_open = False
        if port is not None:
            page_open = craix_page_open(port)
            problem = close_craix(port)
            if problem:
                messagebox.showerror("crAIX", f"No se pudo reiniciar crAIX: {problem}")
                return
            closed = True
        failed, error = [], None
        try:
            failed = (execute_species if species else execute)(plan, log=lambda m: None)
        except Exception as exc:
            error = str(exc)
        reopened = closed and reopen_craix(page_open)      # antes del aviso: crAIX vuelve mientras se lee
        back = ("\n\ncrAIX se volvió a abrir" + (": su página se actualiza sola." if page_open else ".")
                if reopened else "\n\nNo se pudo volver a abrir crAIX: ábralo con su acceso directo." if closed else "")
        if error:
            messagebox.showerror("Error", error + back)
        elif failed:
            messagebox.showwarning("crAIX", "Algunos archivos están en uso por otro programa y no se cambiaron:\n"
                                   + "\n".join(f"  - {p.name}" for p, _ in failed[:12])
                                   + ("\n  ..." if len(failed) > 12 else "")
                                   + "\n\nLo demás ya quedó. Cierre el programa que los tenga abiertos "
                                     "(un reproductor, el Explorador con vista previa) o espere a que OneDrive "
                                     "termine de sincronizar, y vuelva a pulsar Restablecer." + back)
        else:
            messagebox.showinfo("crAIX", "Listo: la carpeta quedó como antes de «Identificar especies». Puede volver a empezar desde ahí." + back if species else
                                "Listo: la carpeta quedó como antes de procesarla "
                                "(solo las carpetas de cámara con sus videos e imágenes)." + back)
        preview()

    top = tk.Frame(root, padx=12, pady=10)
    top.pack(fill="x")
    tk.Button(top, text="Elegir carpeta madre...", command=choose).pack(side="left")
    folder_lbl = tk.Label(top, text="(ninguna)", anchor="w", fg="#555")
    folder_lbl.pack(side="left", padx=10, fill="x", expand=True)

    pick = tk.LabelFrame(root, text="¿Qué quiere restablecer?", padx=12, pady=6)
    pick.pack(fill="x", padx=12)
    for value, text in (("todo", "Todo el proceso: la carpeta queda como recién llegada de campo"),
                        ("especies", "Solo las especies: conserva la detección y su revisión, y repite desde «Identificar especies»")):
        tk.Radiobutton(pick, text=text, value=value, variable=what, command=preview, anchor="w").pack(fill="x")

    box = scrolledtext.ScrolledText(root, height=18, state="disabled", font=("Consolas", 10))

    run_btn = tk.Button(root, text="Restablecer", state="disabled", command=run,
                        bg="#2b7254", fg="white", padx=16, pady=6)
    run_btn.pack(side="bottom", pady=(0, 12))           # primero el boton: nunca queda fuera de la ventana
    box.pack(fill="both", expand=True, padx=12, pady=8)
    log("Elija la carpeta madre. Vera un resumen antes de cambiar cualquier archivo.")
    root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("carpeta", nargs="?", help="Carpeta madre (sin esto abre la ventana)")
    parser.add_argument("--solo-ver", action="store_true", help="Muestra lo que haria, sin mover nada")
    parser.add_argument("--especies", action="store_true", help="Solo las especies: conserva la deteccion y su revision")
    args = parser.parse_args()

    if not args.carpeta:
        run_gui()
        return
    plan = (build_species_plan if args.especies else build_plan)(Path(args.carpeta))
    print(plan.summary())
    if not args.solo_ver:
        port = craix_running()
        closed = page_open = False
        if port is not None:
            page_open = craix_page_open(port)
            problem = close_craix(port)
            if problem:
                print(f"crAIX está abierto y no se pudo reiniciar ({problem}).")
                return 1
            closed = True
        failed = (execute_species if args.especies else execute)(plan)
        if closed:
            print("crAIX se volvió a abrir." if reopen_craix(page_open)
                  else "No se pudo volver a abrir crAIX: ábralo con su acceso directo.")
        return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
