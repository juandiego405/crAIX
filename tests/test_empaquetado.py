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
