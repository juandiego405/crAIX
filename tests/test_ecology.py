"""Pruebas de aceptacion del modulo de Analitica (conteos, episodios, esfuerzo, historia de deteccion)."""

import datetime as dt
import json
import os
from pathlib import Path

import pytest

from craix.config import load_settings
from craix.ecology import dataset as D
from craix.ecology import effort as E
from craix.ecology import episodes as P
from craix.ecology import metrics as M
from craix.ecology import store

# CSV ficticio con el formato de una entrega. Defina CRAIX_REF_CSV para probar con una de verdad (solo lectura).
REF = Path(os.environ.get("CRAIX_REF_CSV", Path(__file__).parent / "datos" / "identificacion_especies.csv"))


def _row(cam, video, animal, sci, when, count, estado="aceptado", nivel="especie", dur="10", tipo="video",
         primer=None, ultimo=None):
    gen, _, ep = sci.partition(" ")
    return {"camara": cam, "video": video, "ruta_video": f"C:\\x\\{cam}\\detected_videos\\{video}", "tipo": tipo,
            "fecha_hora_captura": when, "fuente_fecha": "metadata", "duracion_s": dur, "animal": str(animal),
            "recorte": f"{video}_a{animal}.jpg", "individuos_video": str(count), "estado": estado,
            "nombre_cientifico": sci, "genero": gen.lower(), "especie": ep, "nivel": nivel,
            "nombre_comun": sci, "pais": "COL", "revisor": "Ana", "fecha_revision": "2026-11-26 10:00:00",
            "_primer_cuadro": primer, "_ultimo_cuadro": ultimo}


def _project(cams=("A", "B"), tz="America/Bogota", dates=("2025-05-01 00:00", "2025-06-20 00:00"), stations=None):
    p = store.empty()
    p["proyecto"]["zona_horaria"] = tz
    for i, cam in enumerate(cams):
        eq = {"id": f"EQ-{cam}", "nombre": cam, "carpeta": cam}
        st = (stations or {}).get(cam, f"EST-{cam}")
        if not any(s["id"] == st for s in p["estaciones"]):
            p["estaciones"].append({"id": st, "nombre": st})
        p["equipos"].append(eq)
        p["despliegues"].append(store.new_deployment(eq["id"], estacion_id=st, instalacion=dates[0],
                                                     retiro=dates[1]))
        p["despliegues"][-1]["id"] = f"DSP-{cam}"
    return p


def _ds(tmp_path, rows, project):
    return D.build(tmp_path, load_settings(), rows, csv_source=Path("x.csv"), project=project)


# ------------------------------------------------------------------------------------- 1. CSV real
def test_reference_csv_counts_are_computed_not_hardcoded(tmp_path):
    before = REF.read_bytes()
    rows = D.read_crops_csv(REF)
    ds = _ds(tmp_path, rows, store.empty())
    assert REF.read_bytes() == before                                   # solo lectura
    assert len(ds.crops) == len(rows)                                    # recortes = filas, no individuos
    videos = {(r["camara"], r["video"]) for r in rows}
    assert len(ds.media) == len(videos)
    species = {r["nombre_cientifico"] for r in rows if r["nivel"] == "especie" and r["nombre_cientifico"]}
    inv = M.inventory(ds, ds.media, ds.observations)
    assert inv["n_especies"] == len(species)
    assert inv["recortes"] == len(rows) and inv["archivos_con_animales"] == len(videos)
    assert not ds.universo_completo
    if "CRAIX_REF_CSV" not in os.environ:
        assert (inv["n_especies"], inv["recortes"], inv["archivos_con_animales"]) == (4, 10, 6)      # el Roedor sin especie no suma


# ------------------------------------------------------------------------------------- 2-3. conteos
def test_six_crops_with_max_four_keep_both_values(tmp_path):
    rows = [_row("A", "05250012.MOV", i, "Pecari tajacu", "2025-05-25T10:57:59", 4) for i in range(1, 7)]
    ds = _ds(tmp_path, rows, _project())
    [o] = ds.observations
    assert (o["recortes"], o["recorridos"], o["conteo_taxon"]) == (6, 6, 4)
    ep = P.build(ds.observations, ds.project)["episodios"]
    assert len(ep) == 1 and ep[0]["grupo_max_revisado"] == 4             # no 6 x 4


def test_multispecies_video_does_not_assign_total_to_each_taxon(tmp_path):
    rows = [_row("A", "v1.MOV", 1, "Pecari tajacu", "2025-05-25T10:00:00", 3, primer=1, ultimo=50),
            _row("A", "v1.MOV", 2, "Pecari tajacu", "2025-05-25T10:00:00", 3, primer=10, ultimo=60),
            _row("A", "v1.MOV", 3, "Puma concolor", "2025-05-25T10:00:00", 3, primer=70, ultimo=90)]
    ds = _ds(tmp_path, rows, _project())
    by = {o["taxon"]: o for o in ds.observations}
    assert by["Pecari tajacu"]["conteo_taxon"] is None and by["Puma concolor"]["conteo_taxon"] is None
    assert by["Pecari tajacu"]["recorridos_solapados"] == 2 and by["Puma concolor"]["recorridos_solapados"] == 1
    assert by["Pecari tajacu"]["conteo_archivo"] == 3


def test_duplicate_crops_do_not_inflate_richness_or_events(tmp_path):
    rows = [_row("A", "v1.MOV", 1, "Pecari tajacu", "2025-05-25T10:00:00", 1)] * 3
    ds = _ds(tmp_path, rows, _project())
    assert len(ds.observations) == 1
    res = M.analyze(ds)
    assert res["inventario"]["n_especies"] == 1 and len(res["episodios"]["lista"]) == 1


def test_higher_rank_is_not_counted_as_species(tmp_path):
    rows = [_row("A", "v1.MOV", 1, "Pecari tajacu", "2025-05-25T10:00:00", 1),
            {**_row("A", "v2.MOV", 1, "", "2025-05-25T12:00:00", 1, nivel="familia"), "nombre_comun": "familia Gato"}]
    ds = _ds(tmp_path, rows, _project())
    inv = M.inventory(ds, ds.media, ds.observations)
    assert inv["n_especies"] == 1 and inv["taxones_por_rango"]["family"] == 1


# ------------------------------------------------------------------------------------- 4. episodios
def _obs(tmp_path, items, project=None):
    rows = [_row(cam, f"{cam}_{i}.MOV", 1, sp, when, 1, dur="0") for i, (cam, sp, when) in enumerate(items)]
    ds = _ds(tmp_path, rows, project or _project())
    return ds


def test_episode_never_merges_stations(tmp_path):
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-25T10:00:00"), ("A", "Pecari tajacu", "2025-05-25T10:20:00"),
                         ("B", "Pecari tajacu", "2025-05-25T10:25:00")])
    ep = P.build(ds.observations, ds.project)["episodios"]
    assert len(ep) == 2 and sorted(e["n_archivos"] for e in ep) == [1, 2]


def test_chained_vs_anchored_policy(tmp_path):
    ds = _obs(tmp_path, [("A", "Pecari tajacu", f"2025-05-25T10:{m:02d}:00") for m in (0, 20, 40)])
    assert len(P.build(ds.observations, ds.project, mode="encadenado")["episodios"]) == 1
    assert len(P.build(ds.observations, ds.project, mode="anclado")["episodios"]) == 2


def test_exact_threshold_starts_new_episode_and_other_species_does_not_break(tmp_path):
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-25T10:00:00"), ("A", "Puma concolor", "2025-05-25T10:10:00"),
                         ("A", "Pecari tajacu", "2025-05-25T10:29:59"), ("A", "Pecari tajacu", "2025-05-25T10:59:59")])
    ep = P.build(ds.observations, ds.project)["episodios"]
    pec = [e for e in ep if e["taxon"] == "Pecari tajacu"]
    assert len(pec) == 2                         # 10:00+10:29:59 juntos; 10:59:59 empieza otro (>= 30 min)
    assert len([e for e in ep if e["taxon"] == "Puma concolor"]) == 1


def test_overlapping_clips_chain_by_end(tmp_path):
    rows = [_row("A", "v1.MOV", 1, "Pecari tajacu", "2025-05-25T10:00:00", 1, dur="1800"),   # termina 10:30
            _row("A", "v2.MOV", 1, "Pecari tajacu", "2025-05-25T10:45:00", 1, dur="10")]     # 15 min despues del fin
    ds = _ds(tmp_path, rows, _project())
    assert len(P.build(ds.observations, ds.project)["episodios"]) == 1


def test_failure_breaks_episode(tmp_path):
    proj = _project()
    proj["fallas"].append({"id": "F1", "despliegue_id": "DSP-A", "inicio": "2025-05-25 10:05", "fin": "2025-05-25 10:10"})
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-25T10:00:00"), ("A", "Pecari tajacu", "2025-05-25T10:20:00")],
              proj)
    assert len(P.build(ds.observations, ds.project)["episodios"]) == 2


def test_timezone_is_from_project_not_computer(tmp_path):
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-25T10:00:00")])
    assert ds.observations[0]["inicio"].endswith("-05:00")
    proj = _project(tz=None)
    ds2 = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-25T10:00:00")], proj)
    assert not ds2.observations[0]["zona_ok"] and "+" not in ds2.observations[0]["inicio"][10:]


def test_paired_cameras_merge_only_when_station_says_so(tmp_path):
    proj = _project(stations={"A": "EST-1", "B": "EST-1"})
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-25T10:00:00"), ("B", "Pecari tajacu", "2025-05-25T10:05:00")],
              proj)
    assert len(P.build(ds.observations, ds.project)["episodios"]) == 2
    proj["estaciones"][0]["integrar_pareadas"] = True
    ep = P.build(ds.observations, proj)["episodios"]
    assert len(ep) == 1 and ep[0]["camaras"] == ["A", "B"]


def test_episode_ids_reproducible(tmp_path):
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-25T10:00:00")])
    a = P.build(ds.observations, ds.project)["episodios"][0]["id"]
    b = P.build(ds.observations, ds.project)["episodios"][0]["id"]
    c = P.build(ds.observations, ds.project, threshold_min=60)["episodios"][0]["id"]
    assert a == b and a != c and ds.observations[0]["id"].startswith("OBS-")


# ------------------------------------------------------------------------------------- 5. esfuerzo
def test_ten_events_in_fifty_camera_days_is_twenty():
    assert E.detection_rate(10, 50) == 20.0
    assert E.detection_rate(10, 0) is None and E.detection_rate(10, None) is None


def test_effort_from_deployments_minus_failures_and_paired_not_duplicated():
    p = _project(cams=("A", "B"), stations={"A": "EST-1", "B": "EST-1"}, dates=("2025-05-01 00:00", "2025-05-11 00:00"))
    p["fallas"].append({"id": "F", "despliegue_id": "DSP-A", "inicio": "2025-05-03 00:00", "fin": "2025-05-04 00:00"})
    s = E.summary(p)
    assert s["dias_camara"] == 19.0                  # 10 + 9
    assert s["dias_estacion"] == 10.0                # union: la camara B cubre la falla de A


def test_no_dates_means_not_calculable_never_zero():
    p = store.empty()
    p["equipos"].append({"id": "EQ-A", "carpeta": "A"})
    p["despliegues"].append(store.new_deployment("EQ-A", provisional=True))
    s = E.summary(p)
    assert s["dias_camara"] is None and not s["calculable"] and s["pendientes"]
    r = M.rates([], s)
    assert not r["calculable"] and "instalación" in r["falta"]


def test_detection_history_uses_na_without_effort_or_review(tmp_path):
    p = _project(cams=("A",), dates=("2025-05-01 00:00", "2025-05-03 00:00"))
    p["politicas"]["ocasion"]["inicio"] = "2025-05-01 00:00"
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-01T10:00:00")], p)
    s = E.summary(p)
    act = s["_act"]
    # dia 1: deteccion; dia 2: esfuerzo y nada pendiente -> 0
    h = E.detection_history(p, act, ds.observations, ds.media, ["pecari tajacu"])
    vals = [c["valor"] for c in h["celdas"]]
    assert vals == [1, 0]
    # un archivo pendiente el dia 2 -> NA
    ds.media.append({"id": "MED-X", "estacion_id": "EST-A", "_inicio": ds.observations[0]["_inicio"] + dt.timedelta(days=1),
                     "revision": "pendiente"})
    h = E.detection_history(p, act, ds.observations, ds.media, ["pecari tajacu"])
    assert [c["valor"] for c in h["celdas"]] == [1, None]
    # fuera del despliegue no hay ocasiones con esfuerzo
    p2 = _project(cams=("A",), dates=("2025-05-01 00:00", "2025-05-02 00:00"))
    p2["fallas"].append({"id": "F", "despliegue_id": "DSP-A", "inicio": "2025-05-01 00:00", "fin": "2025-05-02 00:00"})
    s2 = E.summary(p2)
    h2 = E.detection_history(p2, s2["_act"], [], [], ["x"])
    assert all(c["valor"] is None for c in h2["celdas"])


def test_community_needs_comparable_units_and_uses_incidence(tmp_path):
    p = _project(cams=("A", "B"), dates=("2025-05-01 00:00", "2025-05-03 00:00"))
    p["politicas"]["ocasion"]["inicio"] = "2025-05-01 00:00"
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-01T10:00:00"), ("A", "Pecari tajacu", "2025-05-01T10:01:00"),
                         ("B", "Puma concolor", "2025-05-02T10:00:00")], p)
    assert not M.analyze(ds)["comunidad"]["calculable"]       # de un CSV de recortes no se conocen los archivos vacios
    ds.universo_completo = True
    res = M.analyze(ds)
    c = res["comunidad"]
    assert c["calculable"] and c["T"] == 4 and c["riqueza_observada"] == 2
    assert c["frecuencias"] == {"Pecari tajacu": 1, "Puma concolor": 1}      # incidencias, no fotos
    assert c["hill"]["q0"] == 2 and abs(c["hill"]["q2"] - 2.0) < 1e-9


def test_store_backups_and_restore(tmp_path):
    d = store.load(tmp_path)
    d["proyecto"]["nombre"] = "uno"
    store.save(tmp_path, d, "primero")
    d["proyecto"]["nombre"] = "dos"
    store.save(tmp_path, d, "segundo")
    b = store.backups(tmp_path)
    assert len(b) == 1
    store.restore(tmp_path, b[0])
    assert store.load(tmp_path)["proyecto"]["nombre"] == "uno"


def test_moving_camera_creates_new_deployment_and_keeps_history(tmp_path):
    p = _project(cams=("A",), dates=("2025-05-01 00:00", "2025-05-10 00:00"))
    p["estaciones"].append({"id": "EST-Z", "nombre": "Z"})
    store.upsert(p, "despliegues", {"equipo_id": "EQ-A", "estacion_id": "EST-Z", "instalacion": "2025-05-10 00:00",
                                    "retiro": "2025-05-20 00:00"})
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-05T10:00:00"), ("A", "Pecari tajacu", "2025-05-15T10:00:00")], p)
    by = sorted((o["inicio"][:10], o["estacion_id"]) for o in ds.observations)
    assert by == [("2025-05-05", "EST-A"), ("2025-05-15", "EST-Z")]
    with pytest.raises(ValueError):          # el mismo equipo no puede estar en dos sitios a la vez
        store.upsert(p, "despliegues", {"equipo_id": "EQ-A", "estacion_id": "EST-A", "instalacion": "2025-05-12 00:00",
                                        "retiro": "2025-05-14 00:00"})


# ------------------------------------------------------------------------------------- 6. coordenadas
from craix.ecology import geo as G


def test_dd_dms_ddm_converge_and_west_is_negative():
    dd = G.from_geographic("4.609722", "-74.081667")
    dms = G.from_geographic("4°36'35\"N", "74°4'54\"O")
    ddm = G.from_geographic("4 36.5833 N", "74 04.9 W")
    comma = G.from_geographic("4,609722", "-74,081667")
    for c in (dms, ddm, comma):
        assert abs(c["lat"] - dd["lat"]) < 1e-4 and abs(c["lon"] - dd["lon"]) < 1e-4
    assert dms["lon"] < 0 and dms["formato"] == "DMS"


def test_ambiguous_and_invalid_coordinates_are_blocked():
    with pytest.raises(G.GeoError):
        G.from_projected("500000", "500000")                        # UTM sin zona
    with pytest.raises(G.GeoError):
        G.from_projected("500000", "500000", utm_zone=18)           # sin hemisferio ni datum
    with pytest.raises(G.GeoError):
        G.parse_one("-74 E", "lon")                                  # signo contra hemisferio
    with pytest.raises(G.GeoError):
        G.parse_one("4 N", "lon")
    with pytest.raises(G.GeoError):
        G.check(0.0, 0.0)                                            # nunca 0,0
    with pytest.raises(G.GeoError):
        G.split_pair("4,6,74,08")
    assert G.split_pair("4,6; -74,08") == ("4,6", " -74,08")
    assert G.check(4.6, 74.08)                                       # fuera de Colombia: aviso (signo)


def test_epsg_9377_control_point_and_axis_order():
    pytest.importorskip("pyproj")
    c = G.from_projected("5000000", "2000000", epsg=9377)           # origen de MAGNA-SIRGAS / Origen Nacional
    assert abs(c["lat"] - 4.0) < 1e-6 and abs(c["lon"] + 73.0) < 1e-6
    u = G.from_projected("500000", "0", utm_zone=18, hemisphere="N", datum="WGS84")
    assert abs(u["lat"]) < 1e-6 and abs(u["lon"] + 75.0) < 1e-6     # meridiano central de la zona 18


def test_geojson_order_and_conflict_not_overwritten(tmp_path):
    f = tmp_path / "p.geojson"
    f.write_text('{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"name":"E1"},'
                 '"geometry":{"type":"Point","coordinates":[-74.08,4.6]}}]}', encoding="utf-8")
    [p] = G.read_points(f)
    r = G.resolve_point(p)
    assert r["ok"] and r["lat"] == 4.6 and r["lon"] == -74.08
    proj = store.empty()
    G.add_to_project(proj, G.make_record("EST-1", r, "a", "manual", 10))
    rec = G.add_to_project(proj, G.make_record("EST-1", {"lat": 4.7, "lon": -74.08}, "b", "manual", 10))
    assert rec["estado"] == "conflicto" and proj["georreferencias"][0]["lat"] == 4.6


# ------------------------------------------------------------------------------------- 7. fuentes externas
from craix.ecology import taxa as T


def _gbif(usage, mt="EXACT", accepted=None, alts=()):
    r = {"usage": usage, "diagnostics": {"matchType": mt, "confidence": 99,
                                         "alternatives": [{"usage": a, "diagnostics": {"matchType": "EXACT"}} for a in alts]},
         "classification": [{"rank": "FAMILY", "name": "Felidae"}]}
    if accepted:
        r["acceptedUsage"] = accepted
        r["synonym"] = True
    return r


def test_gbif_synonym_homonym_higher_rank_and_network_error():
    syn = T.gbif_match("Felis concolor", "species", {}, fetch=lambda u, h=None: _gbif(
        {"key": "1", "name": "Felis concolor L.", "canonicalName": "Felis concolor", "rank": "SPECIES", "status": "SYNONYM"},
        accepted={"key": "2", "name": "Puma concolor (L.)", "canonicalName": "Puma concolor", "rank": "SPECIES"}))
    assert syn["estado"] == "resuelto" and syn["sinonimo"] and syn["aceptado"]["canonico"] == "Puma concolor"
    assert syn["verbatim"] == "Felis concolor"
    hom = T.gbif_match("Aus bus", "species", {}, fetch=lambda u, h=None: _gbif(
        {"key": "1", "name": "Aus bus A.", "canonicalName": "Aus bus", "rank": "SPECIES"},
        alts=[{"key": "9", "name": "Aus bus B.", "rank": "SPECIES"}]))
    assert hom["estado"] == "ambiguo" and "posible homónimo" in hom["motivos"]
    hi = T.gbif_match("Aus zzz", "species", {}, fetch=lambda u, h=None: _gbif(
        {"key": "5", "name": "Aus", "canonicalName": "Aus", "rank": "GENUS"}, mt="HIGHERRANK"))
    assert hi["estado"] == "ambiguo"
    fz = T.gbif_match("Pecari tajacuu", "species", {}, fetch=lambda u, h=None: _gbif(
        {"key": "5", "name": "Pecari tajacu", "canonicalName": "Pecari tajacu", "rank": "SPECIES"}, mt="FUZZY"))
    assert fz["estado"] == "ambiguo"

    def boom(u, h=None):
        raise OSError("sin red")
    err = T.gbif_match("Puma concolor", "species", {}, fetch=boom)
    assert err["estado"] == "error" and "categoria" not in err


class _S:
    def __init__(self, uicn=None):
        self.raw = {"analitica": {"uicn": uicn or {}, "species_plus": {}}}

    def section(self, n):
        return self.raw[n]


def test_sources_never_turn_errors_into_lc_or_ne(tmp_path, monkeypatch):
    monkeypatch.delenv("IUCN_API_TOKEN", raising=False)
    assert T.iucn_lookup("Puma concolor", _S())["estado"] == "fuente no configurada"
    monkeypatch.setenv("IUCN_API_TOKEN", "x")
    assert T.iucn_lookup("Puma concolor", _S())["estado"] == "fuente no configurada"     # falta licencia
    s = _S({"licencia_confirmada": True})

    def boom(u, h=None):
        raise OSError("caida")
    e = T.iucn_lookup("Puma concolor", s, fetch=boom)
    assert e["estado"] == "error" and "categoria" not in e
    none = T.iucn_lookup("Puma concolor", s, fetch=lambda u, h=None: {"assessments": []})
    assert none["estado"] == "sin evaluación global" and "categoria" not in none
    ok = T.iucn_lookup("Puma concolor", s, fetch=lambda u, h=None: {"assessments": [
        {"assessment_id": 1, "year_published": "2015", "latest": False, "red_list_category_code": "LC", "scopes": [{"code": "1"}]},
        {"assessment_id": 2, "year_published": "2025", "latest": True, "red_list_category_code": "LC", "scopes": [{"code": "1"}]},
        {"assessment_id": 3, "year_published": "2026", "latest": True, "red_list_category_code": "EN", "scopes": [{"code": "2"}]}]})
    assert ok["categoria"] == "LC" and ok["id_evaluacion"] == 2           # alcance global, no la mas reciente de otra region


def _dwca(rows):
    import io, zipfile
    meta = ('<archive xmlns="http://rs.tdwg.org/dwc/text/"><core rowType="http://rs.tdwg.org/dwc/terms/Taxon" '
            'fieldsTerminatedBy="\\t" ignoreHeaderLines="1"><files><location>taxon.txt</location></files><id index="0"/>'
            '<field index="1" term="http://rs.tdwg.org/dwc/terms/scientificName"/></core>'
            '<extension rowType="http://rs.gbif.org/terms/1.0/Distribution" fieldsTerminatedBy="\\t" ignoreHeaderLines="1">'
            '<files><location>distribution.txt</location></files><coreid index="0"/>'
            '<field index="1" term="http://iucn.org/terms/threatStatus"/></extension></archive>')
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("meta.xml", meta)
        z.writestr("taxon.txt", "id\tscientificName\n" + "\n".join(f"{i}\t{n}" for i, (n, _) in enumerate(rows)))
        z.writestr("distribution.txt", "id\tthreatStatus\n" + "\n".join(f"{i}\t{c}" for i, (_, c) in enumerate(rows)))
    return b.getvalue()


def test_national_list_differs_from_global_and_not_found_is_not_lc(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "_mads_dir", lambda: tmp_path / "mads")
    T.mads_install(_dwca([("Tapirus terrestris (Linnaeus, 1758)", "VU"), ("Puma concolor", "EN")]),
                   "https://x/archive.do?r=a&v=1.2")
    assert T.mads_lookup(["Puma concolor"])["categoria"] == "EN"         # nacional EN aunque la global sea LC
    nf = T.mads_lookup(["Pecari tajacu"])
    assert nf["estado"].startswith("no encontrada") and "categoria" not in nf
    rec = {"actualizado": "2020-01-01T00:00:00", "evaluaciones": [{"fuente": "Lista nacional MADS", "version": "1.1"}]}
    assert T.cache_state(rec) == "versión cambió"
    rec["evaluaciones"][0]["version"] = "1.2"
    assert T.cache_state(rec) == "caché desactualizada"
    assert T.cache_state({}) == "pendiente"


def test_family_level_record_gets_no_species_category(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "_mads_dir", lambda: tmp_path / "mads")
    t = [{"taxon_clave": "family:gato", "taxon": "familia Gato", "rango": "family", "nombre_cientifico": ""}]
    data = T.refresh(tmp_path, t, _S(), fetch=lambda u, h=None: {})
    ev = data["taxones"]["family:gato"]["evaluaciones"]
    assert ev[0]["estado"] == "no aplica"


# ------------------------------------------------------------------------------------- 8. exportacion
from craix.ecology import export as X


def _export_fixture(tmp_path):
    p = _project(cams=("A",))
    p["proyecto"]["responsables_campo"] = ["Equipo de campo"]
    G.add_to_project(p, G.make_record("EST-A", {"lat": 7.6, "lon": -74.8}, "x", "manual", 15))
    rows = [_row("A", "05250012.MOV", i, "Puma concolor", "2025-05-25T10:57:59", 4) for i in range(1, 7)]
    rows += [_row("A", "v2.MOV", 1, "Pecari tajacu", "2025-05-26T08:00:00", 2),
             _row("A", "v2.MOV", 2, "Puma concolor", "2025-05-26T08:00:00", 2)]
    ds = _ds(tmp_path, rows, p)
    ep = P.build(ds.observations, p)
    return ds, p, ep


def test_occurrence_mapping_country_epithet_dates_and_counts(tmp_path):
    ds, p, ep = _export_fixture(tmp_path)
    occ = X.occurrences(ds, ds.observations, ep["episodios"], p, {})
    assert len(occ) == 3                                             # 2 eventos de puma + 1 de pecari, no 8 recortes
    puma = [r for r in occ if r["scientificName"] == "Puma concolor"]
    first = min(puma, key=lambda r: r["eventDate"])
    assert first["countryCode"] == "CO" and first["country"] == "Colombia"
    assert first["specificEpithet"] == "concolor" and first["genus"] == "Puma"
    assert first["eventDate"] == "2025-05-25T10:57:59-05:00"         # captura, no fecha de revision
    assert first["dateIdentified"].startswith("2026-11-26")
    assert first["individualCount"] == 4                             # una ocurrencia con 4, no seis
    assert first["recordedBy"] == "Equipo de campo" and first["identifiedBy"] == "Ana"
    assert first["basisOfRecord"] == "MachineObservation" and first["eventID"] == "DSP-A"
    multi = [r for r in occ if r["eventDate"].startswith("2025-05-26")]
    assert all(r["individualCount"] == "" for r in multi)            # multiespecie: pendiente, no 2 a cada uno
    again = X.occurrences(ds, ds.observations, P.build(ds.observations, p)["episodios"], p, {})
    assert sorted(r["occurrenceID"] for r in occ) == sorted(r["occurrenceID"] for r in again)
    assert all(not str(r.get("associatedMedia", "")).startswith("C:") for r in occ)
    gen = X.occurrences(ds, ds.observations, ep["episodios"], p, {}, generalize=0.1)
    assert gen[0]["informationWithheld"] and gen[0]["decimalLatitude"] == 7.6


def test_dwca_and_camtrap_roundtrip(tmp_path):
    ds, p, ep = _export_fixture(tmp_path)
    es = E.summary(p)
    occ = X.occurrences(ds, ds.observations, ep["episodios"], p, {})
    evs = X.events(p, es)
    assert evs[0]["sampleSizeUnit"] == "días-cámara" and evs[0]["eventDate"].count("/") == 1
    blob = X.build_dwca(evs, occ, p, {"version_datos": "t", "politica": ep["politica"]})
    v = X.verify_dwca(blob)
    assert v["ok"], v["problemas"]
    import io, zipfile
    z = zipfile.ZipFile(io.BytesIO(blob))
    occ_lines = z.read("occurrence.txt").decode().strip().split("\n")
    assert len(occ_lines) == 1 + len(occ)
    cblob, info = X.camtrap_dp(ds, ds.observations, ep["episodios"], p, es, {})
    cv = X.verify_camtrap(cblob)
    assert cv["ok"], cv["problemas"]
    assert info["despliegues"] == 1 and not info["bloqueantes"]


def test_camtrap_blocks_without_coordinates_or_timezone(tmp_path):
    ds, p, ep = _export_fixture(tmp_path)
    p["georreferencias"].clear()
    _, info = X.camtrap_dp(ds, ds.observations, ep["episodios"], p, E.summary(p), {})
    assert info["despliegues"] == 0 and info["bloqueantes"]


def test_template_headers_are_read_from_the_real_file(tmp_path):
    from craix.storage.tables import to_xlsx_book
    blob = to_xlsx_book([("Instrucciones", ["Leer"], [["x"]]),
                         ("Registros", ["occurrenceID", "basisOfRecord", "eventDate", "scientificName", "countryCode"], [])])
    prof = X.read_template(blob, "Plantilla_RB_v4.1.xlsx")
    assert list(prof["hojas"]) == ["Registros"]
    assert prof["hojas"]["Registros"]["columnas"]["A"] == "occurrenceID"
    v = X.validate([{"occurrenceID": "1"}], X.REQUIRED_OCC, "occurrenceID", "occ")
    assert v["errores"] and v["estado"] != "validado localmente (perfil crAIX)"


def test_official_template_is_filled_in_place(tmp_path, monkeypatch):
    openpyxl = pytest.importorskip("openpyxl")
    from craix.storage.tables import to_xlsx_book
    monkeypatch.setattr(X, "_templates_dir", lambda: tmp_path / "tpl")
    blob = to_xlsx_book([("Registros", ["occurrenceID", "basisOfRecord", "eventDate", "scientificName", "campoSiB"], [])])
    X.install_template(blob, "RB_v4.1.xlsx", "registros")
    prof = X.templates()["registros"]
    out, how = X.fill_template(prof, {"Registros": [{"occurrenceID": "o1", "basisOfRecord": "MachineObservation",
                                                     "scientificName": "Puma concolor", "noExiste": "x"}]})
    import io
    ws = openpyxl.load_workbook(io.BytesIO(out))["Registros"]
    assert how == "plantilla oficial diligenciada"
    assert [c.value for c in ws[2]][:4] == ["o1", "MachineObservation", None, "Puma concolor"]
    assert ws["E1"].value == "campoSiB"                            # encabezados de la plantilla intactos


def test_api_endpoints_smoke(tmp_path):
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    (tmp_path / "CAM1").mkdir()
    client = TestClient(create_app(load_settings()))
    r = client.post("/api/eco/analyze", json={"data_folder": str(tmp_path)})
    assert r.status_code == 200 and r.json()["inventario"]["equipos"] == 1
    assert r.json()["esfuerzo"]["dias_camara"] is None
    pj = client.post("/api/eco/project", json={"data_folder": str(tmp_path)}).json()["proyecto"]
    st = client.post("/api/eco/entity", json={"data_folder": str(tmp_path), "tipo": "estaciones",
                                              "valores": {"nombre": "E1"}}).json()
    bad = client.post("/api/eco/georef", json={"data_folder": str(tmp_path), "estacion_id": st["id"],
                                               "valores": {"x": "500000", "y": "500000"}})
    assert bad.status_code == 400 and "UTM" in bad.json()["detail"]
    ok = client.post("/api/eco/georef", json={"data_folder": str(tmp_path), "estacion_id": st["id"],
                                              "valores": {"par": "7.6; -74.8"}}).json()
    assert ok["estado"] == "confirmada"
    m = client.post("/api/eco/map", json={"data_folder": str(tmp_path)}).json()
    assert m["puntos"][0]["lat"] == 7.6
    assert {b["id"] for b in m["bases"]} >= {"satelital", "mapa"}               # mapas base abiertos
    assert all("CC BY" in b["licencia"] or "ODbL" in b["licencia"] for b in m["bases"][:2])
    cam = m["camaras"][0]
    assert cam["estado"] == "pendiente" and cam["estacion_id"] is None         # E1 no esta asignada al equipo
    placed = client.post("/api/eco/place", json={"data_folder": str(tmp_path), "id": cam["equipo_id"], "nombre": "Quebrada",
                                                 "valores": {"lat": "7.61", "lon": "-74.81", "fuente": "punto en mapa"}}).json()
    assert placed["estado"] == "confirmada"
    cam = client.post("/api/eco/map", json={"data_folder": str(tmp_path)}).json()["camaras"][0]
    assert cam["estado"] == "ubicada" and cam["estacion"] == "Quebrada" and not cam["periodo_completo"]
    moved = client.post("/api/eco/georef", json={"data_folder": str(tmp_path), "estacion_id": cam["estacion_id"],
                                                 "valores": {"lat": "7.70", "lon": "-74.81", "reemplazar": True}}).json()
    assert moved["estado"] == "confirmada"                                      # edicion explicita, historial conservado
    pv = client.post("/api/eco/export/preview", json={"data_folder": str(tmp_path), "tipo": "registros"}).json()
    assert pv["estado"] == "sin registros" and pv["filas"] == 0
    dep = pj["despliegues"][0]
    r = client.post("/api/eco/entity", json={"data_folder": str(tmp_path), "tipo": "despliegues",
                                             "valores": {"id": dep["id"], "equipo_id": dep["equipo_id"],
                                                         "instalacion": "2025-05-02", "retiro": "2025-05-01"}})
    assert r.status_code == 400                                       # retiro antes de instalacion
    e = client.post("/api/eco/export", json={"data_folder": str(tmp_path), "tipo": "dwca"}).json()
    assert e["verificacion"]["ok"]
    assert client.get("/api/eco/file", params={"data_folder": str(tmp_path), "path": "../../etc/passwd"}).status_code == 404



def test_taxa_by_rank_counts_unique_taxa_not_observations(tmp_path):
    rows = [_row("A", f"v{i}.MOV", 1, "Pecari tajacu", f"2025-05-25T1{i}:00:00", 1) for i in range(3)]
    ds = _ds(tmp_path, rows, _project())
    inv = M.inventory(ds, ds.media, ds.observations)
    assert inv["taxones_por_rango"] == {"species": 1} and inv["observaciones_por_rango"] == {"species": 3}


def test_community_not_calculable_is_not_zero_richness(tmp_path):
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-25T10:00:00")], _project(dates=(None, None)))
    c = M.analyze(ds)["comunidad"]
    assert not c["calculable"] and c["riqueza_observada"] is None and c["especies_en_registros"] == ["Pecari tajacu"]


def test_camera_filter_keeps_numerator_and_denominator_aligned(tmp_path):
    p = _project(cams=("A", "B"), dates=("2025-05-01 00:00", "2025-05-11 00:00"))
    ds = _obs(tmp_path, [("A", "Pecari tajacu", "2025-05-02T10:00:00"), ("B", "Pecari tajacu", "2025-05-03T10:00:00")], p)
    r = M.analyze(ds, {"camaras": ["A"]})
    assert r["esfuerzo"]["dias_camara"] == 10.0 and r["tasas"]["filas"][0]["eventos"] == 1
    assert r["tasas"]["filas"][0]["tasa"] == 10.0


def test_export_preview_groups_missing_by_fix(tmp_path):
    ds, p, ep = _export_fixture(tmp_path)
    occ = X.occurrences(ds, ds.observations, ep["episodios"], p, {})
    v = X.validate(occ, X.REQUIRED_OCC, "occurrenceID", "occ")
    assert not v["errores"]                                       # obligatorios GBIF completos
    groups = {g["accion"]: g for g in X.fix_groups(v)}
    assert groups["conteo"]["nivel"] == "advertencia" and groups["conteo"]["registros"] == 2
    p["proyecto"]["zona_horaria"] = None
    for d in p["despliegues"]:
        d["zona_horaria"] = None
    ds2 = _ds(tmp_path, [_row("A", "x.MOV", 1, "Puma concolor", "2025-05-25T10:00:00", 1)], p)
    occ2 = X.occurrences(ds2, ds2.observations, P.build(ds2.observations, p)["episodios"], p, {})
    g2 = X.fix_groups(X.validate(occ2, X.REQUIRED_OCC, "occurrenceID", "occ"))
    assert g2[0]["accion"] == "zona" and g2[0]["nivel"] == "bloqueante"


def test_coordinate_template_roundtrip_creates_stations(tmp_path):
    """Plantilla por camara -> se llena con coma decimal y DMS -> importa y crea la estacion de cada camara."""
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    for c in ("OTMIN046", "OTMIN047"):
        (tmp_path / c).mkdir()
    client = TestClient(create_app(load_settings()))
    csv_text = client.get("/api/eco/georef/template", params={"data_folder": str(tmp_path)}).content.decode("utf-8-sig")
    assert csv_text.splitlines()[0] == "camara;estacion;latitud;longitud;incertidumbre_m;notas"
    assert "OTMIN046;" in csv_text and "OTMIN047;" in csv_text
    filled = ("camara;estacion;latitud;longitud;incertidumbre_m;notas\n"
              "OTMIN046;Quebrada norte;7,6027;-74,8083;15;\n"
              "OTMIN047;;7°36'10\"N;74°48'30\"O;;\n")
    import base64
    r = client.post("/api/eco/georef/import", json={"data_folder": str(tmp_path), "nombre": "coords.csv",
                                                     "archivo_b64": base64.b64encode(filled.encode()).decode()}).json()
    p46, p47 = r["puntos"]
    assert p46["ok"] and p46["lat"] == 7.6027 and p46["lon"] == -74.8083 and p46["estacion_nueva"] == "Quebrada norte"
    assert p47["ok"] and p47["lon"] < 0 and p47["estacion_nueva"] == "OTMIN047"
    for p in (p46, p47):
        client.post("/api/eco/place", json={"data_folder": str(tmp_path), "id": p["equipo_id"], "nombre": p["estacion_nueva"],
                                            "valores": {"lat": str(p["lat"]), "lon": str(p["lon"]), "fuente": "importación"}})
    cams = client.post("/api/eco/map", json={"data_folder": str(tmp_path)}).json()["camaras"]
    assert {c["estacion"] for c in cams} == {"Quebrada norte", "OTMIN047"} and all(c["estado"] == "ubicada" for c in cams)


def test_media_boxes_label_each_animal_and_unprocessed_has_none(tmp_path):
    """El visor de Analitica dibuja el recuadro de cada animal con su especie: revisada (verificada) o
    prediccion del modelo (sin verificar). Un archivo sin procesar no inventa recuadros."""
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    from PIL import Image
    cam = tmp_path / "OTMIN046"
    (cam / "detected_images").mkdir(parents=True)
    img = cam / "detected_images" / "0001.JPG"
    Image.new("RGB", (64, 48), "gray").save(img)
    Image.new("RGB", (64, 48), "gray").save(cam / "0002.JPG")          # sin procesar (raiz de la camara)
    puma = "aaaa;mammalia;carnivora;felidae;puma;concolor;puma"
    paca = "bbbb;mammalia;rodentia;cuniculidae;cuniculus;paca;guagua"
    rec = {"media_type": "imagen", "video_filepath": str(img), "animales": [
        {"animal_id": 1, "megadetector_bbox": [0.1, 0.1, 0.3, 0.3], "frame_number": 1, "trayectoria": [],
         "identificacion": {"modelo": {"etiqueta": paca}, "revision": {"etiqueta": puma, "decision": "corregido"}}},
        {"animal_id": 2, "megadetector_bbox": [0.5, 0.5, 0.2, 0.2], "frame_number": 1, "trayectoria": [],
         "identificacion": {"modelo": {"etiqueta": paca}}}]}
    (tmp_path / "video_detections.json").write_text(json.dumps([rec]), encoding="utf-8")
    client = TestClient(create_app(load_settings()))
    a = client.post("/api/eco/analyze", json={"data_folder": str(tmp_path)}).json()
    assert a["inventario"]["archivos"] == 2
    from craix.ecology.dataset import media_id
    b = client.get("/api/eco/media/boxes", params={"data_folder": str(tmp_path), "id": media_id("OTMIN046", "0001.JPG")}).json()
    an = {x["id"]: x for x in b["animales"]}
    assert an[1]["verificado"] and "puma" in an[1]["nombre"].lower() and an[1]["bbox"] == [0.1, 0.1, 0.3, 0.3]
    assert not an[2]["verificado"] and an[2]["estado"] == "prediccion" and "guagua" in an[2]["nombre"].lower()
    raw = client.get("/api/eco/media/boxes", params={"data_folder": str(tmp_path), "id": media_id("OTMIN046", "0002.JPG")}).json()
    assert raw["resultado"] == "sin procesar" and raw["animales"] == []
    assert client.get("/api/eco/media/boxes", params={"data_folder": str(tmp_path), "id": "MED-x"}).status_code == 404


def test_own_base_layer_is_validated_and_listed_first(tmp_path):
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    (tmp_path / "CAM1").mkdir()
    client = TestClient(create_app(load_settings()))
    put = lambda v: client.post("/api/eco/entity", json={"data_folder": str(tmp_path), "tipo": "proyecto", "valores": {"capa_propia": v}})
    assert put({"tipo": "xyz", "url": "ftp://x/{z}/{x}/{y}.png"}).status_code == 400
    assert put({"tipo": "xyz", "url": "https://x/teselas.png"}).status_code == 400            # sin {z}/{x}/{y}
    assert put({"tipo": "wms", "url": "https://x/wms"}).status_code == 400                    # WMS sin capas
    assert put({"nombre": "Dron 2025", "tipo": "xyz", "url": "https://x/{z}/{x}/{y}.png", "max_zoom": "99"}).status_code == 200
    bases = client.post("/api/eco/map", json={"data_folder": str(tmp_path)}).json()["bases"]
    assert bases[0]["id"] == "propia" and bases[0]["nombre"] == "Dron 2025" and bases[0]["max_zoom"] == 22
    sat = next(b for b in bases if b["id"] == "satelital")
    assert sat["max_native_zoom"] == 14 and sat["resolucion_m"] == 10                        # 10 m: se avisa al acercar
    assert put(None).status_code == 200
    assert "propia" not in {b["id"] for b in client.post("/api/eco/map", json={"data_folder": str(tmp_path)}).json()["bases"]}


def test_import_replaces_current_coordinate_and_clears_conflicts(tmp_path):
    """Importar la plantilla sobre camaras que ya tenian coordenada (y conflictos acumulados) la reemplaza si la
    persona lo marca; si no, queda en conflicto. La coordenada con coma decimal se lee igual que con punto."""
    from craix.ecology.service import EcologyService
    for c in ("OTMIN046", "OTMIN050"):
        (tmp_path / c).mkdir()
    svc = EcologyService(load_settings(), None, None)
    data = store.load(tmp_path)
    store.ensure_equipment(tmp_path, data)
    store.save(tmp_path, data, "equipos", "t")
    eq = {e["carpeta"]: e["id"] for e in store.load(tmp_path)["equipos"]}
    first = svc.place_camera(tmp_path, eq["OTMIN046"], "OTMIN046", {"lat": "7.598", "lon": "-74.8"}, "t")
    st = first["estacion_id"]
    svc.add_georef(tmp_path, st, {"lat": "7.7", "lon": "-74.9"}, "t")          # conflicto acumulado
    csv = tmp_path / "t.csv"
    csv.write_text("﻿camara;estacion;latitud;longitud;incertidumbre_m;notas\r\n"
                   "OTMIN046;;7,6015;-74,797;;\r\nOTMIN050;;7,611;-74,788;15;\r\nOTMIN051;;76015;-74797;;\r\n", encoding="utf-8")
    pts = {p["camara"]: p for p in svc.import_points(tmp_path, csv, "t.csv")["puntos"]}
    assert pts["OTMIN046"]["estacion_id"] == st and pts["OTMIN046"]["actual"] == {"lat": 7.598, "lon": -74.8}
    assert pts["OTMIN046"]["conflictos_abiertos"] == 1 and pts["OTMIN046"]["lat"] == 7.6015
    assert pts["OTMIN050"]["equipo_id"] == eq["OTMIN050"] and not pts["OTMIN050"].get("actual")
    assert not pts["OTMIN051"]["ok"] and "coma" in pts["OTMIN051"]["error"]                 # Excel quito la coma
    g = svc.add_georef(tmp_path, st, {"lat": "7.6015", "lon": "-74.797", "fuente": "importación", "reemplazar": True}, "t")
    assert g["estado"] == "confirmada"
    geos = [x for x in store.load(tmp_path)["georreferencias"] if x["estacion_id"] == st]
    assert [x["estado"] for x in geos].count("confirmada") == 1 and not any(x["estado"] == "conflicto" for x in geos)
    again = {p["camara"]: p for p in svc.import_points(tmp_path, csv, "t.csv")["puntos"]}
    assert again["OTMIN046"].get("sin_cambio")


# --------------------------------------------------------------------------- campaña desde la carpeta madre
def _gps_jpg(path, lat, lon, when):
    from PIL import Image
    def dms(v):
        v = abs(v); d = int(v); m = int((v - d) * 60); return (float(d), float(m), round(((v - d) * 60 - m) * 60, 3))
    ex = Image.Exif()
    ex[0x0132] = ex[0x9003] = when.strftime("%Y:%m:%d %H:%M:%S")
    if lat is not None:
        ex.get_ifd(0x8825).update({1: "N" if lat >= 0 else "S", 2: dms(lat), 3: "E" if lon >= 0 else "W", 4: dms(lon)})
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 12), "gray").save(path, exif=ex)


def _campaign_folder(tmp_path):
    root = tmp_path / "Bajo Cauca 2026-02"
    t0 = dt.datetime(2025, 5, 1, 8)
    for i in range(4):
        _gps_jpg(root / "OTMIN046" / f"A{i}.JPG", 7.6027 + 0.00002 * i, -74.8083, t0 + dt.timedelta(days=i))
    for i in range(3):
        _gps_jpg(root / "OTMIN047" / f"B{i}.JPG", 7.6100, -74.8120, t0 + dt.timedelta(days=i))
        _gps_jpg(root / "OTMIN047" / f"C{i}.JPG", 7.6210, -74.8120, t0 + dt.timedelta(days=20 + i))
    _gps_jpg(root / "OTMIN048" / "D0.JPG", None, None, t0)
    (root / "ROI_animal_images").mkdir()          # carpeta de resultados: no es una cámara
    return root


def _svc():
    from craix.ecology.service import EcologyService
    from craix.review.service import ReviewService

    class _NoSpecies:
        def export_rows(self, *a, **k):
            return iter(())
    st = load_settings()
    return EcologyService(st, ReviewService(st), _NoSpecies())


def test_campaign_is_born_from_the_folder_and_keeps_its_id(tmp_path):
    root = _campaign_folder(tmp_path)
    svc = _svc()
    c = svc.campaign(root)
    assert c["nueva"] and c["nombre"] == "Bajo Cauca 2026-02" and c["camaras"] == 3
    assert c["nombres_camaras"] == ["OTMIN046", "OTMIN047", "OTMIN048"] and c["zona_horaria"] == "America/Bogota"
    svc.save_entity(root, "proyecto", {"nombre": "Monitoreo de fauna del Bajo Cauca · segunda campaña de 2026"}, "t")
    (root / "OTMIN049").mkdir()
    again = svc.campaign(root)
    assert not again["nueva"] and again["id"] == c["id"] and again["camaras"] == 4
    assert again["nombre"].startswith("Monitoreo") and again["nombre_carpeta"] == "Bajo Cauca 2026-02"
    with pytest.raises(ValueError):
        svc.save_entity(root, "proyecto", {"nombre": "  "}, "t")


def test_consistent_gps_places_camera_and_two_sites_wait_for_a_person(tmp_path):
    root = _campaign_folder(tmp_path)
    svc = _svc()
    md = svc.map_data(root)
    cams = {c["camara"]: c for c in md["camaras"]}
    c46 = cams["OTMIN046"]
    assert c46["estado"] == "ubicada" and abs(c46["lat"] - 7.6027) < 0.001 and c46["origen"]["fuente"] == "gps_archivos"
    assert c46["origen"]["evidencia"]["archivos"] == 4 and c46["origen"]["evidencia"]["archivo"] == "A0.JPG"
    assert cams["OTMIN047"]["estado"] == "traslado" and cams["OTMIN047"]["lat"] is None
    assert len(cams["OTMIN047"]["gps"]["sitios"]) == 2 and cams["OTMIN048"]["estado"] == "pendiente"
    # una ubicación escrita por una persona nunca se reemplaza por el GPS
    svc.save_locations(root, [{"camara": "OTMIN048", "lat": "7,5", "lon": "-74,9"}], "4326", True, "t")
    svc.map_data(root)
    g48 = [g for g in store.load(root)["georreferencias"] if g["fuente"] == "completar_ubicaciones"]
    assert len(g48) == 1
    # traslado confirmado: dos periodos; cada foto queda en el sitio de su fecha
    s = cams["OTMIN047"]["gps"]["sitios"]
    svc.confirm_move(root, cams["OTMIN047"]["equipo_id"], "2025-05-15 12:00",
                     [{"nombre": "Quebrada", "lat": s[0]["lat"], "lon": s[0]["lon"]},
                      {"nombre": "Bosque", "lat": s[1]["lat"], "lon": s[1]["lon"]}], "t")
    ds = svc.dataset(root)
    st = {x["id"]: x["nombre"] for x in ds.project["estaciones"]}
    where = {m["archivo"]: st.get(m["estacion_id"]) for m in ds.media if m["camara"] == "OTMIN047"}
    assert {where[f"B{i}.JPG"] for i in range(3)} == {"Quebrada"} and {where[f"C{i}.JPG"] for i in range(3)} == {"Bosque"}
    assert next(c for c in svc.map_data(root)["camaras"] if c["camara"] == "OTMIN047")["estacion"] == "Bosque"


def test_location_table_converts_ctm12_validates_each_row_and_reports_coverage(tmp_path):
    root = _campaign_folder(tmp_path)
    svc = _svc()
    prev = svc.preview_locations([{"camara": "OTMIN048", "este": "5.000.000,00", "norte": "2000000"}], "9377")
    assert prev[0]["ok"] and abs(prev[0]["lat"] - 4.0) < 1e-4 and abs(prev[0]["lon"] + 73.0) < 1e-4
    res = svc.save_locations(root, [
        {"camara": "OTMIN048", "este": "5000000", "norte": "2000000", "sitio": "Quebrada La Ye",
         "instalacion": "2025-04-30 10:00", "retiro": "2025-06-30 12:00"},
        {"camara": "OTMIN046", "instalacion": "2025-04-30 09:00", "retiro": "2025-04-29 09:00"},
        {"camara": "OTMIN999", "este": "1", "norte": "2"}], "9377", True, "t")
    ok = {r["camara"]: r["ok"] for r in res["filas"]}
    assert ok == {"OTMIN048": True, "OTMIN046": False, "OTMIN999": False} and res["guardadas"] == 1
    a = svc.analyze(root)
    assert a["cobertura"]["camaras"] == 3 and a["cobertura"]["esfuerzo"]["ok"] == 1
    assert a["cobertura"]["mapa"]["ok"] == 2                  # OTMIN046 (GPS) y OTMIN048 (tabla)
    obs = a["periodos"]["observado"]
    assert obs["inicio"].startswith("2025-05-01T08:00") and obs["fin"].startswith("2025-05-23")
    assert a["periodos"]["declarado"] == {"inicio": None, "fin": None}
    # la hora corregida se usa en los análisis y se conserva la original
    dep = next(d for d in store.load(root)["despliegues"] if d["equipo_id"] == next(
        e["id"] for e in store.load(root)["equipos"] if e["carpeta"] == "OTMIN046"))
    svc.save_entity(root, "despliegues", {"id": dep["id"], "offset_reloj_s": 5400}, "t")
    m = next(x for x in svc.dataset(root).media if x["archivo"] == "A0.JPG")
    assert m["fecha_camara"].startswith("2025-05-01T08:00") and m["fecha_corregida"].startswith("2025-05-01T09:30")


def test_station_name_written_as_campaign_name_falls_back_to_folder(tmp_path):
    """Una ficha anterior con el nombre de una estación como nombre del proyecto toma el de la carpeta madre;
    un nombre que una persona escribe después se respeta aunque coincida con una estación."""
    root = tmp_path / "Natalia segundo cambio procesado"
    (root / "OTMIN046").mkdir(parents=True)
    data = store.load(root)
    data["proyecto"]["nombre"] = "EST-047 · Quebrada norte"
    data["proyecto"]["nombre_carpeta"] = "Natalia segundo cambio procesado"
    data["estaciones"].append({"id": "EST-1", "nombre": "EST-047 · Quebrada norte"})
    store.save(root, data, "ficha anterior", "t")
    svc = _svc()
    assert svc.campaign(root)["nombre"] == "Natalia segundo cambio procesado"
    svc.save_entity(root, "proyecto", {"nombre": "EST-047 · Quebrada norte"}, "t")
    assert svc.campaign(root)["nombre"] == "EST-047 · Quebrada norte"
    d2 = tmp_path / "Otra"
    (d2 / "CAM").mkdir(parents=True)
    data = store.load(d2)
    data["proyecto"]["nombre"] = "Red Bajo Cauca"          # nombre puesto a propósito: se conserva
    store.save(d2, data, "x", "t")
    assert svc.campaign(d2)["nombre"] == "Red Bajo Cauca"


def test_catalogs_cover_countries_zones_licenses_and_divipola():
    from craix.ecology import catalogs as C
    codes = {c["codigo"] for c in C.countries()}
    assert len(codes) >= 240 and {"CO", "EC", "BR"} <= codes
    co = [z for z in C.zones() if "CO" in z["paises"]]
    assert [z["zona"] for z in co] == ["America/Bogota"] and co[0]["utc"] == "UTC−05:00"
    assert [l["valor"] for l in C.LICENSES] == ["CC0 1.0", "CC BY 4.0", "CC BY-NC 4.0"]
    m = C.nearest_municipality(7.6027, -74.8083)
    assert m["nombre"] == "El Bagre" and m["departamento"] == "Antioquia" and m["codigo"] == "05250"


def test_standard_fields_reject_free_text_and_team_lists_are_canonical(tmp_path, monkeypatch):
    from craix.ecology import catalogs as C
    svc = _svc()
    monkeypatch.setattr(type(svc), "config_dir", staticmethod(lambda: tmp_path / "config"))
    root = _campaign_folder(tmp_path)
    svc.campaign(root)
    for bad in ({"pais": "Colombia"}, {"licencia": "libre"}, {"zona_horaria": "Bogota"}, {"metodologia": "cámaras por ahí"}):
        with pytest.raises(ValueError):
            svc.save_entity(root, "proyecto", bad, "t")
    assert C.add(tmp_path / "config", "instituciones", "Mineros Aluvial SAS BIC") == "Mineros Aluvial SAS BIC"
    svc.save_entity(root, "proyecto", {"pais": "co", "licencia": "CC BY 4.0", "institucion": "  mineros  aluvial sas bic ",
                                       "responsables_campo": ["Ana Ruiz", "ana ruiz ", "Luis Gómez"]}, "t")
    pr = store.load(root)["proyecto"]
    assert pr["pais"] == "CO" and pr["institucion"] == "Mineros Aluvial SAS BIC"
    assert pr["responsables_campo"] == ["Ana Ruiz", "Luis Gómez"]
    team = C.user_lists(tmp_path / "config")
    assert "Ana Ruiz" in team["responsables"] and team["instituciones"] == ["Mineros Aluvial SAS BIC"]
    # sitio: departamento y municipio deben existir en DIVIPOLA y quedan con su código
    st = svc.save_entity(root, "estaciones", {"nombre": "S1", "departamento": "Antioquia", "municipio": "El Bagre"}, "t")
    s1 = next(s for s in store.load(root)["estaciones"] if s["nombre"] == "S1")
    assert s1["divipola"] == "05250"
    with pytest.raises(ValueError):
        svc.save_entity(root, "estaciones", {"nombre": "S2", "departamento": "Antioquia", "municipio": "Bogotá"}, "t")


def test_campaign_name_locks_only_when_a_person_changes_it(tmp_path):
    root = tmp_path / "Natalia segundo cambio procesado"
    (root / "OTMIN046").mkdir(parents=True)
    data = store.load(root)
    data["proyecto"]["nombre"] = "EST-047"
    data["estaciones"].append({"id": "EST-1", "nombre": "EST-047"})
    store.save(root, data, "x", "t")
    data = store.load(root)
    data["proyecto"]["nombre_confirmado"] = None
    store.save(root, data, "x", "t")
    # guardar el formulario sin tocar el nombre no lo «confirma»
    data = store.load(root)
    store.upsert(data, "proyecto", {"nombre": "EST-047", "licencia": "CC BY 4.0"})
    assert not data["proyecto"].get("nombre_confirmado") and data["proyecto"]["licencia"] == "CC BY 4.0"
    assert _svc().campaign(root)["nombre"] == "Natalia segundo cambio procesado"


def test_records_outside_installation_dates_are_reported_and_sib_is_not_written_empty(tmp_path):
    # la instalación registrada (jul–nov 2026) no contiene los videos (mayo 2025): 0 encuentros, y se dice por qué
    p = _project(cams=("A",), dates=("2026-07-01 13:17", "2026-11-27 13:16"))
    rows = [_row("A", "v1.MOV", 1, "Puma concolor", "2025-05-16T11:25:32", 1),
            _row("A", "v2.MOV", 1, "Sus scrofa", "2025-05-25T10:57:59", 2)]
    ds = _ds(tmp_path, rows, p)
    ep = P.build(ds.observations, p)
    assert ep["episodios"] == [] and ep["excluidas"]["sin_despliegue"] == 2
    from craix.ecology.service import EcologyService
    out = EcologyService.outside_dates(ds, ds.observations)
    assert out == [{"camara": "A", "registros": 2, "archivos": 2, "taxones": ["Puma concolor", "Sus scrofa"],
                    "desde": "2025-05-16", "hasta": "2025-05-25",
                    "instalaciones": [{"id": "DSP-A", "instalacion": "2026-07-01 13:17", "retiro": "2026-11-27 13:16"}],
                    "motivo": "fuera_de_fechas"}]
    svc = _svc()
    svc.dataset = lambda folder, csv_path=None: ds
    with pytest.raises(ValueError, match="fechas de instalación"):
        svc.export(tmp_path, "sib")
    assert not list(tmp_path.rglob("*diligenciada*.xlsx")) and not (tmp_path / "_craix_analitica" / "exportaciones").exists()


def test_reset_script_returns_folder_to_original_structure(tmp_path, monkeypatch):
    import importlib.util
    import sys
    import zipfile
    spec = importlib.util.spec_from_file_location("rp", Path(__file__).resolve().parents[1] / "scripts" / "restablecer_prueba.py")
    rp = importlib.util.module_from_spec(spec)
    sys.modules["rp"] = rp
    spec.loader.exec_module(rp)
    monkeypatch.setattr(rp, "BACKUP_DIR", tmp_path / "respaldos_restablecer")
    from craix.ecology import registry as REG
    from craix.ecology.service import EcologyService
    monkeypatch.setattr(rp, "REGISTRY", REG.path_of(EcologyService.config_dir()))
    root = tmp_path / "madre"
    (root / "A" / "detected_videos").mkdir(parents=True)
    (root / "A" / "detected_videos" / "v1.MOV").write_bytes(b"x")
    data = _project(cams=("A",))
    G.add_to_project(data, G.make_record("EST-A", {"lat": 7.6, "lon": -74.8}, "x", "manual", 15))
    store.save(root, data, "x", "t")
    REG.register(EcologyService.config_dir(), root, data, 1)
    (root / "_craix_analitica" / "exportaciones").mkdir()
    (root / "revision_especies.csv").write_text("x")
    plan = rp.build_plan(root)
    assert plan.locations["georreferencias"] == 1
    assert not rp.execute(plan, log=lambda m: None)
    assert sorted(p.name for p in root.iterdir()) == ["A"]
    assert sorted(p.name for p in (root / "A").iterdir()) == ["v1.MOV"]
    zips = list((tmp_path / "respaldos_restablecer").glob("madre_analitica_*.zip"))
    reg = REG.listing(EcologyService.config_dir())[0]
    assert reg["carpeta_estado"] == "restablecida" and reg["eventos"][-1]["tipo"] == "restablecer"
    assert len(zips) == 1 and "_craix_analitica/proyecto.json" in zipfile.ZipFile(zips[0]).namelist()


def test_campaign_registry_tracks_campaigns_stages_and_milestones(tmp_path):
    from craix.ecology import registry as REG
    from craix.ecology.service import EcologyService
    cfg = EcologyService.config_dir()
    svc = _svc()
    root = tmp_path / "Bajo Cauca 2026-02"
    (root / "OTMIN046").mkdir(parents=True)
    c = svc.campaign(root)
    lst = REG.listing(cfg)
    assert [e["id"] for e in lst] == [c["id"]] and lst[0]["nombre"] == "Bajo Cauca 2026-02"
    assert lst[0]["carpeta_estado"] == "disponible" and lst[0]["estado"] == "sin_iniciar"
    progress = {"process": {"processed": 19, "pending": 0, "cameras": 1, "done": True, "started": True},
                "review": {"pending": 0, "total": 19, "tanda_terminada": True},
                "species": {"pending": 3, "started": True, "tanda_terminada": False}}
    svc.register_stages(root, progress)
    svc.register_stages(root, progress)                       # sin cambios: no repite hitos
    e = REG.listing(cfg)[0]
    kinds = [ev["tipo"] for ev in e["eventos"]]
    assert kinds == ["registro", "deteccion", "revision"]
    assert e["estado"] == "en_curso" and "Identificación pendiente" in e["estado_texto"]
    REG.add_event(cfg, c["id"], "entrega", "Entrega SiB: 5 registros")
    assert REG.listing(cfg)[0]["entregas"] == 1
    # restablecer: la carpeta se abre como campaña nueva y la anterior queda «reemplazada», no se pierde
    import shutil
    shutil.rmtree(root / "_craix_analitica")
    c2 = svc.campaign(root)
    lst = REG.listing(cfg)
    assert c2["id"] != c["id"] and [x["id"] for x in lst] == [c2["id"], c["id"]]
    assert lst[1]["carpeta_estado"] == "reemplazada" and lst[1]["reemplazada_por"] == c2["id"]
    assert REG.remove(cfg, c["id"]) and [x["id"] for x in REG.listing(cfg)] == [c2["id"]]
    assert root.is_dir() and (root / "OTMIN046").is_dir()


def test_copied_campaign_folder_gets_its_own_id(tmp_path):
    import shutil
    from craix.ecology import registry as REG
    from craix.ecology.service import EcologyService
    svc = _svc()
    a = tmp_path / "Muestra"
    (a / "OTMIN046").mkdir(parents=True)
    c1 = svc.campaign(a)
    b = tmp_path / "Muestra - copia"
    shutil.copytree(a, b)
    c2 = svc.campaign(b)
    assert c2["id"] != c1["id"] and store.load(b)["proyecto"]["copia_de"] == c1["id"]
    assert store.load(a)["proyecto"]["id"] == c1["id"]
    assert svc.campaign(a)["id"] == c1["id"] and svc.campaign(b)["id"] == c2["id"]     # estable al reabrir
    ids = {c["id"]: c for c in REG.listing(EcologyService.config_dir())}
    assert set(ids) == {c1["id"], c2["id"]} and all(c["carpeta_estado"] == "disponible" for c in ids.values())
    # una carpeta movida (la original ya no existe) conserva su id
    moved = tmp_path / "Muestra movida"
    a.rename(moved)
    assert svc.campaign(moved)["id"] == c1["id"]


def test_detection_map_rates_empty_and_unknown_cameras(tmp_path):
    from craix.ecology.service import EcologyService
    p = _project(cams=("A", "B", "C"), dates=("2025-05-01 00:00", "2025-05-21 00:00"))
    # C sin fechas: esfuerzo desconocido
    for d in p["despliegues"]:
        if d["id"] == "DSP-C":
            d["instalacion"] = d["retiro"] = None
    rows = [_row("A", f"a{i}.MOV", 1, "Leopardus pardalis", f"2025-05-0{i + 2}T10:00:00", 1) for i in range(4)]
    rows += [_row("B", "b1.MOV", 1, "Dasyprocta punctata", "2025-05-03T10:00:00", 1),
             _row("C", "c1.MOV", 1, "Leopardus pardalis", "2025-05-04T10:00:00", 1)]
    ds = _ds(tmp_path, rows, p)
    svc = _svc()
    svc._dataset_located = lambda folder, csv_path=None: (ds, {})
    svc.dataset = lambda folder, csv_path=None: ds
    r = svc.detection_map(tmp_path)
    cams = {c["camara"]: c for c in r["camaras"]}
    oc = "leopardus pardalis"
    assert cams["A"]["taxones"][oc]["encuentros"] == 4 and cams["A"]["dias_activos"] == 20.0
    assert cams["A"]["taxones"][oc]["tasa"] == 20.0                       # 4 encuentros / 20 días × 100
    assert oc not in cams["B"]["taxones"] and cams["B"]["esfuerzo_conocido"]   # sin detecciones con esfuerzo
    assert cams["C"]["taxones"][oc]["tasa"] is None and not cams["C"]["esfuerzo_conocido"]
    assert {s["taxon_clave"]: s["camaras"] for s in r["especies"]}[oc] == 2
    assert cams["B"]["especies"] == ["Dasyprocta punctata"]


def test_sib_records_carry_required_institution_and_type(tmp_path):
    from craix.ecology import export as X
    p = _project(cams=("A",), dates=("2025-05-01 00:00", "2025-05-21 00:00"))
    p["proyecto"].update({"institucion": "Mineros Aluvial SAS BIC", "sigla_institucion": "MINEROS", "nit_institucion": "890.903.938-8"})
    row = _row("A", "a1.MOV", 1, "Puma concolor", "2025-05-02T10:00:00", 1)
    row.update({"clase": "mammalia", "orden": "carnivora", "familia": "felidae"})
    ds = _ds(tmp_path, [row], p)
    ep = P.build(ds.observations, p)["episodios"]
    occ = X.occurrences(ds, ds.observations, ep, p, {}, "agregado")
    r = occ[0]
    assert r["type"] == "MovingImage" and r["institutionCode"] == "Mineros Aluvial SAS BIC (MINEROS)"
    assert r["institutionID"] == "890.903.938-8" and r["kingdom"] == "Animalia" and r["phylum"] == "Chordata"
    assert not X.validate(occ, X.REQUIRED_SIB_OCC, "occurrenceID", "occ")["errores"]
    p["proyecto"]["nit_institucion"] = ""
    occ = X.occurrences(ds, ds.observations, ep, p, {}, "agregado")
    assert X.validate(occ, X.REQUIRED_SIB_OCC, "occurrenceID", "occ")["errores"][0]["faltan"] == ["institutionID"]
    with pytest.raises(ValueError, match="dígito de verificación"):
        store.normalize_nit("890.903.938-1")
    assert store.normalize_nit("8909039388") == "890.903.938-8"




def test_locations_template_is_prefilled_and_reads_back(tmp_path):
    import io
    import datetime as _dt
    import openpyxl
    svc = _svc()
    root = tmp_path / "Natalia segundo cambio procesado"
    for cam in ("OTMIN046", "OTMIN047"):
        (root / cam).mkdir(parents=True)
    svc.campaign(root)
    data = store.load(root)
    eq = next(e for e in data["equipos"] if e["carpeta"] == "OTMIN046")
    svc.place_camera(root, eq["id"], "Quebrada norte", {"lat": "7.6027", "lon": "-74.8083", "incertidumbre_m": 15}, "t")
    name, blob = svc.locations_template(root, "9377")
    assert name == "ubicaciones_Natalia_segundo_cambio_procesado.xlsx"
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    ws = wb["Ubicaciones"]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    assert rows[0][0].startswith("Campaña: Natalia segundo cambio procesado   ·   Id: PRY-")
    # las mismas columnas, en el mismo orden, que la tabla de crAIX
    assert rows[1] == svc.loc_columns("9377") == ["Cámara", "Sitio", "Este (m)", "Norte (m)", "Instalación", "Retiro", "Incertidumbre (m)"]
    by = {r[0]: r for r in rows[2:]}
    assert by["OTMIN046"][1] == "Natalia segundo cambio procesado" and by["OTMIN046"][6] == 15   # sitio = campaña
    assert 4.5e6 < by["OTMIN046"][2] < 5.2e6 and 2.0e6 < by["OTMIN046"][3] < 2.6e6      # CTM12 en metros
    assert by["OTMIN047"][1] == "Natalia segundo cambio procesado" and by["OTMIN047"][2] in (None, "")
    i47 = [r[0] for r in rows].index("OTMIN047") + 1
    ws.cell(row=i47, column=3, value=4931000.5)
    ws.cell(row=i47, column=4, value=2291000)
    ws.cell(row=i47, column=5, value=_dt.datetime(2025, 5, 1, 9, 30))
    buf = io.BytesIO(); wb.save(buf)
    r = svc.parse_locations_file(root, buf.getvalue(), "ubicaciones.xlsx")
    f = {x["camara"]: x for x in r["filas"]}
    assert f["OTMIN047"]["este"] == "4931000.5" and f["OTMIN047"]["instalacion"] == "2025-05-01 09:30"
    assert r["aviso"] is None and r["crs"] == "9377"
    # el mismo sitio (finca) en varias cámaras no las une: cada una conserva su punto y el sitio va a «locality»
    svc.save_locations(root, [{"camara": "OTMIN046", "sitio": "Natalia", "este": "4931000", "norte": "2291000"},
                              {"camara": "OTMIN047", "sitio": " natália ", "este": "4932000", "norte": "2292000"}], "9377")
    data = store.load(root)
    st = {e["carpeta"]: next(x for x in data["estaciones"] if x["id"] == next(d for d in data["despliegues"] if d["equipo_id"] == e["id"])["estacion_id"])
          for e in data["equipos"]}
    assert st["OTMIN046"]["id"] != st["OTMIN047"]["id"]
    assert st["OTMIN046"]["localidad"] == st["OTMIN047"]["localidad"] == "Natalia"
    rows = {c["camara"]: c for c in svc._camera_rows(data, [])}
    assert rows["OTMIN046"]["lat"] != rows["OTMIN047"]["lat"] and rows["OTMIN047"]["localidad"] == "Natalia"
    # plantilla de otra campaña o con cámaras repetidas: se avisa
    csv = "Campaña;Cámara;Este (m);Norte (m)\nOtra campaña;OTMIN046;4930000;2290000\nOtra campaña;OTMIN046;1;2\n".encode("utf-8")
    av = svc.parse_locations_file(root, csv, "x.csv")["aviso"].lower()
    assert "otra campaña" in av and "repetidas" in av


def test_location_preview_catches_common_mistakes(tmp_path):
    svc = _svc()
    p = _project(cams=("A", "B"))
    ds = _ds(tmp_path, [_row("A", "a1.MOV", 1, "Puma concolor", "2025-05-02T10:00:00", 1),
                        _row("A", "a2.MOV", 1, "Puma concolor", "2025-06-10T10:00:00", 1)], p)
    svc.dataset = lambda folder, csv_path=None: ds
    rows = [{"camara": "A", "este": "4800586,3", "norte": "2398505,82", "instalacion": "2025-05-05 08:00", "retiro": "2025-06-01 08:00"},
            {"camara": "B", "este": "4800586,3", "norte": "2398505,82", "instalacion": "2025-06-01 08:00", "retiro": "2025-05-01 08:00"},
            {"camara": "C", "instalacion": "2099-01-01 00:00", "incertidumbre_m": "abc"},
            {"camara": "A", "este": "", "norte": ""}]
    a, b, c, a2 = svc.preview_locations(rows, "9377", tmp_path)
    assert a["ok"] and any("anteriores a la instalación" in x and "posteriores al retiro" in x for x in a["avisos"])
    assert not b["ok"] and "posterior a la instalación" in b["error"]
    assert not c["ok"] and "futuro" in c["error"] and "Incertidumbre" in c["error"]
    assert not a2["ok"] and "repetida" in a2["error"]


def test_saved_locations_are_shown_in_the_chosen_system():
    svc = _svc()
    e, n = svc.project_points([{"lat": 7.6027, "lon": -74.8083}], "9377")[0]
    back = svc._coord_of({"este": str(e), "norte": str(n)}, "9377")
    assert abs(back["lat"] - 7.6027) < 1e-6 and abs(back["lon"] + 74.8083) < 1e-6
    assert svc.project_points([{"lat": 7.6027, "lon": -74.8083}], "4326")[0] == [7.6027, -74.8083]
    assert svc.project_points([{"lat": None, "lon": 1}], "9377") == [None]


# ------------------------------------------------------------------------------------- quien confirmo la especie
AI = "IA · Demo"


def _signed(tmp_path, names):
    from craix.ecology import geo
    project = _project(cams=("A",))
    geo.add_to_project(project, geo.make_record("EST-A", {"lat": 7.6, "lon": -74.8}, "x", "manual", 15))
    rows = [{**_row("A", "v.MOV", i, "Crax alberti", "2025-05-25T10:00:00", len(names)), "revisor": n,
             "fecha_revision": "2025-05-27 10:00:00" if n == "Ana" else "2025-05-28 10:00:00"} for i, n in enumerate(names, 1)]
    return _ds(tmp_path, rows, project)


@pytest.mark.parametrize("names, by, method, who", [
    ([AI], "ia", "machine", AI), (["Ana"], "persona", "human", "Ana"), ([""], "sin_nombre", "", ""),
    (["Ana", AI], "persona_e_ia", "human", "Ana"), ([AI, "Ana"], "persona_e_ia", "human", "Ana"), ([AI, ""], "ia", "machine", AI)])
def test_who_confirmed_reaches_every_export(tmp_path, names, by, method, who):
    import csv
    import io
    import zipfile
    from craix.ecology import export as X
    ds = _signed(tmp_path, names)
    ob = ds.observations[0]
    assert (ob["verificacion"], ob["revisor"]) == (by, who)
    assert ob["fecha_revision"][:10] == ("2025-05-27" if "Ana" in names else "2025-05-28")            # la fecha es de quien firma
    eps = P.build(ds.observations, ds.project)["episodios"]
    assert (eps[0]["verificacion"], eps[0]["revisor"], eps[0]["grupo_max_fuente"]) == (by, who, "csv (sin constancia de revisión)")
    blob, _ = X.camtrap_dp(ds, ds.observations, eps, ds.project, E.summary(ds.project), {})
    table = list(csv.DictReader(io.StringIO(zipfile.ZipFile(io.BytesIO(blob)).read("observations.csv").decode("utf-8"))))
    assert {r["observationLevel"] for r in table} == {"media", "event"}
    assert all((r["classificationMethod"], r["classifiedBy"]) == (method, who) for r in table)
    for grain in ("agregado", "archivo"):
        row = X.occurrences(ds, ds.observations, eps, ds.project, {}, grain)[0]
        assert row["identifiedBy"] == who and (row["identificationVerificationStatus"] == "verificado por persona") == ("Ana" in names)


def test_only_people_leaves_the_rest_as_unknown_never_as_absent(tmp_path):
    ds = _signed(tmp_path, [AI])
    only = D.scope(ds, {"identificacion": "persona"})
    assert D.scope(ds, {}) is ds and len(ds.observations) == 1
    assert only.observations == [] and D.unverified_files(only) == {ds.media[0]["id"]}                # sin verificar: NA, no 0
    assert ds.crops[0]["verificado"]                                                                  # la campaña no se toca
    mixed = D.scope(_signed(tmp_path, ["Ana", AI]), {"identificacion": "persona"}).observations
    assert [o["verificacion"] for o in mixed] == ["persona"] and mixed[0]["conteo_taxon"] is None
    assert len(M.analyze(ds)["calidad"]["solo_ia"]) == 1


@pytest.mark.parametrize("sizes, middle", [([], None), ([4], 4), ([1, 5], 3), ([1, 2, 9], 2)])
def test_group_median_is_the_usual_one(sizes, middle):
    eps = [dict(id=str(n), taxon_clave="c", taxon="Crax alberti", grupo_max_revisado=n) for n in sizes or [None]]
    assert M.groups(eps)[0]["mediana"] == middle


def test_a_campaign_that_cannot_be_read_is_not_an_empty_one(tmp_path, monkeypatch):
    from craix.review.service import ReviewService
    from craix.storage import detections_json
    from craix.storage.escritor import StoreError
    review = ReviewService(load_settings())
    assert review.list_items(tmp_path)["items"] == []                                                 # vacia de verdad
    monkeypatch.setattr(detections_json, "load", lambda p: (_ for _ in ()).throw(PermissionError("en uso")))
    with pytest.raises(StoreError, match="No se pudieron leer"):
        review.list_items(tmp_path)
