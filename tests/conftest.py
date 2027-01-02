"""Configuración común de las pruebas."""

import shutil
from pathlib import Path

import pytest

from craix import idioma

idioma._file = lambda: Path(__file__).with_name("sin_idioma.json")      # en español desde que se cargan las pruebas, no el de este equipo


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path_factory, monkeypatch):
    """Las listas del equipo y el registro de campañas se escriben en config/ de crAIX: en las pruebas van a una
    carpeta temporal, para no tocar la configuración real de quien las ejecuta."""
    from craix.ecology.service import EcologyService
    cfg = tmp_path_factory.mktemp("config")
    shutil.copy(Path(__file__).resolve().parents[1] / "config" / "rasgos_confusos.yaml", cfg)
    monkeypatch.setattr(EcologyService, "config_dir", staticmethod(lambda: cfg))
    from craix.pipeline import stage3
    real = stage3.load_custom_species
    monkeypatch.setattr(stage3, "load_custom_species", lambda tax, path: real(tax, cfg / "especies_agregadas.csv"))     # ni el diccionario
    from craix.chat import claude_cli, consumo, history
    monkeypatch.setattr(consumo, "FILE", cfg / "consumo.json")      # ni la cuenta de tokens
    monkeypatch.setattr(history, "ROOT", cfg / "chats")             # nunca el historial real
    monkeypatch.setattr(claude_cli, "executable", lambda: None)     # ni el Claude Code de quien ejecuta las pruebas
    claude_cli._cache.clear()
    from craix.chat import chatgpt, claude_app
    monkeypatch.setattr(chatgpt, "FILE", cfg / "chatgpt.dat")       # ni la sesion real de ChatGPT
    monkeypatch.setattr(chatgpt, "ACCOUNT", chatgpt.Account())
    monkeypatch.setattr(claude_app, "_start", lambda target: None)
    monkeypatch.setattr(claude_app, "_reveal", lambda path: None)
    monkeypatch.setattr(claude_app, "connected", lambda: False)
    from craix import idioma
    monkeypatch.setattr(idioma, "_file", lambda: cfg / "idioma.json")      # ni el idioma de este equipo
    from craix import estilo, organizacion
    monkeypatch.setattr(organizacion, "resolve", lambda p: cfg / p)      # ni su logo ni su plantilla
    monkeypatch.setattr(estilo, "resolve", lambda p: cfg / p)
    from craix.chat import conexiones
    monkeypatch.setattr(conexiones, "claude_dirs", lambda: [])      # ni la configuracion de Claude o ChatGPT de quien ejecuta las pruebas
    monkeypatch.setattr(conexiones, "codex_dir", lambda: cfg / "codex")
    from craix.lector import memoria
    monkeypatch.setattr(memoria, "ROOT", cfg / "lector")            # ni la memoria del lector
    monkeypatch.setattr(memoria, "SYNC_S", 9999)                    # sin copias tardias: las pruebas la llaman ellas mismas
    from craix.comportamiento import motor, servicio
    monkeypatch.setattr(motor, "ROOT", cfg / "motor")               # ni el modelo descargado, ni el ritmo de este equipo
    monkeypatch.setattr(servicio, "_config_dir", lambda: cfg)
    from craix.api import folder_picker
    monkeypatch.setattr(folder_picker, "_STATE_FILE", cfg / "estado.json")     # ni la ultima carpeta que la persona abrio
    from craix.storage import detections_json, escritor
    monkeypatch.setattr(escritor, "FILE", cfg.parent / "edicion.lock")          # ni el bloqueo de las campañas de este equipo
    monkeypatch.setattr(detections_json, "MIRROR_S", 0)            # la copia en JSON, al instante: las pruebas la leen
    yield
