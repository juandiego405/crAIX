"""
Georreferenciacion de estaciones.

Entradas aceptadas:
  * grados decimales con signo o hemisferio (4.6097 N / -74,0817 / 74.0817 O). La coma decimal se reconoce con un
    analizador explicito: en un par, la coma solo se toma como separador cuando va seguida de un espacio o de un
    signo y el numero no queda ambiguo; en caso de duda se pide escribir latitud y longitud por separado.
  * grados, minutos y segundos (4°36'35"N, 4 36 35 N) y grados con minutos decimales (4°36.58'N).
  * hemisferios N/S/E/W y O (oeste). Un signo que contradice el hemisferio es un error.
  * coordenadas proyectadas: UTM con zona, hemisferio y datum explicitos (WGS84), o cualquier EPSG que conozca
    PROJ, incluido MAGNA-SIRGAS / Origen Nacional (EPSG:9377). Detectar el formato de los numeros no equivale a
    conocer su sistema de referencia: sin EPSG o sin zona/hemisferio/datum la coordenada queda bloqueada.
Las transformaciones las hace PROJ (biblioteca pyproj) con orden de ejes x=este/longitud, y=norte/latitud
(always_xy). Todo se normaliza a latitud/longitud decimales WGS84 (EPSG:4326) y se guarda el original, el CRS de
origen y la transformacion aplicada. Una georreferencia faltante es null, nunca 0,0.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

COUNTRY_BOXES = {"CO": (-4.3, 13.6, -82.2, -66.8)}       # incluye San Andres y Providencia


class GeoError(ValueError):
    pass


_HEMI = {"N": 1, "S": -1, "E": 1, "W": -1, "O": -1}
_NUM = r"[+-]?\d+(?:[.,]\d+)?"


def _num(text: str) -> float:
    t = text.strip()
    if t.count(",") == 1 and "." not in t:
        t = t.replace(",", ".")
    elif "," in t:
        raise GeoError(f"Número ambiguo: «{text}». Use punto o coma decimal, no ambos ni separadores de miles.")
    return float(t)


def parse_one(text: str, axis: str) -> tuple[float, str]:
    """Una coordenada geografica. axis: 'lat' o 'lon'. Devuelve (grados decimales, formato)."""
    if text is None or str(text).strip() == "":
        raise GeoError("Coordenada vacía.")
    raw = str(text).strip().upper().replace("º", "°").replace("’", "'").replace("′", "'").replace("″", '"') \
        .replace("''", '"').replace("”", '"').replace("“", '"')
    hemis = re.findall(r"(?<![A-Z])([NSEWO])(?![A-Z])", raw)
    if len(hemis) > 1:
        raise GeoError(f"Más de un hemisferio en «{text}».")
    hemi = hemis[0] if hemis else None
    if hemi:
        if axis == "lat" and hemi not in "NS":
            raise GeoError(f"«{hemi}» no es un hemisferio de latitud.")
        if axis == "lon" and hemi not in "EWO":
            raise GeoError(f"«{hemi}» no es un hemisferio de longitud.")
    body = re.sub(r"(?<![A-Z])[NSEWO](?![A-Z])", " ", raw).strip()
    neg = body.startswith("-")
    body = body.lstrip("+-").strip()
    parts = [p for p in re.split(r"[°'\"\s:]+", body) if p]
    if not parts or len(parts) > 3:
        raise GeoError(f"Formato no reconocido: «{text}».")
    nums = [_num(p) for p in parts]
    if len(nums) == 1:
        value, fmt = nums[0], "DD"
    else:
        d = nums[0]
        if d != int(d):
            raise GeoError(f"Con minutos, los grados deben ser enteros: «{text}».")
        m = nums[1]
        s = nums[2] if len(nums) == 3 else 0.0
        if len(nums) == 3 and m != int(m):
            raise GeoError(f"Con segundos, los minutos deben ser enteros: «{text}».")
        if not (0 <= m < 60 and 0 <= s < 60):
            raise GeoError(f"Minutos y segundos deben estar entre 0 y 60: «{text}».")
        value = d + m / 60 + s / 3600
        fmt = "DMS" if len(nums) == 3 else "DDM"
    if hemi and neg and _HEMI[hemi] > 0:
        raise GeoError(f"El signo negativo contradice el hemisferio {hemi}: «{text}».")
    sign = -1 if (neg or (hemi and _HEMI[hemi] < 0)) else 1
    value *= sign
    lim = 90 if axis == "lat" else 180
    if not -lim <= value <= lim:
        raise GeoError(f"{'Latitud' if axis == 'lat' else 'Longitud'} fuera de rango: {value}.")
    return value, fmt


def split_pair(text: str) -> tuple[str, str]:
    t = str(text).strip()
    for sep in (";", "\t", "|"):
        if sep in t:
            a, b = t.split(sep, 1)
            return a, b
    m = re.match(r"^(.*?[NS])\s*,?\s*(.*[EWO])$", t.upper())
    if m:
        return m.group(1), m.group(2)
    if re.search(r",\s+|,(?=[+-])", t):
        parts = re.split(r",\s+|,(?=[+-])", t, maxsplit=1)
        if len(parts) == 2:
            return parts[0], parts[1]
    ws = t.split()
    if len(ws) == 2:
        return ws[0], ws[1]
    if t.count(",") == 1 and "." in t:
        return tuple(t.split(","))  # type: ignore[return-value]
    raise GeoError("No se pudo separar latitud y longitud sin ambigüedad: escríbalas en campos separados o "
                   "sepárelas con «;».")


def _pyproj():
    try:
        import pyproj
        return pyproj
    except ImportError:
        raise GeoError("Para coordenadas proyectadas (UTM, EPSG:9377...) falta la biblioteca pyproj. "
                       "Ejecute instalar.bat para agregarla.")


def from_projected(x, y, epsg: int | None = None, utm_zone: int | None = None, hemisphere: str | None = None,
                   datum: str | None = None) -> dict:
    pyproj = _pyproj()
    if epsg is None:
        if utm_zone is None or not hemisphere or not datum:
            raise GeoError("UTM ambiguo: indique zona, hemisferio (N/S) y datum, o el código EPSG.")
        if str(datum).upper().replace("-", "").replace(" ", "") not in ("WGS84",):
            raise GeoError("Para UTM con un datum distinto de WGS84 indique el código EPSG exacto.")
        if not 1 <= int(utm_zone) <= 60:
            raise GeoError("Zona UTM fuera de rango (1-60).")
        epsg = (32600 if str(hemisphere).upper().startswith("N") else 32700) + int(utm_zone)
    try:
        src = pyproj.CRS.from_epsg(int(epsg))
    except Exception:
        raise GeoError(f"EPSG:{epsg} no está en la base de datos de PROJ.")
    xv, yv = _num(str(x)), _num(str(y))
    tr = pyproj.Transformer.from_crs(src, pyproj.CRS.from_epsg(4326), always_xy=True)
    lon, lat = tr.transform(xv, yv)
    if not (math.isfinite(lat) and math.isfinite(lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise GeoError("La transformación no dio una coordenada válida: revise el EPSG y el orden este/norte.")
    return {"lat": round(lat, 7), "lon": round(lon, 7), "crs": f"EPSG:{epsg}", "crs_nombre": src.name,
            "transformacion": f"PROJ {pyproj.proj_version_str} (pyproj {pyproj.__version__}): {tr.description}",
            "formato": "proyectada"}


def to_projected(lat: float, lon: float, epsg: int) -> tuple[float, float]:
    """WGS84 -> Este/Norte en el sistema pedido (para prellenar plantillas con lo que ya se conoce)."""
    pyproj = _pyproj()
    tr = pyproj.Transformer.from_crs(pyproj.CRS.from_epsg(4326), pyproj.CRS.from_epsg(int(epsg)), always_xy=True)
    x, y = tr.transform(float(lon), float(lat))
    return round(x, 2), round(y, 2)


def from_geographic(lat_text, lon_text, epsg: int | None = 4326) -> dict:
    lat, f1 = parse_one(lat_text, "lat")
    lon, f2 = parse_one(lon_text, "lon")
    out = {"lat": round(lat, 7), "lon": round(lon, 7), "formato": f1 if f1 == f2 else f"{f1}/{f2}",
           "crs": f"EPSG:{epsg or 4326}", "transformacion": "ninguna (ya en WGS84)"}
    if epsg and int(epsg) != 4326:
        pyproj = _pyproj()
        tr = pyproj.Transformer.from_crs(pyproj.CRS.from_epsg(int(epsg)), pyproj.CRS.from_epsg(4326), always_xy=True)
        lo, la = tr.transform(lon, lat)
        out.update({"lat": round(la, 7), "lon": round(lo, 7),
                    "transformacion": f"PROJ {pyproj.proj_version_str}: {tr.description}"})
    return out


def check(lat, lon, country: str = "CO") -> list[str]:
    warns = []
    if lat is None or lon is None:
        return ["Sin coordenada."]
    if abs(lat) < 1e-9 and abs(lon) < 1e-9:
        raise GeoError("0,0 no es una ubicación válida (la georreferencia faltante debe quedar vacía).")
    box = COUNTRY_BOXES.get(country)
    if box and not (box[0] <= lat <= box[1] and box[2] <= lon <= box[3]):
        warns.append(f"La coordenada queda fuera de {country}: revise el signo de la longitud (oeste es negativo) "
                     "y el orden latitud/longitud.")
    return warns


def distance_m(a: tuple, b: tuple) -> float:
    r = 6371008.8
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dphi, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def make_record(station_id: str, coord: dict, original: str, source: str, uncertainty_m=None, verifier: str = "",
                valid_from=None, valid_to=None, state: str = "confirmada") -> dict:
    from .store import new_id
    return {"id": new_id("GEO"), "estacion_id": station_id, "lat": coord.get("lat"), "lon": coord.get("lon"),
            "original": original, "formato": coord.get("formato", ""), "crs": coord.get("crs", "EPSG:4326"),
            "transformacion": coord.get("transformacion", ""), "fuente": source,
            "incertidumbre_m": uncertainty_m, "verificador": verifier,
            "fecha": dt.datetime.now().isoformat(timespec="seconds"),
            "vigente_desde": valid_from, "vigente_hasta": valid_to, "estado": state}


def add_to_project(project: dict, rec: dict) -> dict:
    """Agrega una georreferencia sin sobrescribir. Si choca con otra confirmada vigente de la misma estacion
    (mas lejos que la incertidumbre declarada), queda en «conflicto» para que una persona la resuelva."""
    for g in project["georreferencias"]:
        if g["estacion_id"] != rec["estacion_id"] or g.get("estado") != "confirmada" or g.get("vigente_hasta"):
            continue
        if rec.get("vigente_desde") and g.get("vigente_desde") and rec["vigente_desde"] != g["vigente_desde"]:
            continue
        d = distance_m((g["lat"], g["lon"]), (rec["lat"], rec["lon"]))
        tol = max(float(g.get("incertidumbre_m") or 0), float(rec.get("incertidumbre_m") or 0), 30.0)
        if d > tol and rec["estado"] == "confirmada":
            rec["estado"] = "conflicto"
            rec["conflicto_con"] = g["id"]
            rec["distancia_m"] = round(d, 1)
    project["georreferencias"].append(rec)
    return rec


# ----------------------------------------------------------------------------------- importacion de archivos
def read_points(path: Path, name: str = "") -> list[dict]:
    """Puntos con nombre desde GPX, KML, GeoJSON o tabla CSV (estacion;lat;lon o estacion;x;y;epsg)."""
    path = Path(path)
    ext = (Path(name).suffix or path.suffix).lower()
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    pts = []
    if ext == ".gpx":
        root = ET.fromstring(text)
        for el in root.iter():
            if el.tag.split("}")[-1] in ("wpt", "trkpt", "rtept") and el.get("lat") and el.get("lon"):
                nm = next((c.text for c in el if c.tag.split("}")[-1] == "name"), "") or ""
                pts.append({"nombre": nm.strip(), "lat": el.get("lat"), "lon": el.get("lon"), "crs": "EPSG:4326"})
    elif ext == ".kml":
        root = ET.fromstring(text)
        for pm in root.iter():
            if pm.tag.split("}")[-1] != "Placemark":
                continue
            nm = next((c.text for c in pm.iter() if c.tag.split("}")[-1] == "name"), "") or ""
            co = next((c.text for c in pm.iter() if c.tag.split("}")[-1] == "coordinates"), None)
            if co:
                first = co.strip().split()[0].split(",")       # KML: lon,lat[,alt]
                pts.append({"nombre": nm.strip(), "lon": first[0], "lat": first[1], "crs": "EPSG:4326"})
    elif ext in (".geojson", ".json"):
        data = json.loads(text)
        feats = data.get("features") if data.get("type") == "FeatureCollection" else [data]
        crs = ((data.get("crs") or {}).get("properties") or {}).get("name", "")
        if crs and "4326" not in crs and "CRS84" not in crs:
            raise GeoError(f"El GeoJSON declara {crs}; RFC 7946 exige WGS84 (lon, lat). Convierta antes.")
        for f in feats or []:
            g = (f or {}).get("geometry") or {}
            if g.get("type") == "Point":
                lon, lat = g["coordinates"][:2]                 # GeoJSON: [longitud, latitud]
                props = f.get("properties") or {}
                nm = props.get("name") or props.get("nombre") or props.get("estacion") or ""
                pts.append({"nombre": str(nm), "lat": str(lat), "lon": str(lon), "crs": "EPSG:4326"})
    else:
        from ..storage.tables import read_csv
        cols, rows = read_csv(path)
        low = [c.strip().lower() for c in cols]

        def col(*names):
            return next((low.index(n) for n in names if n in low), None)
        ci = col("estacion", "estación", "station", "nombre", "name")
        cc = col("camara", "cámara", "camera", "equipo")
        cu = col("incertidumbre_m", "incertidumbre", "uncertainty", "coordinateuncertaintyinmeters")
        la, lo = col("lat", "latitud", "latitude", "decimallatitude"), col("lon", "longitud", "longitude", "decimallongitude")
        x, y, ep = col("x", "este", "easting"), col("y", "norte", "northing"), col("epsg", "crs")
        zone, hemi, datum = col("zona", "zone"), col("hemisferio", "hemisphere"), col("datum")
        for r in rows:
            get = (lambda i: r[i].strip() if i is not None and i < len(r) else "")
            p = {"nombre": get(ci), "camara": get(cc), "incertidumbre_m": get(cu).replace(",", ".")}
            if not p["nombre"] and not p["camara"]:
                continue
            if la is not None and lo is not None and get(la):
                p.update({"lat": get(la), "lon": get(lo), "crs": f"EPSG:{get(ep) or 4326}".replace("EPSG:EPSG:", "EPSG:")})
            else:
                p.update({"x": get(x), "y": get(y), "epsg": get(ep).upper().replace("EPSG:", ""), "zona": get(zone),
                          "hemisferio": get(hemi), "datum": get(datum)})
            pts.append(p)
    return pts


def resolve_point(p: dict) -> dict:
    """Convierte un punto leido a WGS84 o devuelve el error/ambiguedad."""
    try:
        if p.get("lat") not in (None, ""):
            epsg = int(str(p.get("crs", "EPSG:4326")).split(":")[-1] or 4326)
            c = from_geographic(p["lat"], p["lon"], epsg)
        else:
            c = from_projected(p.get("x"), p.get("y"), epsg=int(p["epsg"]) if p.get("epsg") else None,
                               utm_zone=int(p["zona"]) if p.get("zona") else None, hemisphere=p.get("hemisferio"),
                               datum=p.get("datum"))
        c["avisos"] = check(c["lat"], c["lon"])
        return {"ok": True, **c}
    except (GeoError, ValueError, KeyError) as exc:
        msg = str(exc)
        if "fuera de rango" in msg and p.get("lat") not in (None, "") and \
                not any(ch in f"{p.get('lat')}{p.get('lon')}" for ch in ".,°'\""):
            # 7.6015 escrito en un Excel con coma decimal se convierte en 76015: se perdio el separador
            msg += " Parece que Excel quitó el separador decimal: escriba la coordenada con coma (7,6015)."
        return {"ok": False, "error": msg}


# ----------------------------------------------------------------------------------- metadatos del archivo
def _ratio(v) -> float:
    try:
        return float(v)
    except TypeError:
        return v[0] / v[1]


def make_model(path: Path) -> dict:
    """Marca y modelo de la camara segun el EXIF de la foto (p. ej. BUSHNELL · 87C)."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            ex = im.getexif()
        mk, md = str(ex.get(0x010F) or "").strip(" \x00"), str(ex.get(0x0110) or "").strip(" \x00")
        return {"marca": mk, "modelo": md} if mk or md else {}
    except Exception:
        return {}


def gps_from_media(path: Path) -> dict | None:
    """GPS confiable de los metadatos: EXIF (imagenes) o ubicacion ISO 6709 de QuickTime (videos)."""
    path = Path(path)
    if path.suffix.lower() in (".jpg", ".jpeg", ".png"):
        try:
            from PIL import Image
            with Image.open(path) as im:
                gps = im.getexif().get_ifd(0x8825)
            if gps and 2 in gps and 4 in gps:
                def dms(v):
                    return _ratio(v[0]) + _ratio(v[1]) / 60 + _ratio(v[2]) / 3600
                lat = dms(gps[2]) * (-1 if gps.get(1) == "S" else 1)
                lon = dms(gps[4]) * (-1 if gps.get(3) == "W" else 1)
                if not (lat == 0 and lon == 0):
                    return {"lat": round(lat, 7), "lon": round(lon, 7), "fuente": "exif", "crs": "EPSG:4326"}
        except Exception:
            return None
        return None
    try:
        from pymediainfo import MediaInfo
        for tr in MediaInfo.parse(str(path)).tracks:
            if tr.track_type != "General":
                continue
            data = tr.to_data()
            for k, v in data.items():
                if ("xyz" in k or "location" in k) and isinstance(v, str):
                    m = re.match(r"^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", v.strip())
                    if m:
                        lat, lon = float(m.group(1)), float(m.group(2))
                        if not (lat == 0 and lon == 0):
                            return {"lat": lat, "lon": lon, "fuente": "quicktime_iso6709", "crs": "EPSG:4326"}
    except Exception:
        return None
    return None
