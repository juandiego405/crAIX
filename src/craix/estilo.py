"""
Como se ven los informes de la organizacion: su logo, sus colores y un estilo (con su marca o cientifico). crAIX solo firma al pie.

Los colores salen del logo; una persona los puede cambiar. Del principal y el acento sale toda la gama: cada tono de la plantilla original
conserva su claridad y toma el matiz de la organizacion, y lo que lleva letra blanca encima se oscurece hasta que se lea.
"""

from __future__ import annotations

import base64
import contextvars
import functools
import html
import json
import re

import cv2
import numpy as np
from PIL import Image

from . import idioma, organizacion
from .paths import resolve

STYLES = ("corporativa", "cientifica")
DEFAULT = {"estilo": "corporativa", "principal": "", "acento": "", "lema": "", "pie": ""}     # color vacio: el del logo
OWN = {"DARK": "#0D3B33", "MID": "#17594C", "LIGHT": "#2BB184", "TRACK": "#D5E0DB", "INK": "#16332D", "MUTED": "#5B6F69", "END": "#2BB184"}
# Los demas tonos verdes que usa plantilla.py: se recolorean en el texto ya escrito.
TINTS = ("#a9d8c8 #eef4f1 #b9cbc4 #d3e2dc #c3d2cc #f3f8f5 #72857e #eff5f2 #9fc2b5 #10221e #e3ebe7 #dbe5e1 #eaf3ef #fbfdfc #c9d8d2").split()
SOBER = ("#1F3A5F", "#5B7C99")                               # cientifica sin color elegido: azul pizarra
_now: contextvars.ContextVar[dict | None] = contextvars.ContextVar("craix_estilo", default=None)


class StyleError(ValueError):
    """Mensaje listo para mostrar a la persona."""


# ------------------------------------------------------------------ color
def _rgb(c: str) -> np.ndarray:
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)]) / 255


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(float(v) * 255):02X}" for v in np.clip(rgb, 0, 1))


def _lin(v):
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _lch(c: str) -> tuple[float, float, float]:
    """OKLCH: claridad, intensidad y matiz como los ve el ojo."""
    r, g, b = _lin(_rgb(c))
    lms = np.cbrt(np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566], [.0883024619, .2817188376, .6299787005]]) @ [r, g, b])
    L, a, b = np.array([[.2104542553, .793617785, -.0040720468], [1.9779984951, -2.428592205, .4505937099], [.0259040371, .7827717662, -.808675766]]) @ lms
    return float(L), float(np.hypot(a, b)), float(np.arctan2(b, a))


def _from(L: float, C: float, h: float) -> str:
    for _ in range(40):                                      # si ese tono no existe en pantalla, baja la intensidad
        a, b = C * np.cos(h), C * np.sin(h)
        lms = (np.array([[1, .3963377774, .2158037573], [1, -.1055613458, -.0638541728], [1, -.0894841775, -1.291485548]]) @ [L, a, b]) ** 3
        v = np.array([[4.0767416621, -3.3077115913, .2309699292], [-1.2684380046, 2.6097574011, -.3413193965], [-.0041960863, -.7034186147, 1.707614701]]) @ lms
        if v.min() > -.002 and v.max() < 1.002:
            break
        C *= .9
    v = np.clip(v, 0, 1)
    return _hex(np.where(v <= .0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - .055))


def contrast(c: str, other: str = "#FFFFFF") -> float:
    a, b = (float(_lin(_rgb(x)) @ [.2126, .7152, .0722]) + .05 for x in (c, other))
    return max(a, b) / min(a, b)


def _darker(c: str, need: float) -> str:
    L, C, h = _lch(c)
    while contrast(c) < need and L > .05:
        L -= .01
        c = _from(L, C, h)
    return c


def _end(main: str, accent: str) -> str:
    """Donde termina el degradado de las barras: de un azul a un naranja pasaria por un color sucio, asi que se queda en su matiz."""
    (L, C, h), (_, Ca, ha) = _lch(main), _lch(accent)
    return accent if Ca > .04 and abs(np.angle(np.exp(1j * (h - ha)))) < .6 else _from(min(.75, L + .22), C, h)


def palette(main: str, accent: str) -> dict:
    """Toda la gama a partir de dos colores. Con los de crAIX devuelve exactamente los de siempre."""
    if (main, accent) == (OWN["DARK"], OWN["LIGHT"]):
        return {**OWN, "map": {}}
    _, C, h = _lch(main)
    k = min(1.5, C / .05)                                    # un logo gris da una gama gris
    tone = lambda c: (lambda q: _from(q[0], q[1] * k, h))(_lch(c))                                                         # noqa: E731
    out = {"DARK": _darker(main, 5.5), "MID": _darker(main, 5.5), "LIGHT": accent, "END": _end(main, accent), **{n: tone(OWN[n]) for n in ("TRACK", "INK", "MUTED")}}
    return {**out, "map": {c.lower(): tone(c) for c in TINTS} | {OWN[n].lower(): out[n] for n in OWN if n != "END"}}


@functools.lru_cache(4)
def _logo_colors(v: int, own: bool) -> tuple[str, ...]:
    """Los colores del logo, del mas presente al menos; los grises solo si no hay otros."""
    with Image.open(_logo_file()) as f:
        img = f.convert("RGBA")                              # con su fondo: si es de color, tambien es de la marca
    img.thumbnail((240, 240))
    a = np.asarray(img, dtype=np.float32)
    seen = a[a[..., 3] > 200][:, :3]
    spread = seen.max(1) - seen.min(1) if len(seen) else np.array([])
    lively = seen[(spread > 45) & (seen.max(1) > 50)] if len(seen) else seen
    if len(lively) < max(20, .02 * len(seen)):
        return ()
    kinds, at, n = np.unique(lively // 32, axis=0, return_inverse=True, return_counts=True)
    at, out = at.reshape(-1), []
    for k in np.argsort(-n):
        c = _hex(np.median(lively[at == k], axis=0) / 255)
        L, C, h = _lch(c)
        near = [x for x in out if abs(np.angle(np.exp(1j * (h - x[1])))) < .45 and abs(L - x[2]) < .22]
        if C > .05 and not near and n[k] >= .015 * len(lively):
            out.append((c, h, L))
    return tuple(x[0] for x in out[:5])


def _logo_file():
    o = organizacion.current()
    return organizacion._path("original.png") if o.get("propio") else _static() / "mineros_logo.png"


def _static():
    from pathlib import Path
    return Path(__file__).resolve().parent / "api" / "static"


def logo_colors() -> list[str]:
    o = organizacion.current()
    try:
        return list(_logo_colors(o["v"], o["propio"]))
    except (OSError, ValueError, KeyError):
        return []


def automatic(style: str, own: bool, colors: list[str]) -> tuple[str, str]:
    """(principal, acento) sin que nadie elija: el color mas presente del logo y el que mas se le aparta."""
    if not own:                                              # el logo que trae crAIX va con su plantilla de siempre
        return (OWN["DARK"], OWN["LIGHT"]) if style == "corporativa" else SOBER
    if not colors:
        return SOBER
    main = colors[0]
    rest = [c for c in colors[1:] if abs(np.angle(np.exp(1j * (_lch(c)[2] - _lch(main)[2])))) > .5]
    if rest:
        return main, rest[0]
    L, C, h = _lch(main)
    return main, _from(min(.78, L + .18) if L < .6 else L - .18, C, h)


# ------------------------------------------------------------------ lo elegido
def _file():
    return resolve("config/organizacion") / "informe.json"


def saved() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return check({k: d.get(k, v) for k, v in DEFAULT.items()})
    except (OSError, ValueError, AttributeError, TypeError):
        return dict(DEFAULT)


def check(d: dict) -> dict:
    out = {**DEFAULT, **{k: " ".join(str(v or "").split()) for k, v in d.items() if k in DEFAULT}}
    if out["estilo"] not in STYLES:
        raise StyleError(f"El estilo es: {' o '.join(STYLES)}.")
    for k in ("principal", "acento"):
        c = out[k].upper()
        if c and not c.startswith("#"):
            c = "#" + c
        if re.fullmatch(r"#[0-9A-F]{3}", c):
            c = "#" + "".join(x * 2 for x in c[1:])
        if c and not re.fullmatch(r"#[0-9A-F]{6}", c):
            raise StyleError(f"«{out[k]}» no es un color. Use un código como #1F6F5C.")
        out[k] = c
    out["lema"], out["pie"] = out["lema"][:90], out["pie"][:160]
    return out


def save(d: dict) -> dict:
    """Cambia solo lo que llega. Un color vacio vuelve al del logo."""
    d = check({**saved(), **{k: v for k, v in d.items() if v is not None}})
    organizacion._write("informe.json", json.dumps(d, ensure_ascii=False).encode("utf-8"))
    return d


def resolved(d: dict | None = None) -> dict:
    """Lo elegido con sus colores ya decididos."""
    d = check({**saved(), **(d or {})})
    colors = logo_colors()
    auto = automatic(d["estilo"], organizacion.current().get("propio", False), colors)
    main = d["principal"] or auto[0]
    accent = d["acento"] or (auto[1] if not d["principal"] else _from(min(.8, _lch(main)[0] + .2), *_lch(main)[1:]))
    return {**d, "usa": {"principal": main, "acento": accent}, "automatico": {"principal": auto[0], "acento": auto[1]}, "del_logo": colors, "gama": palette(main, accent)}


class use:
    """Durante el informe, todo (pagina, barras, graficas) sale con esos colores."""

    def __init__(self, d: dict | None = None):
        self.d = d

    def __enter__(self):
        self.key = _now.set(resolved(self.d))
        return _now.get()

    def __exit__(self, *_):
        _now.reset(self.key)


def active() -> dict:
    return _now.get() or {**DEFAULT, "usa": {"principal": OWN["DARK"], "acento": OWN["LIGHT"]}, "gama": {**OWN, "map": {}}}


def scientific() -> bool:
    return active()["estilo"] == "cientifica"


class _Palette:
    """C.DARK, C.MID…: el tono vigente."""

    def __getattr__(self, name):
        if name not in OWN:
            raise AttributeError(name)
        return active()["gama"][name]

    def __getitem__(self, name):
        return active()["gama"][name]


C = _Palette()


def recolor(text: str) -> str:
    """Los tonos fijos de la plantilla, en los de la organizacion. En Word van sin «#»."""
    tones = active()["gama"]["map"]
    if not tones:
        return text
    return re.sub(r'(?<=w:fill=")[0-9A-Fa-f]{6}(?=")|(?<=w:color=")[0-9A-Fa-f]{6}(?=")|(?<=w:val=")[0-9A-Fa-f]{6}(?=")|#[0-9A-Fa-f]{6}\b',
                  lambda m: tones.get("#" + m[0].lstrip("#").lower(), m[0] if m[0][0] == "#" else "#" + m[0])[0 if m[0][0] == "#" else 1:], text)


# ------------------------------------------------------------------ marca
def _ink(a: np.ndarray, color: str) -> Image.Image:
    """Oscurece las letras blancas, que sobre papel no se verian. Lo blanco rodeado por el dibujo (un ave, un rio) es parte de el y no se toca."""
    rgb, clear = a[..., :3].copy(), a[..., 3] <= 128
    n, parts = cv2.connectedComponents(((rgb.min(2) > 200) & ~clear).astype(np.uint8))
    around, loose = np.ones((5, 5), np.uint8), []
    for k in range(1, n):
        part = (parts == k).astype(np.uint8)
        zone = cv2.dilate(part, around) > 0
        rim = zone & (part == 0)
        if rim.any() and clear[rim].mean() > .5:
            loose.append((part.sum(), zone & (rgb.min(2) > 150)))
    if sum(x for x, _ in loose) > .04 * (~clear).sum():      # unas motas sueltas no son letras
        for _, soft in loose:
            rgb[soft] = _rgb(color) * 255 if color else 255 - a[soft][:, :3] * .84
    return organizacion._image(rgb, a[..., 3])


@functools.lru_cache(4)
def _paper(v: int, own: bool, tidy: bool) -> bytes:
    with Image.open(_logo_file()) as f:
        img = f.convert("RGBA")
    rim = np.asarray(img)
    rim = np.median(np.concatenate([rim[0], rim[-1], rim[:, 0], rim[:, -1]]), axis=0)
    if own and tidy:                                         # solo el simbolo: el fondo de un color, blanco o no, sobra
        img = organizacion.without_background(img)
    a = np.asarray(img, dtype=np.float32)
    if (a[..., 3] > 128).mean() < .97:
        plate = _hex(rim[:3] / 255) if rim[3] > 250 else ""  # lo blanco que iba sobre un fondo de color toma ese color
        img = _ink(a, _darker(plate, 4.5) if plate and _lch(plate)[1] > .05 else "")
    box = img.getchannel("A").point(lambda x: 255 if x > 8 else 0).getbbox()
    return organizacion._png(img.crop(box) if box else img)


def logo() -> bytes:
    """El logo de la organizacion, listo para una hoja blanca (PNG)."""
    o = organizacion.current()
    try:
        return _paper(o["v"], o["propio"], o["limpio"])
    except (OSError, ValueError, KeyError):
        return _paper(0, False, False) if not o.get("propio") else (_static() / "mineros_logo.png").read_bytes()


@functools.lru_cache(1)
def mark() -> bytes:
    """El paujil de crAIX, pequeño, para el pie."""
    with Image.open(_static() / "icono_256.png") as f:
        return organizacion._png(f.convert("RGBA").resize((96, 96), Image.LANCZOS))


def _img(raw: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(raw).decode()


def mast() -> str:
    """Encabezado de las paginas: el logo y, si hay, el lema."""
    words = active()["lema"]
    return f'<div class="mast"><img src="{_img(logo())}" alt="{html.escape(organizacion.label() or "Logo", quote=True)}">{f"<span>{html.escape(words)}</span>" if words else ""}</div>'


def dress(page: str) -> str:
    """Un informe que no sale de la plantilla (el de Analítica): el mismo encabezado, colores y pie."""
    with use() as d:
        main = d["gama"]["DARK"]
        page = page.replace("#0d3b44", main).replace("</style>", CSS + ".mast{padding-left:0;padding-right:0}</style>", 1).replace("<body>", "<body>" + mast(), 1)
        return idioma.page(recolor(page.replace("</body>", f"<footer>{signature()}</footer></body>")))


MADE = "Informe realizado mediante"


def signature() -> str:
    extra = active()["pie"]
    return (f'{f"<p>{html.escape(extra)}</p>" if extra else ""}<p class="made">{MADE} <img src="{_img(mark())}" alt=""> <b>crAIX</b></p>')


CSS = """.mast{display:flex;justify-content:space-between;align-items:center;gap:24px;padding:26px 44px 18px;background:#fff}.mast img{max-height:72px;max-width:300px;object-fit:contain;display:block}.mast span{font-size:13.5px;text-align:right;max-width:380px}
.made{display:flex;align-items:center;justify-content:center;gap:5px;font-size:11.5px;margin-top:4px}.made img{width:18px;height:18px}"""
