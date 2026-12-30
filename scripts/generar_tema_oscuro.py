"""
Genera src/craix/api/static/dark.css (modo oscuro) a partir de styles.css.

No se mantiene a mano: cada regla de styles.css que pone un color recibe su par oscuro, calculado en OKLab
según el papel del color (fondo, texto o borde). Así, cuando cambia styles.css basta con volver a correr:

    python scripts/generar_tema_oscuro.py

Reglas (L = luminosidad perceptual 0-1):
  * fondos claros -> superficies oscuras con el mismo matiz (las tarjetas blancas quedan gris petróleo);
    los fondos de color intenso (botones verdes, ámbar, barra superior) se conservan;
  * textos oscuros -> claros, con el mismo matiz (el verde sigue verde, el ámbar sigue ámbar);
  * bordes claros -> líneas oscuras discretas.
Al final se agregan los ajustes hechos a mano (variables, controles nativos, imágenes, mapas).
Requiere tinycss2 solo para generar (no en tiempo de ejecución).
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import tinycss2

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "craix" / "api" / "static" / "styles.css"
OUT = ROOT / "src" / "craix" / "api" / "static" / "dark.css"
DARK = 'html[data-theme="dark"]'

NAMED = {"white": (255, 255, 255), "black": (0, 0, 0)}


# ------------------------------------------------------------------ color (sRGB <-> OKLab / OKLCh)
def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c):
    c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return max(0, min(255, round(c * 255)))


def to_oklch(rgb):
    r, g, b = (_lin(x) for x in rgb)
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l, m, s = (x ** (1 / 3) if x > 0 else 0 for x in (l, m, s))
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    bb = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return L, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def from_oklch(L, C, h):
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    for _ in range(24):                                  # reduce el croma hasta que quepa en sRGB
        l_ = L + 0.3963377774 * a + 0.2158037573 * b
        m_ = L - 0.1055613458 * a - 0.0638541728 * b
        s_ = L - 0.0894841775 * a - 1.2914855480 * b
        l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
        r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
        g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
        bl = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
        if all(-0.001 <= x <= 1.001 for x in (r, g, bl)):
            break
        a, b = a * 0.9, b * 0.9
    return tuple(_gam(max(0.0, min(1.0, x))) for x in (r, g, bl))


# ------------------------------------------------------------------ papel de cada color
def dark_bg(rgb):
    L, C, h = to_oklch(rgb)
    if C >= 0.06 and 0.42 <= L <= 0.86:                   # fondo de acento (botón, chip fuerte): se conserva
        return rgb
    if L >= 0.80:
        if C < 0.008:
            if L >= 0.93:
                # superficie neutra: el blanco (tarjetas) queda como la más alta; el gris claro del fondo, más abajo
                return from_oklch(max(0.15, 0.25 - (1 - L) * 1.2), 0.012, 222)
            # gris claro de barras, pistas y etiquetas neutras: un gris que se distinga sobre la tarjeta
            return from_oklch(0.31 + (0.93 - L) * 0.4, 0.012, 222)
        # fondo con tinte (aviso verde, ámbar, rojo, azul): panel de color un poco por encima de la tarjeta
        return from_oklch(0.285 + (L - 0.8) * 0.15, min(max(C * 1.5, 0.03), 0.06), h)
    if L >= 0.5:                                           # gris medio -> gris oscuro
        return from_oklch(max(0.3, 1.0 - L * 0.85), C, h)
    return rgb                                              # ya es oscuro (barra superior, botones)


def dark_text(rgb):
    L, C, h = to_oklch(rgb)
    if L > 0.62:
        return rgb                                          # ya es claro (texto blanco sobre botón)
    return from_oklch(0.93 - 0.5 * L ** 1.5, min(C if C >= 0.04 else C * 0.7, 0.14), h)


def dark_border(rgb):
    L, C, h = to_oklch(rgb)
    if C >= 0.06 and 0.4 <= L <= 0.86:
        return from_oklch(min(L, 0.62), C, h)
    if L >= 0.68:
        if C < 0.012:
            C, h = 0.012, 222
        return from_oklch(0.3 + (1 - L) * 0.5, min(C, 0.04), h)
    return rgb


ROLE = {"background": dark_bg, "background-color": dark_bg, "background-image": dark_bg,
        "color": dark_text, "fill": dark_text, "stroke": dark_text, "caret-color": dark_text,
        "text-decoration-color": dark_text, "-webkit-text-fill-color": dark_text}
for side in ("", "-top", "-right", "-bottom", "-left"):
    for part in ("", "-color"):
        ROLE[f"border{side}{part}"] = dark_border
ROLE.update({"outline": dark_border, "outline-color": dark_border, "box-shadow": dark_border,
             "column-rule": dark_border, "border-block": dark_border, "border-inline": dark_border})

# Variables de marca que en modo oscuro pasan a ser claras (se usan sobre todo como color de texto). Cuando una
# regla las usa como FONDO (barra superior, botón activo), se pone en su lugar el tono oscuro de la marca.
VAR_AS_BG = {"--petrol": "#0c3a43", "--petrol-2": "#124b56", "--e-pet": "#0f4651", "--navy": "#13303d",
             "--navy-2": "#1b3f50", "--green": "#2f8a5f", "--green-2": "#38a06e", "--e-grn": "#2a7d52",
             "--danger": "#a8402f", "--e-bad": "#a8402f"}
VAR_RE = re.compile(r"var\((--[\w-]+)(?:\s*,[^)]*)?\)")


def var_role(name: str):
    """Papel de una variable de color según su nombre."""
    n = name.lower()
    if re.fullmatch(r"--r\d+", n):                      # rampa de datos del mapa: no se toca
        return None
    if any(k in n for k in ("bg", "card", "panel", "soft", "hover", "tint", "surface")):
        return dark_bg
    if "line" in n:
        return dark_border
    return dark_text


COLOR_RE = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b|rgba?\([^)]*\)|\b(?:white|black)\b")


def _parse(tok):
    if tok.startswith("#"):
        hx = tok[1:]
        if len(hx) in (3, 4):
            hx = "".join(c * 2 for c in hx)
        rgb = tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4))
        alpha = int(hx[6:8], 16) / 255 if len(hx) == 8 else None
        return rgb, alpha
    if tok in NAMED:
        return NAMED[tok], None
    nums = re.findall(r"[\d.]+%?", tok)
    if len(nums) < 3:
        return None, None
    rgb = tuple(int(float(n.rstrip("%")) * (2.55 if n.endswith("%") else 1)) for n in nums[:3])
    alpha = float(nums[3].rstrip("%")) / (100 if nums[3].endswith("%") else 1) if len(nums) > 3 else None
    return rgb, alpha


def _fmt(rgb, alpha):
    if alpha is None or alpha >= 0.999:
        return "#%02x%02x%02x" % rgb
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {round(alpha, 3)})"


def convert(prop, value):
    fn = var_role(prop) if prop.startswith("--") else ROLE.get(prop)
    if fn is None:
        return None
    changed = False
    if fn is dark_bg and not prop.startswith("--"):
        def vsub(m):
            nonlocal changed
            if m.group(1) in VAR_AS_BG:
                changed = True
                return VAR_AS_BG[m.group(1)]
            return m.group(0)
        value = VAR_RE.sub(vsub, value)

    def sub(m):
        nonlocal changed
        rgb, alpha = _parse(m.group(0))
        if rgb is None:
            return m.group(0)
        if prop == "box-shadow" and sum(rgb) < 120:          # sombras negras: se conservan
            return m.group(0)
        new = fn(rgb)
        if new != rgb:
            changed = True
        return _fmt(new, alpha)
    out = COLOR_RE.sub(sub, value)
    return out if changed else None


def _prefix(selector: str) -> str:
    parts, depth, cur = [], 0, ""
    for ch in selector:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    out = []
    for p in (x.strip() for x in parts):
        if p.startswith(":root"):
            out.append(DARK + p[5:])
        elif p.startswith("html"):
            out.append(DARK + p[4:])
        else:
            out.append(f"{DARK} {p}")
    return ", ".join(out)


def rules(nodes, indent=""):
    out = []
    for node in nodes:
        if node.type == "qualified-rule":
            sel = tinycss2.serialize(node.prelude).strip()
            decls = []
            for d in tinycss2.parse_declaration_list(node.content, skip_comments=True, skip_whitespace=True):
                if d.type != "declaration":
                    continue
                name = d.name if d.name.startswith("--") else d.lower_name
                val = tinycss2.serialize(d.value).strip()
                new = convert(name, val)
                if new is not None:
                    decls.append(f"{name}: {new}{' !important' if d.important else ''};")
            if decls:
                out.append(f"{indent}{_prefix(sel)} {{ {' '.join(decls)} }}")
        elif node.type == "at-rule" and node.lower_at_keyword in ("media", "supports") and node.content:
            inner = rules(tinycss2.parse_rule_list(node.content, skip_comments=True, skip_whitespace=True), indent + "  ")
            if inner:
                out.append(f"{indent}@{node.at_keyword} {tinycss2.serialize(node.prelude).strip()} {{")
                out.extend(inner)
                out.append(f"{indent}}}")
    return out


MANUAL = """
/* ------------------------------------------------------------------ ajustes a mano */
html[data-theme="dark"] { color-scheme: dark; }
html[data-theme="dark"] body { background: var(--bg); color: var(--ink); }
/* controles nativos */
html[data-theme="dark"] input:not([type=checkbox]):not([type=radio]):not([type=range]),
html[data-theme="dark"] select, html[data-theme="dark"] textarea { background-color: #141c20; color: #e3ecef; border-color: #34454c; }
html[data-theme="dark"] input::placeholder, html[data-theme="dark"] textarea::placeholder { color: #6f838b; }
html[data-theme="dark"] dialog { background: #1b2428; color: #e3ecef; }
html[data-theme="dark"] dialog::backdrop { background: rgba(0, 0, 0, .6); }
html[data-theme="dark"] ::-webkit-scrollbar { width: 11px; height: 11px; }
html[data-theme="dark"] ::-webkit-scrollbar-track { background: #141c20; }
html[data-theme="dark"] ::-webkit-scrollbar-thumb { background: #34454c; border-radius: 8px; border: 2px solid #141c20; }
html[data-theme="dark"] { scrollbar-color: #34454c #141c20; }
/* fotos, videos, recortes y el mapa no se alteran */
html[data-theme="dark"] .leaflet-container { background: #0f1517; }
html[data-theme="dark"] .leaflet-control-zoom a, html[data-theme="dark"] .leaflet-bar a { background: #1b2428; color: #e3ecef; border-color: #34454c; }
html[data-theme="dark"] .leaflet-control-attribution { background: rgba(20, 28, 32, .8) !important; color: #9fb2ba; }
html[data-theme="dark"] .leaflet-control-attribution a { color: #8fc7d4; }
html[data-theme="dark"] .leaflet-popup-content-wrapper, html[data-theme="dark"] .leaflet-popup-tip { background: #1b2428; color: #e3ecef; }
html[data-theme="dark"] .leaflet-tooltip { background: #1b2428; color: #e3ecef; border-color: #34454c; }
html[data-theme="dark"] .leaflet-tooltip-top:before { border-top-color: #1b2428; }
/* barras de «Impacto de la IA»: lo que falta por revisar, rayado visible sobre la tarjeta */
html[data-theme="dark"] .im-bar .pend { background: repeating-linear-gradient(45deg, #43545b 0 3px, #2c393e 3px 6px); }
html[data-theme="dark"] .im-legend i.pend, html[data-theme="dark"] .im-nums i.pend { background: #4b5d64; }
/* botón del tema */
.theme-btn { display: inline-grid; place-items: center; width: 34px; height: 34px; border-radius: 50%; border: 1px solid rgba(255,255,255,.28);
  background: rgba(255,255,255,.08); color: #fff; cursor: pointer; padding: 0; }
.theme-btn:hover { background: rgba(255,255,255,.18); }
.theme-btn svg { width: 18px; height: 18px; }
.theme-btn .moon { display: none; }
html[data-theme="dark"] .theme-btn .sun { display: none; }
html[data-theme="dark"] .theme-btn .moon { display: block; }
.agent-link { color: #fff; font-size: 12px; font-weight: 700; text-decoration: none; }
/* Panel lateral del chat con IA */
#chatBtn { display: inline-flex; gap: 7px; align-items: center; width: auto; padding: 0 14px 0 10px; border-radius: 17px; position: relative; font-size: 13px; }
#chatBtn svg { width: 21px; height: 21px; } #chatBtn[aria-expanded="true"] { background: #fff; color: #0d3b44; }
#agentCount { position: absolute; top: -6px; right: -5px; min-width: 19px; height: 19px; padding: 0 5px; border-radius: 10px; background: #f0b429; color: #2a1d00; font: 700 11.5px/19px "Segoe UI", sans-serif; text-align: center; } #agentCount[hidden] { display: none; }
.agent-ask { position: fixed; left: 22px; bottom: 22px; z-index: 860; display: flex; gap: 14px; align-items: center; padding: 14px 16px; border-radius: 18px; background: #fff; color: #0f1c22; border: 1px solid #d5dfe3; box-shadow: 0 12px 36px rgba(13,59,68,.26); animation: askIn .35s ease-out; }
.agent-ask[hidden] { display: none; } .agent-ask .face { display: grid; place-items: center; width: 44px; height: 44px; border-radius: 50%; background: #e4f1eb; color: #2b7254; } .agent-ask .face svg { width: 27px; height: 27px; }
.agent-ask b { display: block; font-size: 15px; } .agent-ask small { color: #56666e; font-size: 12.5px; } .agent-ask button { border: 0; border-radius: 11px; padding: 9px 18px; font: 600 14px "Segoe UI", sans-serif; background: #2b7254; color: #fff; cursor: pointer; } .agent-ask button.later { background: none; color: #56666e; padding: 9px 6px; }
html[data-theme="dark"] .agent-ask { background: #17242a; color: #e6eef1; border-color: #2b3c44; } html[data-theme="dark"] .agent-ask small, html[data-theme="dark"] .agent-ask button.later { color: #9db0b8; }
@keyframes askIn { from { transform: translateY(18px); opacity: 0; } } @media (prefers-reduced-motion: reduce) { .agent-ask { animation: none; } }
.agent-live svg { width: 20px; height: 20px; flex: none; }
.chat-dock { position: fixed; top: 0; right: 0; bottom: 0; width: min(var(--dock, 450px), 100vw); z-index: 900; display: flex; flex-direction: column; background: #0a2a31; box-shadow: -6px 0 24px rgba(0,0,0,.22); }
.agent-live { position: fixed; left: 18px; bottom: 18px; z-index: 850; display: flex; flex-wrap: wrap; gap: 6px 12px; align-items: center; max-width: min(620px, calc(100vw - 36px)); padding: 9px 14px; border-radius: 12px; background: #0d3b44; color: #fff; font-size: 13px; box-shadow: 0 6px 22px rgba(0,0,0,.28); }
.agent-live[hidden] { display: none; }
.agent-live button { padding: 4px 12px; border: 0; border-radius: 8px; background: #2b7254; color: #fff; font-weight: 600; cursor: pointer; }
.agent-live label { display: flex; gap: 5px; align-items: center; font-size: 12px; opacity: .85; cursor: pointer; }
.chat-dock[hidden] { display: none; }
.chat-dock iframe { flex: 1; width: 100%; border: 0; }
.dock-grip { position: absolute; left: -5px; top: 0; bottom: 0; width: 11px; z-index: 1; cursor: ew-resize; touch-action: none; }
.dock-grip::after { content: ""; position: absolute; left: 4px; top: 50%; width: 4px; height: 54px; margin-top: -27px; border-radius: 3px; background: #8fb0a4; } .dock-grip:is(:hover, :focus-visible)::after { background: #2b7254; height: 84px; margin-top: -42px; } .dock-grip:focus { outline: none; }
/* Con el panel abierto, crAIX se reduce en proporcion al ancho libre (--z, lo calcula chatdock.js); si ni asi cabe, sale la barra horizontal. */
html:has(body.dock-side) { overflow: hidden; }
body.dock-side { width: calc(100vw - var(--dock)); overflow-x: auto; overflow-y: hidden; }
body.dock-side > :is(header.topbar, nav.tabs, main) { zoom: var(--z); min-width: 1150px; }
body.dock-side > header.topbar { grid-template-columns: minmax(0, 1fr) auto; } header.topbar { grid-template-columns: minmax(0, 1fr) auto minmax(auto, 1fr); } .topbar .brand { min-width: 0; } .topbar .camp-pill { min-width: 0; overflow: hidden; } .topbar .stage-pill { flex: none; } .topbar .camp-pill b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
body.dock-side :is(#viewReview, #viewSummary) { grid-template-columns: 290px minmax(0, 1fr) 300px; } body.dock-side #viewSpecies { grid-template-columns: 260px minmax(0, 1fr) 260px; }
body.dock-side :is(.company-logo, .stage-pill, .env) { display: none; } body.chat-open .agent-live { display: none; }
body.dock-side #viewReview select { min-width: 0; } body.dock-side .toast { left: calc((100vw - var(--dock)) / 2); } body.dock-side .progress-row { flex-wrap: wrap; } body.dock-side .viewer:has(.hero-empty) { aspect-ratio: auto; height: 100%; }

/* Repaso a mano */
.repaso { flex: none; display: flex; align-items: center; gap: 10px; margin: 10px 22px 0; padding: 9px 14px; border-radius: 12px; background: #0d3b44; color: #fff; font-size: 13.5px; }
.repaso[hidden] { display: none; } .repaso > div { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; gap: 2px 12px; } .repaso span { opacity: .85; }
.repaso button { padding: 6px 14px; border: 1px solid rgba(255,255,255,.35); border-radius: 9px; background: transparent; color: #fff; font-weight: 600; cursor: pointer; } .repaso .go { background: #2b7254; border-color: #2b7254; }
"""


def main():
    css = SRC.read_text(encoding="utf-8")
    nodes = tinycss2.parse_stylesheet(css, skip_comments=True, skip_whitespace=True)
    out = rules(nodes)
    head = ("/* crAIX · modo oscuro. GENERADO por scripts/generar_tema_oscuro.py a partir de styles.css: "
            "no editar a mano (los ajustes manuales van en ese script, sección MANUAL). */\n")
    OUT.write_text(head + "\n".join(out) + "\n" + MANUAL.lstrip("\n"), encoding="utf-8")
    print(f"{OUT.name}: {len(out)} reglas")


if __name__ == "__main__":
    main()
