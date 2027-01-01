"""
Formularios de Analitica que mostraban algo que otra persona ya cambio.

La pantalla envia `seen`: lo que mostraba. Se compara campo por campo, asi que solo es conflicto cambiar los dos el mismo dato con valores distintos.
Lo que cambio la otra persona y este formulario no toco, se conserva.
"""

from __future__ import annotations

from ..storage.escritor import Stale

LABELS = {"nombre": "Nombre", "proyecto_red": "Proyecto", "institucion": "Institución", "sigla_institucion": "Sigla", "nit_institucion": "NIT",
          "zona_horaria": "Zona horaria", "pais": "País", "responsables_campo": "Responsables", "licencia": "Licencia", "metodologia": "Protocolo",
          "descripcion": "Descripción", "periodo_inicio": "Inicio del periodo", "periodo_fin": "Fin del periodo", "capa_propia": "Capa del mapa",
          "inicio": "Inicio", "fin": "Fin", "protocolo": "Protocolo", "notas": "Notas", "localidad": "Sitio", "municipio": "Municipio",
          "departamento": "Departamento", "pareada_con": "Pareada con", "integrar_pareadas": "Integrar pareadas", "marca": "Marca", "modelo": "Modelo",
          "serie": "Serie", "equipo_id": "Cámara", "estacion_id": "Estación", "campana_id": "Subperiodo", "instalacion": "Instalación", "retiro": "Retiro",
          "offset_reloj_s": "Desfase del reloj (s)", "altura_m": "Altura (m)", "orientacion_grados": "Orientación", "cebo": "Cebo", "habitat": "Hábitat",
          "configuracion": "Configuración", "horario_activo": "Horario activo", "observaciones": "Observaciones", "despliegue_id": "Instalación",
          "tipo": "Causa", "nota": "Nota", "umbral_min": "Tiempo entre registros (min)", "modo": "Cómo se mide", "dias": "Días por ocasión",
          "horas_minimas": "Horas mínimas por día", "incertidumbre_m": "Incertidumbre (m)"}
REFS = {"equipo_id": "equipos", "estacion_id": "estaciones", "campana_id": "campanas", "pareada_con": "estaciones"}


def _plain(v):
    """Vacio es vacio, y una fecha es la misma con «T» o sin ella y con segundos en cero o sin ellos."""
    if v in (None, "", [], False):
        return None
    if isinstance(v, str):
        v = " ".join(v.split())
        if len(v) >= 16 and v[4:5] == v[7:8] == "-" and v[10] in "T ":
            v = v[:10] + " " + (v[11:16] if v[16:] in ("", ":00") else v[11:])
        return v
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def _say(data: dict, key: str, v) -> str:
    if _plain(v) is None:
        return "vacío"
    if key in REFS:
        return next((x.get("nombre") or v for x in data[REFS[key]] if x["id"] == v), str(v))
    if isinstance(v, dict):
        return str(v.get("nombre") or "otra capa")
    return ", ".join(map(str, v)) if isinstance(v, list) else "sí" if v is True else str(v)


def last_change(data: dict, item_id: str) -> tuple[str, str]:
    """(quien, cuando) cambio por ultima vez ese registro."""
    h = next((h for h in reversed(data.get("historial") or []) if item_id in (h.get("cambio") or "")), {})
    return h.get("autor") or "", (h.get("fecha") or "").replace("T", " ")


def settle(data: dict, current: dict, values: dict, seen: dict | None, name: str, who: tuple[str, str] = ("", "")) -> dict:
    """Lo que hay que guardar de `values`. Stale si la persona y otra cambiaron el mismo dato."""
    if seen is None:
        return values
    keep, clash = {}, []
    for k, mine in values.items():
        if k not in seen:
            keep[k] = mine
            continue
        was, now = _plain(seen[k]), _plain(current.get(k))
        if now == was or _plain(mine) == now:
            keep[k] = mine
        elif _plain(mine) != was:
            clash.append(k)
    if clash:
        raise Stale({"archivo": name, "version": {**seen, **{k: current.get(k) for k in clash}},
                     "cambios": [{"campo": LABELS.get(k, k), "actual": _say(data, k, current.get(k)), "quien": who[0], "cuando": who[1]} for k in clash],
                     "suya": " · ".join(f"{LABELS.get(k, k)}: {_say(data, k, values[k])}" for k in clash)})
    return keep


def untouched(data: dict, current: dict, fields: list[str], seen: dict | None, name: str, mine: str, who: tuple[str, str]) -> None:
    """Para eliminar: nada de lo que se mostraba puede haber cambiado."""
    moved = [k for k in fields if seen is not None and k in seen and _plain(seen[k]) != _plain(current.get(k))]
    if moved:
        raise Stale({"archivo": name, "version": {k: current.get(k) for k in fields}, "suya": mine,
                     "cambios": [{"campo": LABELS.get(k, k), "actual": _say(data, k, current.get(k)), "quien": who[0], "cuando": who[1]} for k in moved]})


# ------------------------------------------------------------------ coordenadas
def point_of(data: dict, station_id: str | None) -> dict | None:
    """La coordenada confirmada y vigente de una estacion, como la muestra el mapa."""
    return next((g for g in reversed(data["georreferencias"]) if station_id and g["estacion_id"] == station_id
                 and g.get("estado") == "confirmada" and not g.get("vigente_hasta")), None)


def same_point(g: dict | None, seen: list | None) -> bool:
    if g is None or not seen:
        return g is None and not seen
    return abs(float(g["lat"]) - float(seen[0])) < 1e-7 and abs(float(g["lon"]) - float(seen[1])) < 1e-7


def pair(g: dict | None) -> list:
    return [g["lat"], g["lon"]] if g else []


def point_change(g: dict | None, field: str = "Ubicación") -> dict:
    return {"campo": field, "actual": f"{g['lat']:.5f}, {g['lon']:.5f}" if g else "sin ubicación", "quien": (g or {}).get("verificador") or "",
            "cuando": str((g or {}).get("fecha") or "").replace("T", " ")}


def check_point(data: dict, station_id: str, seen: dict | None, mine: str) -> None:
    """seen: {"punto": [lat, lon]} o {"punto": []} si no tenia."""
    g = point_of(data, station_id)
    if seen is None or "punto" not in seen or same_point(g, seen["punto"]):
        return
    st = next((s for s in data["estaciones"] if s["id"] == station_id), {})
    raise Stale({"archivo": st.get("nombre") or "la ubicación", "cambios": [point_change(g)], "suya": mine, "version": {"punto": pair(g)}})
