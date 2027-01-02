"""
Como se nombra al animal en la descripcion, en cada idioma, y hacia que lado va.

Un modelo pequeño cambia la especie («El cuco…» en un video de Penelope confirmado) y confunde izquierda y derecha. El nombre lo confirmo una persona
y el recorrido lo midio crAIX: los dos los pone crAIX.
"""

from __future__ import annotations

import re

from .. import idioma

KIND = {"es": {"aves": "el ave", "mammalia": "el mamífero", "reptilia": "el reptil", "amphibia": "el anfibio", "": "el animal"},
        "en": {"aves": "the bird", "mammalia": "the mammal", "reptilia": "the reptile", "amphibia": "the amphibian", "": "the animal"},
        "pt": {"aves": "a ave", "mammalia": "o mamífero", "reptilia": "o réptil", "amphibia": "o anfíbio", "": "o animal"},
        "fr": {"aves": "l'oiseau", "mammalia": "le mammifère", "reptilia": "le reptile", "amphibia": "l'amphibien", "": "l'animal"}}
WRITE = {"es": "español", "en": "inglés", "pt": "portugués", "fr": "francés"}
GOES = {"es": "Va hacia la {}.", "en": "It moves to the {}.", "pt": "Vai para a {}.", "fr": "Il va vers la {}."}
SIDE = {"es": ("izquierda", "derecha"), "en": ("left", "right"), "pt": ("esquerda", "direita"), "fr": ("gauche", "droite")}
# «hacia la derecha del encuadre»: si la IA lo dice a pesar de todo, se quita
TOLD = re.compile(r",? (?:hacia|a) la (?:izquierda|derecha)(?: del (?:encuadre|cuadro))?\b|,? (?:to|towards?) the (?:left|right)(?: of the frame| side)?\b"
                  r"|,? (?:para a|à) (?:esquerda|direita)(?: do (?:quadro|enquadramento))?\b|,? (?:vers la|à) (?:gauche|droite)(?: du cadre)?\b"
                  r"|,? de (?:izquierda a derecha|derecha a izquierda|esquerda para direita|direita para esquerda|gauche à droite|droite à gauche)\b"
                  r"|,? from (?:left to right|right to left)\b", re.I)
HE = {"puma", "gorila", "panda", "koala", "coala", "sifaka", "okapi", "águila", "aura", "gambá", "guariba", "capibara"}     # terminan en -a y llevan «el»
SHE = {"perdiz", "codorniz", "liebre", "serpiente", "lebre", "serpente", "juriti", "aracuã"}


def _plain(name: str, sci: str) -> str:
    """«Agutí Centroamericano» -> «agutí centroamericano»; «Marmosa de Robinson» conserva el apellido, que tambien esta en el nombre cientifico."""
    last = sci.lower().split()[-1:] or [""]
    return " ".join(w if re.fullmatch(re.escape(w.lower()) + r"(i|ii|ae|iae)", last[0]) else w[:1].lower() + w[1:] for w in name.split())


def subject(taxon: dict, lang: str = "es") -> str:
    """«El ocelote», «La zarigüeya común», «El ave (Penelope)», «The ocelot». Un grupo no es una especie: se dice el grupo y su nombre cientifico."""
    sci, kind = taxon.get("nombre_cientifico") or "", KIND[lang].get((taxon.get("clase") or "").lower(), KIND[lang][""])
    name = taxon.get("nombre_comun") or ""
    if lang != "es":
        name = (idioma.species(lang).get(name) or "").split(" / ")[0]
    if taxon.get("nivel") != "especie" or not name or name.lower() == sci.lower():
        out = kind + ("" if taxon.get("nivel") == "clase" or not sci else f" ({sci})")
    else:
        name = _plain(name, sci) if lang in ("es", "pt") else name if re.search(r" [A-ZÀ-Ý]", name) or "'" in name else name[:1].lower() + name[1:]
        first = re.split(r"[\s-]", name.lower())[0]
        she = first in SHE or first.endswith("a") and first not in HE
        out = {"es": ("la " if she else "el ") + name, "pt": ("a " if she else "o ") + name, "en": "the " + name,
               "fr": "l'" + name if re.match(r"[aeiouyàâéèêëîïôûh]", first) else f"{KIND['fr']['']} ({name})"}[lang]
    return out[:1].upper() + out[1:]


def side(trajectory: list, lang: str = "es") -> str:
    """Hacia que lado va, si va claramente hacia uno. Si va y vuelve, no se dice."""
    x = [p[1] + p[3] / 2 for p in trajectory]
    if len(x) < 5:
        return ""
    near = max(1, len(x) // 10)                          # unos cuantos del principio y del final: un recuadro suelto no decide
    went = sum(x[-near:]) / near - sum(x[:near]) / near
    if abs(went) < 0.1 or abs(went) < 0.6 * (max(x) - min(x)):
        return ""
    return GOES[lang].format(SIDE[lang][went > 0])
