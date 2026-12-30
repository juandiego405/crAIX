"""Punto de entrada del ejecutable crAIX.exe (PyInstaller no admite el `python -m craix` con imports relativos)."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()          # necesario en Windows para ejecutables congelados
    if len(sys.argv) > 1 and sys.argv[1] == "--elegir-carpeta":
        # el servidor abre el selector de carpetas en un proceso aparte (ver craix/api/folder_picker.py)
        from craix.api.folder_picker import run_dialog_here
        run_dialog_here(sys.argv[2] if len(sys.argv) > 2 else "", sys.argv[3] if len(sys.argv) > 3 else "")
        sys.exit(0)
    from craix import splash
    if sys.argv[1:2] == [splash.FLAG]:        # la ventana de inicio es otro proceso de este mismo ejecutable
        splash.run()
        sys.exit(0)
    splash.start(sys.argv[1:])
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))
    from craix.__main__ import main
    main()
