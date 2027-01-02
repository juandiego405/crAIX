"""
Taxonomia, geocerca y busqueda de especies para la Etapa 3 (SpeciesNet).

La logica de geocerca (geofence) y de "subir de nivel" (rollup) esta adaptada de Google SpeciesNet
(github.com/google/cameratrapai, licencia Apache 2.0: speciesnet/geofence_utils.py y taxonomy_utils.py).
Cambios: las etiquetas especiales (en blanco, humano, vehiculo...) se reconocen por su UUID y no por el
texto, porque los archivos de etiquetas de crAIX tienen los nombres comunes en espanol; el umbral es
configurable; y se agrego la busqueda de especies para la correccion manual.

Formato de una etiqueta: "uuid;clase;orden;familia;genero;especie;nombre comun".
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import threading
import unicodedata
import uuid as uuidlib
from dataclasses import dataclass
from pathlib import Path

BLANK = "f1856211-cfb7-4a5b-9158-c0f72fd09ee6"
ANIMAL = "1f689929-883d-4dae-958c-3d57ab5b6c16"
HUMAN = "990ae9dd-7a59-4344-afcb-1b7b21368000"
VEHICLE = "e2895ed5-780b-48f6-8a11-9e27cb594511"
UNKNOWN = "f2efdae9-efb8-48fb-8a91-eccf79ab4ffb"
NOT_ANIMAL = {BLANK, HUMAN, VEHICLE, UNKNOWN}

LEVELS = ["clase", "orden", "familia", "genero", "especie"]
CUSTOM_PREFIX = "craix-"
CUSTOM_COLUMNS = ["uuid", "clase", "orden", "familia", "genero", "especie", "nombre_comun",
                  "agregada_por", "fecha", "nota"]
LEVEL_NAME = {"species": "especie", "genus": "genero", "family": "familia", "order": "orden",
              "class": "clase", "kingdom": "reino"}
_ROLLUP_PARTS = {"species": 5, "genus": 4, "family": 3, "order": 2, "class": 1}


def _fold(text: str) -> str:
    """Minusculas y sin tildes, para buscar 'saino' y encontrar 'Saíno'."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def _other_names() -> dict[str, str]:
    """Nombres en los demas idiomas (idiomas/especies.*.json), para que «jaguatirica» u «ocelot» tambien encuentren al ocelote."""
    out: dict[str, str] = {}
    for f in sorted((Path(__file__).resolve().parents[1] / "idiomas").glob("especies.*.json")):
        for k, v in json.loads(f.read_text(encoding="utf-8")).items():
            out[k] = f"{out.get(k, '')} {v}"
    return out


def uuid_of(label: str) -> str:
    return label.split(";", 1)[0]


@dataclass(frozen=True)
class Taxon:
    label: str
    uuid: str
    clase: str
    orden: str
    familia: str
    genero: str
    especie: str
    nombre_comun: str

    @classmethod
    def parse(cls, label: str) -> "Taxon":
        parts = (label.split(";") + [""] * 7)[:7]
        return cls(label, *parts)

    @property
    def nivel(self) -> str:
        """Hasta que nivel llega la etiqueta."""
        if self.uuid in NOT_ANIMAL - {HUMAN}:
            return "ninguno"
        for name, value in (("especie", self.especie), ("genero", self.genero), ("familia", self.familia),
                            ("orden", self.orden), ("clase", self.clase)):
            if value:
                return name
        return "reino"

    @property
    def nombre_cientifico(self) -> str:
        if self.especie:
            return f"{self.genero.capitalize()} {self.especie}"
        for value in (self.genero, self.familia, self.orden, self.clase):
            if value:
                return value.capitalize()
        return ""

    @property
    def origen(self) -> str:
        """speciesnet: viene con el modelo (no se puede borrar). agregada: la agrego una persona en crAIX."""
        return "agregada" if self.uuid.startswith(CUSTOM_PREFIX) else "speciesnet"

    def as_dict(self) -> dict:
        return {"etiqueta": self.label, "uuid": self.uuid, "clase": self.clase, "orden": self.orden,
                "familia": self.familia, "genero": self.genero, "especie": self.especie,
                "nombre_comun": self.nombre_comun, "nombre_cientifico": self.nombre_cientifico,
                "nivel": self.nivel, "origen": self.origen}


def country_code(value: str | None) -> str:
    """«Colombia», «co» o «COL» -> «COL», lo unico que entiende la geocerca. Con otro texto creeria que ninguna especie vive alli."""
    want = _fold(value or "").strip()
    rows = json.loads((Path(__file__).with_name("paises.json")).read_text(encoding="utf-8"))
    for c in rows:
        if want in {_fold(str(c.get(k) or "")) for k in ("codigo", "iso2", "nombre")}:
            return c["codigo"]
    raise ValueError(f"No reconozco el país «{value}». Use su nombre o su código, p. ej. COL.")


class Taxonomy:
    def __init__(self, model_dir: Path):
        self.model_dir = Path(model_dir)
        info = json.loads((self.model_dir / "info.json").read_text(encoding="utf-8"))
        self.info = info
        self.version = info.get("version", "?")
        lines = (self.model_dir / info["taxonomy"]).read_text(encoding="utf-8").splitlines()
        self.labels = [ln.strip() for ln in lines if ln.strip()]
        # "clase;orden;familia;genero;especie" -> etiqueta completa
        self.taxa_map = {";".join(lbl.split(";")[1:6]): lbl for lbl in self.labels
                         if uuid_of(lbl) not in NOT_ANIMAL - {HUMAN}}
        self.taxa_map[";;;;"] = next((l for l in self.labels if uuid_of(l) == ANIMAL),
                                      f"{ANIMAL};;;;;;animal")
        self.geofence = json.loads((self.model_dir / info["geofence"]).read_text(encoding="utf-8"))
        self.by_uuid = {uuid_of(l): l for l in self.labels}
        # UUID de versiones anteriores (Google cambió algunos; la versión anterior de crAIX tenía errores de copia):
        # así las campañas ya identificadas se leen con la etiqueta vigente de la misma especie.
        for old, new in (info.get("uuid_anteriores") or {}).items():
            if new in self.by_uuid:
                self.by_uuid.setdefault(old, self.by_uuid[new])
        self.custom: dict[str, dict] = {}              # uuid -> especie agregada a mano
        self.custom_path: Path | None = None
        other = _other_names()
        self._index = [(Taxon.parse(l), _fold(Taxon.parse(l).nombre_comun),
                        _fold(" ".join(l.split(";")[1:6]) + " " + other.get(";".join(l.split(";")[1:6]), ""))) for l in self.labels
                       if uuid_of(l) not in NOT_ANIMAL]

    def find_scientific(self, name: str) -> str | None:
        """Etiqueta para 'Genero especie', 'Genero' o una familia/orden/clase (p. ej. 'Cervidae')."""
        words = _fold(name).split()
        if not words:
            return None
        for lbl in self.labels:
            p = lbl.split(";")
            if uuid_of(lbl) in NOT_ANIMAL:
                continue
            if len(words) == 2 and p[4] == words[0] and p[5] == words[1]:
                return lbl
            if len(words) == 1 and not p[5]:
                # nivel mas bajo con ese nombre: genero, familia, orden o clase
                lowest = next((v for v in (p[4], p[3], p[2], p[1]) if v), "")
                if lowest == words[0]:
                    return lbl
        return None

    # ------------------------------------------------------------------ geocerca
    def geofenced(self, label: str, country: str | None) -> bool:
        """True si la etiqueta NO es plausible en ese pais segun la geocerca de SpeciesNet."""
        if not country:
            return False
        key = ";".join((label.split(";") + [""] * 7)[1:6])
        rules = self.geofence.get(key)
        if not rules:
            return False
        allow = rules.get("allow")
        if allow and country not in allow:
            return True
        block = rules.get("block")
        if block and country in block and not block[country]:
            return True
        return False

    # ------------------------------------------------------------------ niveles
    def ancestor(self, label: str, level: str) -> str | None:
        parts = (label.split(";") + [""] * 7)[:7]
        if level == "kingdom":
            if not parts[1] and uuid_of(label) != ANIMAL:
                return None
            return self.taxa_map.get(";;;;")
        n = _ROLLUP_PARTS[level]
        if not parts[n]:
            return None
        return self.taxa_map.get(";".join(parts[1:n + 1] + [""] * (5 - n)))

    def rollup(self, labels: list[str], scores: list[float], country: str | None,
               levels: list[str], threshold: float) -> tuple[str, float, str] | None:
        for level in levels:
            acc: dict[str, float] = {}
            for label, score in zip(labels, scores):
                if uuid_of(label) in NOT_ANIMAL - {HUMAN}:
                    continue
                anc = self.ancestor(label, level)
                if anc:
                    acc[anc] = acc.get(anc, 0.0) + score
            best, best_score = None, 0.0
            for anc, sc in acc.items():
                if sc > best_score and not self.geofenced(anc, country):
                    best, best_score = anc, sc
            if best and best_score > threshold:
                return best, best_score, f"agrupado_a_{LEVEL_NAME[level]}"
        return None

    # ------------------------------------------------------------------ diccionario
    def ranks(self) -> dict:
        """Niveles conocidos y sus superiores, para llenar solo la clasificacion al agregar una especie."""
        orders, families, genera, classes = {}, {}, {}, set()
        for lbl in list(self.labels) + [r["etiqueta"] for r in self.custom.values()]:
            if uuid_of(lbl) in NOT_ANIMAL:
                continue
            p = (lbl.split(";") + [""] * 7)[:7]
            if p[1]:
                classes.add(p[1])
            if p[2]:
                orders.setdefault(p[2], p[1])
            if p[3]:
                families.setdefault(p[3], [p[1], p[2]])
            if p[4]:
                genera.setdefault(p[4], [p[1], p[2], p[3]])
        return {"clases": sorted(classes), "ordenes": orders, "familias": families, "generos": genera}

    def dictionary(self, query: str = "", origin: str = "todas", limit: int = 400) -> dict:
        q = _fold(query.strip())
        words = q.split()
        rows = []
        for taxon, common, sci in self._index:
            if origin != "todas" and taxon.origen != origin:
                continue
            if words and not all(w in f"{common} {sci}" for w in words):
                continue
            rows.append(taxon)
        rows.sort(key=lambda t: (t.origen != "agregada", _fold(t.nombre_comun)))
        out = []
        for t in rows[:limit]:
            d = t.as_dict()
            if t.origen == "agregada":
                meta = self.custom.get(t.uuid, {})
                d.update(agregada_por=meta.get("agregada_por", ""), fecha=meta.get("fecha", ""), nota=meta.get("nota", ""))
            out.append(d)
        return {"items": out, "total": len(rows), "agregadas": len(self.custom),
                "speciesnet": sum(1 for t, _, _ in self._index if t.origen == "speciesnet")}

    # ------------------------------------------------------------------ busqueda
    def search(self, query: str, country: str | None = None, limit: int = 20) -> list[dict]:
        """
        Sugerencias para la correccion manual: busca en nombre comun (espanol) y nombre cientifico, sin
        importar tildes. Primero las plausibles en el pais, luego las que empiezan por lo escrito y luego
        las de nivel especie.
        """
        q = _fold(query.strip())
        if len(q) < 2:
            return []
        words = q.split()
        found = []
        for taxon, common, sci in self._index:
            hay = f"{common} {sci}"
            if not all(w in hay for w in words):
                continue
            starts = common.startswith(q) or any(p.startswith(q) for p in sci.split())
            allowed = not self.geofenced(taxon.label, country)
            rank = (0 if allowed else 1, 0 if starts else 1, 0 if taxon.nivel == "especie" else 1, common)
            found.append((rank, taxon, allowed))
        found.sort(key=lambda x: x[0])
        return [{**t.as_dict(), "en_pais": allowed}
                for _, t, allowed in found[:limit]]

    def relatives(self, label: str, country: str | None = None, first: set[str] = frozenset(), limit: int = 40) -> list[dict]:
        """
        Especies del mismo grupo (familia; si no la tiene, orden), para precisar una identificacion a medias sin escribir nada.
        Primero las de `first` (uuid: ya confirmadas en la campaña), las esperadas en el pais y las del mismo genero.
        """
        t = self.taxon(label or "")
        rank = next((r for r in ("familia", "orden") if t and getattr(t, r)), None)
        if rank is None:
            return []
        out = [(x, not self.geofenced(x.label, country)) for x, _, _ in self._index
               if x.nivel == "especie" and x.uuid != t.uuid and getattr(x, rank) == getattr(t, rank)]
        out.sort(key=lambda r: (r[0].uuid not in first, not r[1], not (t.genero and r[0].genero == t.genero), _fold(r[0].nombre_comun)))
        return [{**x.as_dict(), "en_pais": ok, "ya_vista": x.uuid in first} for x, ok in out[:limit]]

    def taxon(self, label_or_uuid: str) -> Taxon | None:
        """
        Taxon por etiqueta o UUID. Siempre devuelve la etiqueta de la taxonomia (el archivo de etiquetas del
        clasificador puede escribir el nombre comun distinto, p. ej. en minusculas): asi la misma especie
        tiene una sola etiqueta en todo crAIX.
        """
        key = uuid_of(label_or_uuid) if ";" in label_or_uuid else label_or_uuid
        label = self.by_uuid.get(key) or (label_or_uuid if ";" in label_or_uuid else None)
        return Taxon.parse(label) if label else None


class CustomSpeciesError(ValueError):
    pass


_custom_lock = threading.Lock()


def _custom_label(row: dict) -> str:
    parts = [row["uuid"]] + [(row.get(k) or "").strip().lower() for k in ("clase", "orden", "familia", "genero", "especie")]
    return ";".join(parts + [(row.get("nombre_comun") or "").strip()])


def load_custom_species(tax: Taxonomy, path: Path) -> int:
    """
    Especies agregadas a mano (las que SpeciesNet no trae, p. ej. el paujil colombiano Crax alberti).
    Se guardan en un archivo aparte, con quien y cuando las agrego, para no tocar la taxonomia original
    de SpeciesNet: asi se distinguen siempre y sobreviven a una actualizacion del modelo.
    """
    tax.custom = {}
    tax.custom_path = Path(path)
    if not tax.custom_path.exists():
        return 0
    with open(tax.custom_path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh, delimiter=";"):
            if row.get("uuid", "").startswith(CUSTOM_PREFIX):
                _register_custom(tax, row)
    return len(tax.custom)


def _register_custom(tax: Taxonomy, row: dict) -> Taxon:
    label = _custom_label(row)
    t = Taxon.parse(label)
    tax.custom[t.uuid] = {**{k: row.get(k, "") for k in CUSTOM_COLUMNS}, "etiqueta": label}
    tax.by_uuid[t.uuid] = label
    tax._index = [e for e in tax._index if e[0].uuid != t.uuid]
    tax._index.append((t, _fold(t.nombre_comun),
                       _fold(" ".join(label.split(";")[1:6]))))
    return t


def _save_custom(tax: Taxonomy) -> None:
    tax.custom_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tax.custom_path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=CUSTOM_COLUMNS, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for row in sorted(tax.custom.values(), key=lambda r: (r.get("nombre_comun") or "").lower()):
            w.writerow(row)
    tmp.replace(tax.custom_path)


def check_custom_species(tax: Taxonomy, fields: dict) -> dict:
    """Campos limpios de una especie nueva; error si faltan niveles o si ya existe."""
    clean = {k: " ".join(str(fields.get(k) or "").split()) for k in ("clase", "orden", "familia", "genero", "especie", "nombre_comun")}
    for k in ("clase", "orden", "familia", "genero", "especie"):
        clean[k] = clean[k].lower()
    if not clean["nombre_comun"]:
        raise CustomSpeciesError("Escriba el nombre comun.")
    if not clean["clase"]:
        raise CustomSpeciesError("La clase es obligatoria (por ejemplo, aves o mammalia).")
    order = ("clase", "orden", "familia", "genero", "especie")
    filled = [bool(clean[k]) for k in order]
    if any(filled[i + 1] and not filled[i] for i in range(4)):
        raise CustomSpeciesError("Complete los niveles en orden: no puede haber genero sin familia, ni especie sin genero.")
    taxa = ";".join(clean[k] for k in order)
    if taxa in tax.taxa_map:
        existing = Taxon.parse(tax.taxa_map[taxa])
        raise CustomSpeciesError(f"Ya existe en SpeciesNet: {existing.nombre_comun} ({existing.nombre_cientifico}).")
    for row in tax.custom.values():
        if ";".join(row["etiqueta"].split(";")[1:6]) == taxa:
            raise CustomSpeciesError(f"Ya fue agregada: {row['nombre_comun']}.")
    return clean


def add_custom_species(tax: Taxonomy, fields: dict, author: str, note: str = "") -> Taxon:
    if not (author or "").strip():
        raise CustomSpeciesError("Escriba su nombre de revisor: queda registrado quien agrego la especie.")
    clean = check_custom_species(tax, fields)
    row = {**clean, "uuid": f"{CUSTOM_PREFIX}{uuidlib.uuid4().hex[:12]}", "agregada_por": author.strip(),
           "fecha": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "nota": (note or "").strip()}
    with _custom_lock:
        t = _register_custom(tax, row)
        _save_custom(tax)
    return t


def delete_custom_species(tax: Taxonomy, uuid: str) -> dict:
    if not uuid.startswith(CUSTOM_PREFIX) or uuid not in tax.custom:
        raise CustomSpeciesError("Solo se pueden quitar especies agregadas a mano; las de SpeciesNet no se borran.")
    with _custom_lock:
        row = tax.custom.pop(uuid)
        tax.by_uuid.pop(uuid, None)
        tax._index = [e for e in tax._index if e[0].uuid != uuid]
        _save_custom(tax)
    return row


def blank_of(top5: dict) -> float:
    """Cuanto cree SpeciesNet que en el recorte no hay un animal. Las campañas anteriores lo traen entre las 5 opciones."""
    if "en_blanco" in top5:
        return float(top5["en_blanco"])
    return sum(float(s) for c, s in zip(top5["clases"], top5["puntajes"]) if uuid_of(c) == BLANK)


def combine(taxonomy: Taxonomy, classes: list[str], scores: list[float], country: str | None,
            threshold: float) -> tuple[str, float, str]:
    """
    Prediccion final para un recorte que una persona ya confirmo como animal (Etapa 2).
    Misma idea que el ensamble de SpeciesNet, con el umbral ajustable:
      1. Si la especie mas probable supera el umbral y es plausible en el pais, se acepta.
         Si no es plausible en el pais (geocerca), se sube a familia/orden/clase.
      2. Si no supera el umbral, se suman las probabilidades por genero, familia, orden y clase y se toma
         el primer nivel que pase el umbral (p. ej. "familia Pecari" si duda entre dos pecaries).
      3. Si nada pasa el umbral, queda como "animal" sin identificar, para que la persona lo defina.
    """
    # las 5 clases guardadas pueden venir de una versión anterior de la taxonomía: se leen por UUID con la vigente
    classes = [(taxonomy.taxon(c) or Taxon.parse(c)).label for c in classes]
    # Es un animal confirmado: «en blanco» no compite. Lo que pesaba se reparte entre las demas opciones.
    kept = [(c, float(s)) for c, s in zip(classes, scores) if uuid_of(c) not in NOT_ANIMAL - {HUMAN}]
    if kept and len(kept) < len(classes):
        rest = max(1.0 - sum(float(s) for c, s in zip(classes, scores) if uuid_of(c) in NOT_ANIMAL - {HUMAN}), 1e-6)
        classes, scores = [c for c, _ in kept], [min(1.0, s / rest) for _, s in kept]
    top, top_score = classes[0], float(scores[0])
    if uuid_of(top) not in NOT_ANIMAL - {HUMAN} and top_score >= threshold:
        if not taxonomy.geofenced(top, country):
            return top, top_score, "clasificador"
        r = taxonomy.rollup(classes, scores, country, ["family", "order", "class", "kingdom"], top_score - 1e-10)
        if r:
            return r[0], r[1], "geocerca+" + r[2]
    r = taxonomy.rollup(classes, scores, country, ["genus", "family", "order", "class"], threshold)
    if r:
        return r
    return taxonomy.taxa_map[";;;;"], top_score, "sin_identificar"
