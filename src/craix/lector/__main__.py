"""
python -m craix.lector                       cuanto se ha reunido para el lector local
python -m craix.lector --completar CARPETA   calcula los embeddings que falten de una campaña ya revisada (solo lee la campaña)
python -m craix.lector --medir               con lo confirmado hoy, cuanto reconoceria «Se parece a…» sin volver a procesar nada
"""

import argparse
import sys
from pathlib import Path

from ..config import load_settings
from ..pipeline.stage3 import SpeciesEngine
from ..storage import detections_json
from . import memoria, parecidos


def fill(engine: SpeciesEngine, folder: Path, records: list[dict], cancelled=lambda: False) -> int:
    todo, done, size = memoria.missing(folder, records), 0, int(engine.cfg.get("batch_size", 16))
    for i in range(0, len(todo), size):
        if cancelled():
            break
        clf = engine.classifier()
        ok = [(p, a) for p in todo[i:i + size] if (a := clf.preprocess(Path(p))) is not None]
        if ok:
            done += memoria.add_vectors(folder, [p for p, _ in ok], clf.predict_full([a for _, a in ok])[1], engine.taxonomy().version)
    return done


def main() -> int:
    ap = argparse.ArgumentParser(prog="craix.lector")
    ap.add_argument("--completar", action="append", default=[], metavar="CARPETA")
    ap.add_argument("--medir", action="store_true")
    args = ap.parse_args()
    settings = load_settings()
    engine = SpeciesEngine(settings)
    for f in map(Path, args.completar):
        records = detections_json.load(f / settings.output["detections_json"])
        if not records:
            print(f"Sin registros: {f}")
            return 1
        print(f"{f.name}: {fill(engine, f, records)} embeddings nuevos ·", memoria.sync(f, records))
    if args.medir:
        if not (memoria.ROOT / "memoria.db").exists():
            print("Aún no hay recortes en la memoria.")
            return 1
        m = parecidos.measure(engine.taxonomy())
        n = m["encuentros"] or 1
        print(f"Si los {m['encuentros']} encuentros confirmados llegaran nuevos, desde otra cámara: la primera sugerencia sería correcta en "
              f"{m['primera'] / n:.0%}, alguna de las tres en {m['alguna'] / n:.0%} y no habría sugerencia en {1 - m['con_sugerencia'] / n:.0%}.")
        for e in m["especies"]:
            print(f"  {e['primera']:5g} de {e['encuentros']:3} encuentros  {e['nombre']} ({e['especie']})")
        for r in parecidos.record():
            print(f"Identificados a mano en {r['campana']}: {r['recortes']} recortes; con sugerencia {r['con_sugerencia']}, la primera correcta "
                  f"en {r['primera']}, alguna en {r['alguna']}. SpeciesNet solo: {r['speciesnet']}.")
        return 0
    s = memoria.resumen(engine.taxonomy())
    print(f"{s['recortes']} recortes, {s['confirmados']} confirmados por una persona, {s['sirven']} sirven para entrenar "
          f"({s['repetidos']} repetidos; dudas: {s['dudas'] or 'ninguna'})")
    for d in s["camaras_con_lo_mismo"]:
        print(f"  Mismos recortes ({d['recortes']}) en: " + " y ".join(d["donde"]))
    for e in s["especies"]:
        print(f"  {e['recortes']:4} recortes {e['encuentros']:3} encuentros {e['camaras']:2} camaras  {e['nombre']} ({e['especie']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
