"""Diagnóstico reproducible con datos sintéticos, sin abrir campañas reales."""
import csv
import io
import sys
from statistics import median
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from test_ecology import _ds, _project, _row
from craix.ecology import effort, episodes, export, geo, metrics
from craix.pipeline import stage3


def campaign(folder, reviewers):
    project = _project(cams=("A",))
    geo.add_to_project(project, geo.make_record("EST-A", {"lat": 7.6, "lon": -74.8}, "x", "manual", 15))
    rows = []
    for i, name in enumerate(reviewers, 1):
        row = _row("A", "v.MOV", i, "Crax alberti", "2025-05-25T10:00:00", len(reviewers))
        row.update(revisor=name, fecha_revision="2025-05-27" if name == "Ana" else "2025-05-28")
        rows.append(row)
    ds = _ds(folder, rows, project)
    obs = ds.observations
    events = episodes.build(obs, project)["episodios"]
    work = effort.summary(project)
    rates = metrics.rates(events, work)
    blob, _ = export.camtrap_dp(ds, obs, events, project, work, {})
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        table = list(csv.DictReader(io.StringIO(z.read("observations.csv").decode("utf-8"))))
    methods = {r["observationLevel"]: r["classificationMethod"] for r in table}
    print(reviewers, len(obs), len(events), rates["dias"], rates["filas"][0]["tasa"],
          obs[0]["revisor"], obs[0]["fecha_revision"], methods, obs[0]["conteo_fuente"],
          events[0]["grupo_max_revisado"])


def read_error(folder):
    runner = SimpleNamespace(settings=SimpleNamespace(output={"detections_json": "test.json"}))
    for failure in (None, PermissionError("synthetic")):
        with patch.object(stage3.detections_json, "load", return_value=[], side_effect=failure):
            try:
                result = stage3.Stage3Runner._records(runner, folder)
            except Exception as exc:
                result = type(exc).__name__
            print("read", repr(failure), result)


if __name__ == "__main__":
    values = [1, 5]
    sample = [dict(id=str(n), taxon_clave="c", taxon="Crax alberti", grupo_max_revisado=n) for n in values]
    print("mediana", values, metrics.groups(sample)[0]["mediana"], "convencional", median(values))
    print("revisores | observaciones | eventos | dias | tasa | revisor | fecha | metodos | fuente | grupo")
    ai = "IA · Demo"
    with tempfile.TemporaryDirectory() as temp:
        for i, names in enumerate([[ai], ["Ana"], [""], ["Ana", ai], [ai, "Ana"]]):
            folder = Path(temp) / str(i)
            folder.mkdir()
            campaign(folder, names)
        read_error(Path(temp))
