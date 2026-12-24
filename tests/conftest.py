"""Configuración común de las pruebas."""

import pytest


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path_factory, monkeypatch):
    """Las listas del equipo y el registro de campañas se escriben en config/ de crAIX: en las pruebas van a una
    carpeta temporal, para no tocar la configuración real de quien las ejecuta."""
    from craix.ecology.service import EcologyService
    cfg = tmp_path_factory.mktemp("config")
    monkeypatch.setattr(EcologyService, "config_dir", staticmethod(lambda: cfg))
    yield
