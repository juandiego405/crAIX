"""
Idioma de crAIX: pantalla, ayuda e informes.

El programa esta escrito en español. Un idioma es un archivo `idiomas/<codigo>.json` que dice como se escribe cada texto, con huecos numerados para
lo que cambia («{1} archivos»). La pagina usa el mismo diccionario (static/idioma.js), asi que los dos traducen igual. Lo que no esta en el archivo sale
en español. Los registros no cambian: las especies se guardan como siempre y solo se muestran con su nombre en ese idioma.
"""

from __future__ import annotations

import contextvars
import functools
import html
import json
import os
import re
from pathlib import Path

from .paths import resolve

HERE = Path(__file__).with_name("idiomas")
NAMES = {"es": "Español", "en": "English", "pt": "Português", "fr": "Français"}
WORDS = {"es": ("es", "español", "espanol", "spanish", "castellano", "espagnol", "espanhol"), "en": ("en", "ingles", "inglés", "english", "anglais", "inglês"),
         "pt": ("pt", "pt-br", "portugues", "portugués", "português", "portuguese", "portugais", "brasileño"), "fr": ("fr", "frances", "francés", "french", "français", "francais", "francês")}
_asked: contextvars.ContextVar[str] = contextvars.ContextVar("craix_idioma", default="")


class LanguageError(ValueError):
    """Mensaje listo para mostrar a la persona."""


def code(value: str) -> str:
    v = str(value or "").strip().lower()
    for k, words in WORDS.items():
        if v in words:
            return k
    raise LanguageError(f"crAIX está en {', '.join(NAMES.values())}.")


def _file() -> Path:
    return resolve("config/idioma.json")


def current() -> str:
    """El de la pantalla de este equipo, o el que se pidio para este informe."""
    if _asked.get():
        return _asked.get()
    try:
        v = json.loads(_file().read_text(encoding="utf-8")).get("idioma")
        return v if v in NAMES else "es"
    except (OSError, ValueError, AttributeError):
        return "es"


def save(value: str) -> str:
    v, p = code(value), _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"idioma": v}), encoding="utf-8")
    os.replace(tmp, p)
    return v


class use:
    """Dentro de este bloque, textos en ese idioma (vacio: el de la pantalla)."""

    def __init__(self, value: str | None):
        self.v = code(value) if value else ""

    def __enter__(self):
        self.key = _asked.set(self.v)

    def __exit__(self, *_):
        _asked.reset(self.key)


# ------------------------------------------------------------------ diccionario
def taxonomy_file() -> Path:
    from .config import load_settings
    d = resolve(load_settings().section("species")["model_dir"])
    return d / json.loads((d / "info.json").read_text(encoding="utf-8"))["taxonomy"]


@functools.lru_cache(8)
def _species(lang: str, file: str, stamp: int) -> dict[str, str]:
    names = json.loads((HERE / f"especies.{lang}.json").read_text(encoding="utf-8"))
    out: dict[str, list] = {}
    for line in Path(file).read_text(encoding="utf-8").splitlines():
        p = (line.strip().split(";") + [""] * 7)[:7]
        if p[6] and (n := names.get(";".join(p[1:6]))) and n not in out.setdefault(p[6], []):
            out[p[6]].append(n)
    return {k: " / ".join(v[:2]) for k, v in out.items() if v}


def species(lang: str | None = None) -> dict[str, str]:
    """Nombre comun en español -> en ese idioma."""
    lang = lang or current()
    if lang == "es":
        return {}
    try:
        f = taxonomy_file()
        return _species(lang, str(f), f.stat().st_mtime_ns)
    except (OSError, ValueError, KeyError):
        return {}


@functools.lru_cache(8)
def _texts(lang: str, stamp: int) -> dict[str, str]:
    return json.loads((HERE / f"{lang}.json").read_text(encoding="utf-8"))


def dictionary(lang: str | None = None) -> dict[str, str]:
    lang = lang or current()
    if lang == "es":
        return {}
    try:
        return _texts(lang, (HERE / f"{lang}.json").stat().st_mtime_ns)
    except (OSError, ValueError):
        return {}


# Un fragmento hecho solo de estas palabras («{1} de {2}») no dice nada por si mismo: vale entre cifras o nombres conocidos, no dentro de una frase.
SMALL = set("a al ante antes ahora así con cada de del desde después e el ella en entre es ese esta este está hasta hay la las lo los más me menos mi muy no o para pero por porque que qué se según ser si sí sin "
            "sobre solo son su sus también tan un una uno usted y ya fue como cuando donde sea".split())


CUTS = (r"( [·•|] |   \|   |\n+)", r"((?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡0-9]))", r"(: )", r"(, )")
PIECES = re.compile(r" [·•|] ")                             # un dato no trae «a · b»: eso se corta antes
END = re.compile(r"[^\W\d_]{2}$")                            # «archivo{2}»: ahi solo cabe una terminacion, no media frase
ENDS = {"es": "s", "n": ""}                                  # archivo{s}, animal{es}, queda{n}


class _Book:
    """Traduce un texto: entero, con huecos o por partes. Es la misma regla que static/idioma.js: si cambia una, cambia la otra."""

    def __init__(self, lang: str):
        self.lang, texts, names = lang, dictionary(lang), species(lang)
        self.exact = {**{k: v for k, v in texts.items() if "{" not in k}, **names}
        self.folded = {k.lower(): v for k, v in self.exact.items()}
        self.shapes = []
        for k, v in texts.items():
            if "{" in k:
                parts = re.split(r"\{\d+\}", k)
                weak = all(w.lower() in SMALL for w in re.findall(r"[^\W\d_]+", " ".join(parts)))
                self.shapes.append((max(parts, key=len), sum(map(len, parts)), re.compile("".join(re.escape(p) + ("" if n == len(parts) - 1 else r"(\w{0,3})" if END.search(p) and not parts[n + 1][:1].isalpha() else "(.*?)") for n, p in enumerate(parts)), re.S), v, weak, not PIECES.search(k)))
        self.shapes.sort(key=lambda x: -x[1])
        self.seen: dict[str, str] = {}

    def __call__(self, text: str) -> str:
        m = re.fullmatch(r"(\s*)(.*?)(\s*)", text, re.S)
        core = re.sub(r"\s+", " ", m[2])
        if not re.search(r"[^\W\d_]{2}", core):
            return m[1] + self.local(core) + m[3]
        if core not in self.seen:
            if len(self.seen) > 20000:
                self.seen.clear()
            self.seen[core] = self.find(self.local(core), 0)
        return m[1] + self.seen[core] + m[3] if self.seen[core] != core else text

    def local(self, s: str) -> str:
        """«3 mar» y «50,0 %», como se escriben en ese idioma."""
        s = re.sub(r"(?<=\d )(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\b", lambda m: self.exact.get(m[1], m[1]), s)
        return re.sub(r"(?<![\d,.])(\d+),(\d{1,2})(?![\d,])", r"\1.\2", s) if self.lang == "en" else s

    def sure(self, g: str) -> bool:
        """Una cifra, un nombre ya conocido o nada."""
        return not re.search(r"[^\W\d_]{2}", g) or g in self.exact or g.lower() in self.folded

    def find(self, s: str, deep: int) -> str:
        if (hit := self.exact.get(s)) is not None:
            return hit
        if (hit := self.folded.get(s.lower())) is not None:
            return hit.upper() if s.isupper() and len(s) > 3 else hit[:1].upper() + hit[1:] if s[:1].isupper() else hit if hit[1:2].isupper() else hit[:1].lower() + hit[1:]
        if deep > 4 or not re.search(r"[^\W\d_]{2}", s):
            return s
        for core, _, rx, to, weak, flat in self.shapes:
            if core in s and (m := rx.fullmatch(s)) and not (weak and not all(self.sure(g.strip()) for g in m.groups())) and not (PIECES.search("".join(m.groups())) and flat):
                got = [ENDS.get(g, g) if len(g) < 3 and g.isalpha() else self.find(g.strip(), deep + 1) for g in m.groups()]
                edge = [(re.match(r"\s*", g)[0], re.search(r"\s*$", g)[0] if g.strip() else "") for g in m.groups()]
                return re.sub(r"\{(\d+)\}", lambda x: edge[int(x[1]) - 1][0] + got[int(x[1]) - 1] + edge[int(x[1]) - 1][1] if int(x[1]) <= len(got) else "", to)
        # por partes: «a · b», varias frases, «12 registros», «Nombre (50 %)»
        for cut in CUTS:
            bits = re.split(cut, s)
            if len(bits) > 1:
                new = [b if n % 2 else self.find(b, deep + 1) for n, b in enumerate(bits)]
                if new != bits and (cut is not CUTS[2] or new[0] != bits[0]) and (cut is not CUTS[3] or all(a != b or self.sure(b) for a, b in zip(new, bits))):
                    return "".join(new)
        if m := re.fullmatch(r"([^\w]*[\d.,]+(?:\s?%)?\s+(?:/\s*[\d.,]+\s+)?)(.+)", s):
            return m[1] + self.find(m[2], deep + 1)
        if m := re.fullmatch(r"([^\w¿¡«(]+)(.+)", s) or re.fullmatch(r"(.+?)(\s?[(][^()]*[)]|[:.…✓✕→›]+)", s):
            a, b = self.find(m[1].rstrip(), deep + 1), self.find(m[2], deep + 1)
            return a + m[1][len(m[1].rstrip()):] + b
        return s


@functools.lru_cache(4)
def _book(lang: str, stamp: int) -> _Book:
    return _Book(lang)


def t(text: str) -> str:
    """Ese texto en el idioma vigente."""
    lang = current()
    return text if lang == "es" or not text else _book(lang, (HERE / f"{lang}.json").stat().st_mtime_ns if (HERE / f"{lang}.json").is_file() else 0)(text)


def page(text: str) -> str:
    """Una pagina ya hecha: se traduce lo que se lee, no las etiquetas."""
    if current() == "es":
        return text
    head, mark, body = text.partition("<body")
    swap = lambda s: html.escape(t(html.unescape(s)), quote=False)                                                        # noqa: E731
    body = re.sub(r"(?<=>)([^<>]+)(?=<)", lambda m: swap(m[1]), body)
    body = re.sub(r'((?:title|aria-label|alt)=")([^"]+)(?=")', lambda m: m[1] + html.escape(t(html.unescape(m[2])), quote=True), body)
    head = re.sub(r"(<title>)([^<]+)", lambda m: m[1] + swap(m[2]), head).replace('lang="es"', f'lang="{current()}"')
    return head + mark + body


def word(xml: str) -> str:
    """El cuerpo de un documento de Word."""
    return xml if current() == "es" else re.sub(r"(<w:t[^>]*>)([^<]+)", lambda m: m[1] + html.escape(t(html.unescape(m[2])), quote=False), xml)


def script() -> str:
    """Lo que la pagina necesita, antes de pintar nada."""
    lang = current()
    return ("window.CRAIX_IDIOMA=" + json.dumps({"codigo": lang, "nombres": NAMES, "textos": dictionary(lang), "especies": species(lang)}, ensure_ascii=False).replace("</", "<\\/") + ";\n"
            + (Path(__file__).parent / "api" / "static" / "idioma.js").read_text(encoding="utf-8"))


def guide(text: str) -> str:
    """ayuda_articulos.md, renglon por renglon: las claves, los enlaces y los dibujos quedan iguales."""
    if current() == "es":
        return text
    out, fixed = [], False
    for line in text.split("\n"):
        line = line.rstrip("\r")
        fixed ^= line.startswith("```")
        if fixed or re.match(r"(vista|ver):|<!--|```|\{\{|\s+vista:", line):
            out.append(line)
        elif line.startswith("# "):
            key, *rest = line[2:].split("|")
            out.append("# " + "|".join([key, f" {t(rest[0].strip())} ", *rest[1:]]))               # la seccion queda: la pantalla ordena por ella
        elif line.startswith("|"):
            out.append("| " + " | ".join(t(c.strip()) for c in line.strip().strip("|").split("|")) + " |")
        elif line.startswith("busca:"):
            out.append("busca: " + t(line[6:].strip()) + " " + line[6:].strip())           # se encuentra en los dos idiomas
        else:
            m = re.match(r"(\s*(?:(?:\d+\.|[-*>])\s+)?)(.*)", line)
            out.append(m[1] + t(m[2]))
    return "\n".join(out)


def topics(rows: list[dict]) -> list[dict]:
    """ayuda.json: lo que se lee de cada función."""
    if current() == "es":
        return rows
    return [{**r, "titulo": t(r["titulo"]), "busca": f"{t(r.get('busca', ''))} {r.get('busca', '')}", "pasos": [t(x) for x in r.get("pasos", [])]} for r in rows]


def told(value):
    """Un JSON de la ayuda: cada frase, a cualquier profundidad. Las claves tecnicas no llevan espacios ni mayuscula inicial."""
    if isinstance(value, dict):
        return {k: told(v) for k, v in value.items()}
    if isinstance(value, list):
        return [told(v) for v in value]
    return t(value) if isinstance(value, str) and (" " in value or value[:1].isupper()) else value


def help_file(name: str) -> str:
    """Un archivo de la ayuda en el idioma de la pantalla."""
    raw = (Path(__file__).parent / "api" / "static" / name).read_text(encoding="utf-8")
    if current() == "es":
        return raw
    if name.endswith(".md"):
        return guide(raw)
    d = json.loads(raw)
    return json.dumps(topics(d) if name == "ayuda.json" else {t(k): v for k, v in d.items()} if name == "ayuda_lugares.json" else told(d), ensure_ascii=False)


def note() -> str:
    """Para INGA: como se ve la pantalla."""
    lang = current()
    return "" if lang == "es" else (f"\nLA PANTALLA ESTA EN {NAMES[lang].upper()}: crAIX traduce solo sus avisos. Nombre los botones y las especies como se leen en ese idioma (con el nombre "
                                    "cientifico al lado si hay duda); get_app_help ya los da asi. Converse en el idioma en que le escriban.")
