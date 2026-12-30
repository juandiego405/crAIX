"""Mapa de las camaras como imagen, para los reportes. Fondo de los mismos mapas abiertos de Analitica; sin conexion, fondo neutro."""

from __future__ import annotations

import functools
import html
import io
import math
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFont

W, H, TILE, PAD = 1200, 680, 256, 130
GREEN, DARK, PAPER = (23, 89, 76), (13, 59, 51), (232, 240, 236)


def _xy(lat: float, lon: float, z: int) -> tuple[float, float]:
    n, s = TILE * 2 ** z, math.sin(math.radians(max(-85, min(85, lat))))
    return (lon + 180) / 360 * n, (.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n


def _font(size: int, bold: bool = False):
    for name in (("segoeuib.ttf", "arialbd.ttf") if bold else ("segoeui.ttf", "arial.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    from matplotlib import font_manager
    return ImageFont.truetype(font_manager.findfont("DejaVu Sans"), size)


@functools.lru_cache(400)
def _tile(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "crAIX/0.3"}), timeout=6) as r:
        return r.read()


def _background(base: dict, z: int, left: float, top: float) -> Image.Image | None:
    """Solo se pide el area que se ve. Si faltan teselas no se deja un mapa a medias."""
    zt = min(z, int(base.get("max_native_zoom") or base.get("max_zoom") or 17))
    k = 2 ** (z - zt)
    x0, y0, x1, y1 = (int(v // (TILE * k)) for v in (left, top, left + W, top + H))
    spots = [(x, y) for x in range(x0, x1 + 1) for y in range(max(0, y0), min(2 ** zt - 1, y1) + 1)]
    urls = [base["url"].replace("{z}", str(zt)).replace("{x}", str(x % 2 ** zt)).replace("{y}", str(y)).replace("{s}", "a") for x, y in spots]
    pool, end = ThreadPoolExecutor(2), time.monotonic() + 15       # dos a la vez: servicios abiertos
    try:
        jobs = [pool.submit(_tile, u) for u in urls]
        im = Image.new("RGB", ((x1 - x0 + 1) * TILE, (y1 - y0 + 1) * TILE), PAPER)
        for (x, y), j in zip(spots, jobs):
            im.paste(Image.open(io.BytesIO(j.result(timeout=max(.1, end - time.monotonic())))).convert("RGB"), ((x - x0) * TILE, (y - y0) * TILE))
    except Exception:                                        # noqa: BLE001 - sin internet o servicio caido: fondo neutro
        return None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    box = ((left - x0 * TILE * k) / k, (top - y0 * TILE * k) / k, (left - x0 * TILE * k + W) / k, (top - y0 * TILE * k + H) / k)
    return im.resize((W, H), Image.BICUBIC, box=box)


def draw(points: list[dict], bases: list[dict], want: str = "") -> tuple[bytes, str]:
    """points: camara, sitio, lat, lon, texto, valor. Devuelve el PNG y de donde sale el fondo."""
    z = next((z for z in range(18, 2, -1) if (p := [_xy(q["lat"], q["lon"], z) for q in points])
              and max(a for a, _ in p) - min(a for a, _ in p) <= W - 2 * PAD - 100 and max(b for _, b in p) - min(b for _, b in p) <= H - 2 * PAD), 3)
    z = min(z, 17 if len(points) > 1 else 14)
    pts = [_xy(q["lat"], q["lon"], z) for q in points]
    left = (max(a for a, _ in pts) + min(a for a, _ in pts)) / 2 - W / 2
    top = (max(b for _, b in pts) + min(b for _, b in pts)) / 2 - H / 2
    usable = [b for b in bases if b.get("tipo", "xyz") == "xyz"]
    # el satelital abierto tiene 10 m por punto: muy de cerca no muestra nada, y ahi sirve mas la cartografia
    order = sorted(usable, key=lambda b: (b["id"] != want, not b.get("propia"), z > int(b.get("max_native_zoom") or 99) + 1))
    im, source = None, ""
    if want != "ninguno":
        for b in order[:2]:
            if im := _background(b, z, left, top):
                source = html.unescape(re.sub(r"<[^>]+>", "", b.get("atribucion") or b["proveedor"]))
                break
    if im is None:
        im = Image.new("RGB", (W, H), PAPER)
        g = ImageDraw.Draw(im)
        for x in range(0, W, 100):
            g.line((x, 0, x, H), (214, 226, 220))
        for y in range(40, H, 100):
            g.line((0, y, W, y), (214, 226, 220))
    d, name, small = ImageDraw.Draw(im, "RGBA"), _font(21, True), _font(17)
    top_value = max([q.get("valor") or 0 for q in points] + [1])
    dots = [(x - left, y - top, 11 + 15 * ((q.get("valor") or 0) / top_value) ** .5) for (x, y), q in zip(pts, points)]
    taken = [(x - r, y - r, x + r, y + r) for x, y, r in dots]
    for x, y, r in dots:
        d.ellipse((x - r - 3, y - r - 3, x + r + 3, y + r + 3), (255, 255, 255, 255))
        d.ellipse((x - r, y - r, x + r, y + r), (*GREEN, 235))
    for (x, y, r), q in zip(dots, points):
        lines = [(q["camara"], name), *((t[:44], small) for t in (q.get("sitio"), q.get("texto")) if t)]
        wide, tall = max(d.textlength(t, font=f) for t, f in lines) + 18, 25 * len(lines) + 10
        spots = [(x + r + 8, y - tall / 2), (x - r - 8 - wide, y - tall / 2), (x - wide / 2, y - r - 8 - tall), (x - wide / 2, y + r + 8),
                 *((x + s * (r + 60) - (wide if s < 0 else 0), y + t * k - tall / 2) for k in (90, 150, 210) for s in (1, -1) for t in (1, -1))]

        def clash(s):
            a = (s[0], s[1], s[0] + wide, s[1] + tall)
            over = sum(max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1])) for b in taken)
            return over + 1e6 * (a[0] < 6 or a[1] < 6 or a[2] > W - 6 or a[3] > H - 46)
        sx, sy = min(spots, key=clash)
        taken.append((sx, sy, sx + wide, sy + tall))
        if spots.index((sx, sy)) > 3:
            d.line((x, y, sx + (0 if sx > x else wide), sy + tall / 2), (*DARK, 255), 2)
        d.rounded_rectangle((sx, sy, sx + wide, sy + tall), 7, (255, 255, 255, 238), (*GREEN, 255), 1)
        for k, (t, f) in enumerate(lines):
            d.text((sx + 9, sy + 4 + 25 * k), t, (*DARK, 255), f)
    lat = sum(q["lat"] for q in points) / len(points)
    per_px = 156543.03392 * math.cos(math.radians(lat)) / 2 ** z
    long = max((m for m in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 500000) if m / per_px <= 220), default=20)
    d.rounded_rectangle((14, H - 44, 14 + long / per_px + 100, H - 12), 6, (255, 255, 255, 225))
    d.line((24, H - 24, 24 + long / per_px, H - 24), (*DARK, 255), 4)
    d.text((32 + long / per_px, H - 41), f"{long // 1000} km" if long >= 1000 else f"{long} m", (*DARK, 255), small)
    d.rounded_rectangle((W - 50, 14, W - 14, 66), 6, (255, 255, 255, 225))
    d.polygon([(W - 32, 18), (W - 41, 40), (W - 23, 40)], (*DARK, 255))
    d.text((W - 39, 40), "N", (*DARK, 255), small)
    if source:
        tag = _font(13)
        long = d.textlength(source, font=tag)
        d.rectangle((W - long - 12, H - 22, W, H), (255, 255, 255, 215))
        d.text((W - long - 6, H - 20), source, (60, 70, 68, 255), tag)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=88)
    return out.getvalue(), source
