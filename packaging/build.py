"""
Ejecuta PyInstaller de forma robusta (lo llama empaquetar.bat).

- Corre en un hilo con una pila grande (hasta 192 MB): al analizar PyTorch, PyInstaller recorre miles de modulos de forma
  recursiva y en Windows puede agotar la pila de 1 MB del hilo principal. Cuando eso pasa, el proceso se
  cae sin mensaje y con un codigo de salida negativo que los .bat no detectan.
- Deja todo el registro en empaquetado.log (en la carpeta del proyecto).
- Solo responde "exito" si el ejecutable realmente quedo creado.

Uso: python packaging/build.py <carpeta_salida> <carpeta_trabajo>
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "empaquetado.log"


def main() -> int:
    dist = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist"
    work = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else ROOT / "build"

    handler = logging.FileHandler(LOG, mode="w", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s", "%H:%M:%S"))
    logging.getLogger().addHandler(handler)  # el logger "PyInstaller" propaga hacia la raiz

    sys.path.insert(0, str(ROOT / "src"))
    from craix import compilacion
    built = compilacion.collect(ROOT)            # antes de empezar: es el codigo que entra
    result: dict = {}

    def run() -> None:
        try:
            import PyInstaller.__main__
            PyInstaller.__main__.run([
                str(ROOT / "packaging" / "crAIX.spec"), "--noconfirm",
                "--distpath", str(dist), "--workpath", str(work), "--log-level", "WARN",
            ])
            result["ok"] = True
        except SystemExit as exc:
            result["ok"] = exc.code in (0, None)
        except BaseException:  # noqa: BLE001 - se registra cualquier fallo
            result["ok"] = False
            text = traceback.format_exc()
            print(text, file=sys.stderr)
            with open(LOG, "a", encoding="utf-8") as fh:
                fh.write("\n" + text)

    sys.setrecursionlimit(20000)
    # Windows acepta pilas por debajo de 256 MB (no igual): se prueba de mayor a menor.
    for mb in (192, 128, 64, 32):
        try:
            threading.stack_size(mb * 1024 * 1024)
            logging.getLogger("PyInstaller").warning("Pila del hilo de empaquetado: %d MB", mb)
            break
        except ValueError:
            continue
    worker = threading.Thread(target=run, name="pyinstaller")
    worker.start()
    worker.join()

    exe = dist / "crAIX" / ("crAIX.exe" if sys.platform.startswith("win") else "crAIX")
    if result.get("ok") and exe.exists():
        (exe.parent / compilacion.FILE).write_text(json.dumps(built, ensure_ascii=False, indent=1), encoding="utf-8")
        from importlib.metadata import distributions
        (exe.parent / "dependencias.txt").write_text("\n".join(sorted({f"{d.metadata['Name']}=={d.version}" for d in distributions()}, key=str.lower)), encoding="utf-8")
        print(f"[OK] Ejecutable creado: {exe} ({built['version']}, {built['codigo']})")
        return 0
    print(f"[ERROR] No se creo {exe}. Revise {LOG}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
