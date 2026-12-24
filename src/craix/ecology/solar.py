"""
Altura del sol para clasificar la actividad en diurna, crepuscular o nocturna.

Algoritmo: ecuaciones de la NOAA Global Monitoring Laboratory (Solar Calculator, basadas en Meeus, «Astronomical
Algorithms»): declinacion y ecuacion del tiempo a partir del siglo juliano. Precision de unos minutos, suficiente
para separar fases del dia. Requiere la hora con zona horaria y las coordenadas de la estacion; sin ellas no se
calcula la fase solar.

Limites (explicitos y configurables en politicas.actividad.crepusculo_grados):
  diurno       altura del sol > -0,833 grados (orto/ocaso estandar, incluye refraccion)
  crepuscular  entre el limite crepuscular (por defecto -6 grados, crepusculo civil) y -0,833 grados
  nocturno     altura < limite crepuscular
"""

from __future__ import annotations

import datetime as dt
import math

SUNRISE_DEG = -0.833


def elevation(when: dt.datetime, lat: float, lon: float) -> float:
    if when.tzinfo is None:
        raise ValueError("La hora necesita zona horaria para calcular la altura del sol.")
    u = when.astimezone(dt.timezone.utc)
    jd = (u - dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc)).total_seconds() / 86400 + 2451545.0
    t = (jd - 2451545.0) / 36525
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    c = (math.sin(mr) * (1.914602 - t * (0.004817 + 0.000014 * t)) + math.sin(2 * mr) * (0.019993 - 0.000101 * t)
         + math.sin(3 * mr) * 0.000289)
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(app_long))))
    y = math.tan(math.radians(eps / 2)) ** 2
    l0r = math.radians(l0)
    eq_time = 4 * math.degrees(y * math.sin(2 * l0r) - 2 * e * math.sin(mr) + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
                               - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * mr))
    minutes = u.hour * 60 + u.minute + u.second / 60
    true_solar = (minutes + eq_time + 4 * lon) % 1440
    hour_angle = true_solar / 4 - 180 if true_solar / 4 >= 0 else true_solar / 4 + 180
    zen = math.degrees(math.acos(max(-1.0, min(1.0, math.sin(math.radians(lat)) * math.sin(math.radians(decl)) +
                                                  math.cos(math.radians(lat)) * math.cos(math.radians(decl)) *
                                                  math.cos(math.radians(hour_angle))))))
    return 90 - zen


def phase(when: dt.datetime, lat: float, lon: float, twilight_deg: float = -6.0) -> str:
    h = elevation(when, lat, lon)
    if h > SUNRISE_DEG:
        return "diurno"
    if h >= twilight_deg:
        return "crepuscular"
    return "nocturno"


def phase_by_declared_bands(hour: float, bands: dict) -> str:
    """Aproximacion por franjas horarias declaradas (cuando no hay coordenadas). Se rotula como aproximada."""
    for a, b in bands.get("crepuscular", []):
        if a <= hour < b:
            return "crepuscular"
    d = bands.get("diurno", [6, 18])
    return "diurno" if d[0] <= hour < d[1] else "nocturno"
