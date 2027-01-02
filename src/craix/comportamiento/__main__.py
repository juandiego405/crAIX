"""Deja listo el modelo local de comportamiento: python -m craix.comportamiento. Lo usa instalar.bat; si se corta, la proxima vez sigue donde iba."""

from __future__ import annotations

import sys
import time

from . import motor


def main(every: float = 1.0) -> int:
    if sys.platform != "win32":
        print("[AVISO] El modelo local de comportamiento solo funciona en Windows.")
        return 0
    files = motor.Files()
    if files.ready():
        print(f"[OK] Modelo de comportamiento listo ({motor.MODEL}).")
        return 0
    files.download()
    try:
        while files.busy():
            s = files.state()
            print(f"\r  {s['paso'] or 'Preparando'}: {s['avance'] * 100:.0f} % de {motor._gb(s['gb'])} GB   ", end="", flush=True)
            time.sleep(every)
    except KeyboardInterrupt:
        files.cancel()
        files._thread.join(40)
    print()
    if files.ready():
        print(f"[OK] Modelo de comportamiento listo ({motor.MODEL}).")
        return 0
    print(f"[AVISO] El modelo de comportamiento no quedó instalado. {files.state()['error']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
