"""
Claves de API. Se guardan en el Administrador de credenciales de Windows (cifradas para el usuario de Windows), nunca en
archivos del proyecto, y ninguna ruta de la interfaz las devuelve.
"""

from __future__ import annotations

import os

ENV = {"claude": "ANTHROPIC_API_KEY"}


def _target(provider: str) -> str:
    return f"crAIX/{provider}"


def _win32():
    try:
        import pywintypes
        import win32cred
    except ImportError:
        return None, OSError
    return win32cred, pywintypes.error


def load(provider: str) -> str:
    """Clave guardada por la persona en crAIX; vacio si no hay."""
    cred, error = _win32()
    if cred is None:
        return ""
    try:
        blob = cred.CredRead(_target(provider), cred.CRED_TYPE_GENERIC)["CredentialBlob"]
    except error:
        return ""
    return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)


def save(provider: str, value: str) -> None:
    cred, _ = _win32()
    if cred is None:
        raise RuntimeError(f"En este equipo no hay un almacén de credenciales. Use la variable de entorno {ENV.get(provider, '')}.")
    cred.CredWrite({"Type": cred.CRED_TYPE_GENERIC, "TargetName": _target(provider), "UserName": "crAIX",
                    "CredentialBlob": value, "Persist": cred.CRED_PERSIST_LOCAL_MACHINE,
                    "Comment": "Clave de API del chat de crAIX"}, 0)


def delete(provider: str) -> None:
    cred, error = _win32()
    if cred is None:
        return
    try:
        cred.CredDelete(_target(provider), cred.CRED_TYPE_GENERIC, 0)
    except error:
        pass


def source(provider: str) -> str:
    """De donde sale la clave: guardada | entorno | '' (sin clave)."""
    if load(provider):
        return "guardada"
    return "entorno" if os.environ.get(ENV.get(provider, "")) else ""
