"""Fechas y zonas horarias de la Analitica. La zona es la del despliegue/proyecto, nunca la del computador."""

from __future__ import annotations

import datetime as dt

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover
    ZoneInfo = None
    ZoneInfoNotFoundError = Exception

_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d",
            "%Y:%m:%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y")


def parse_local(value) -> dt.datetime | None:
    """Fecha y hora sin zona (tal cual la escribio la camara o la persona). Acepta ISO con zona: la descarta
    solo si no hay forma de conservarla (se usa parse_aware para eso)."""
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.replace(tzinfo=None)
    text = str(value).strip().replace("Z", "")
    try:
        d = dt.datetime.fromisoformat(text)
        return d.replace(tzinfo=None)
    except ValueError:
        pass
    for fmt in _FORMATS:
        try:
            return dt.datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return None


def valid_tz(name: str | None) -> bool:
    if not name or ZoneInfo is None:
        return False
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return False


def localize(naive: dt.datetime | None, tz: str | None) -> dt.datetime | None:
    """Une una hora de camara con la zona del despliegue. Sin zona configurada devuelve None (no se adivina)."""
    if naive is None or not valid_tz(tz):
        return None
    return naive.replace(tzinfo=ZoneInfo(tz))


def iso(d: dt.datetime | None) -> str:
    return d.isoformat(timespec="seconds") if d else ""
