"""El ejecutable (PyInstaller) lleva todo lo que crAIX necesita en otro PC."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = (ROOT / "packaging" / "crAIX.spec").read_text(encoding="utf-8")
BAT = (ROOT / "empaquetar.bat").read_text(encoding="utf-8", errors="replace")


def test_every_data_file_of_the_package_goes_into_the_exe():
    # Cada archivo que no es .py dentro de src/craix (interfaz, municipios, paises...) debe estar en `datas`.
    base = ROOT / "src" / "craix"
    missing = []
    for f in base.rglob("*"):
        if not f.is_file() or f.suffix in (".py", ".pyc") or "__pycache__" in f.parts:
            continue
        parts = f.relative_to(base).parts
        prefixes = [" / ".join(f'"{p}"' for p in parts[:i]) for i in range(1, len(parts) + 1)]
        if not any(f'SRC / "craix" / {pre})' in SPEC for pre in prefixes):
            missing.append("/".join(parts))
    assert not missing, f"archivos que no entrarian al .exe: {sorted(set(missing))[:10]}"


def test_folder_picker_and_optional_libraries_are_bundled():
    for mod in ("tkinter", "tkinter.filedialog", "tzdata", "pyproj", "openpyxl", "imageio_ffmpeg"):
        assert f'"{mod}"' in SPEC, f"falta {mod} en hiddenimports"


def test_packaged_speciesnet_is_the_one_in_settings():
    version = re.search(r'set "SPECIESNET=([^"]+)"', BAT).group(1)
    settings = (ROOT / "config" / "settings.yaml").read_text(encoding="utf-8")
    assert f"models/speciesnet/{version}" in settings
    assert (ROOT / "models" / "speciesnet" / version / "info.json").exists()


def test_campaign_registry_of_this_pc_is_not_shipped():
    assert "campanas.json\"" not in BAT and "campanas.json " not in BAT.split("for %%F in")[1].split(")")[0]


def test_mcp_server_is_bundled_and_agent_permissions_are_not():
    assert "launcher_mcp.py" in SPEC and '"crAIX-MCP"' in SPEC and "exe_mcp," in SPEC
    assert (ROOT / "packaging" / "launcher_mcp.py").exists()
    assert "agente_carpetas" not in BAT          # carpetas autorizadas en ESTE equipo


def test_chat_libraries_are_bundled():
    assert 'collect_submodules("anthropic")' in SPEC and '"win32cred"' in SPEC and '"win32crypt"' in SPEC and '"jwt"' in SPEC
    assert 'collect_submodules("websockets")' in SPEC and 'for package in ("winpty",' in SPEC
    assert 'copy_metadata("anthropic")' in SPEC and 'copy_metadata("mcp") +' in SPEC


def test_packaging_never_deletes_the_project(tmp_path):
    import os
    import shutil
    import subprocess
    import pytest
    if os.name != "nt":
        pytest.skip("solo Windows")
    keep = tmp_path / "crAIX" / "src" / "craix" / "x.py"                 # la «salida» es la carpeta del proyecto
    keep.parent.mkdir(parents=True)
    keep.write_text("codigo")
    shutil.copy(ROOT / "empaquetar.bat", tmp_path / "crAIX")
    r = subprocess.run(["cmd", "/c", str(tmp_path / "crAIX" / "empaquetar.bat")], env={**os.environ, "CRAIX_DIST": str(tmp_path)},
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    assert r.returncode == 1 and "No se borra nada" in r.stdout and keep.exists()
    assert BAT.index("No se borra nada") < BAT.index("rmdir") and "defined DIST" not in BAT
    # la entrega anterior solo se quita cuando la nueva ya paso la verificacion
    assert BAT.index("no paso la verificacion") < BAT.index('rmdir /s /q "%DIST%\\crAIX"') and 'rmdir /s /q "%DIST%"' not in BAT


def test_the_version_is_the_same_everywhere():
    import craix
    for f in ("pyproject.toml", "packaging/crAIX_setup.iss", "packaging/LEEME.txt", "README.md"):
        assert craix.__version__ in (ROOT / f).read_text(encoding="utf-8", errors="replace"), f


def test_the_delivery_brings_every_model():
    """Quien la recibe abre y usa: nada que descargar aparte."""
    assert 'if not "%CRAIX_LIGERO%"=="1"' in BAT and "for %%M in (comportamiento whisper)" in BAT and "CRAIX_COMPLETO" not in BAT
    assert BAT.index("Falta el modelo de comportamiento") < BAT.index("rmdir") and "Falta el modelo de dictado" in BAT
