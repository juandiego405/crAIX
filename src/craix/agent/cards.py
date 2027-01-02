"""Lo que la persona ve de una propuesta: fotos y fiabilidad. Aparte de las herramientas: no gasta tokens del agente."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace

from ..storage import rutas
from .policy import AgentError
from . import policy
from .campaign import PLAN
from .store import AgentStore


def _mean(values) -> float | None:
    v = [float(x) for x in values if x is not None]
    return sum(v) / len(v) if v else None


def card(svc, folder: Path, p: dict) -> dict:
    """`fiabilidad` sale siempre de un dato real y dice de quien es; sin dato queda en None."""
    d, kind, photos, value, source = p["datos"], p["tipo"], [], p["confianza"], "la IA"
    if kind == "aprobar_deteccion":
        items = {i["id"]: i for i in svc.review.list_items(folder)["items"]}
        rows = [items[a] for a in d["archivos"] if a in items]
        photos = [i["animals"][0]["roi"] if i["animals"] else i["id"] if i["kind"] != "video" else ""
                  for i in rows]
        if value is None:
            value, source = _mean(i["confidence"] for i in rows if i["animals"]), "MegaDetector"
    elif d.get("recortes") and isinstance(d["recortes"], list):
        photos = d["recortes"]
        if value is None and kind == "aceptar_especies":
            score = {i["id"]: i["score"] for i in svc.species.list_items(folder)["items"]}
            value, source = _mean(score.get(c) for c in photos), "SpeciesNet"
    elif kind == "individuo_faltante" and value is None:
        seen = (AgentStore(folder).table("senales").get(p["archivo"]) or {}).get("sin_registrar") or []
        value, source = max((s["confianza_max"] for s in seen), default=None), "MegaDetector"
    at = places(svc, folder, p)
    return {**{k: v for k, v in p.items() if k != "huella"}, "lugares": at, "video_otros": _others(svc, folder, p, at), "fotos": [x for x in photos if x][:4], "fotos_total": len(photos),
            "fiabilidad": None if value is None else {"valor": round(float(value), 3), "fuente": source}}


SPECIES = ("especie", "especie_lote")


def _others(svc, folder: Path, p: dict, at: list[dict]) -> int:
    """Individuos del mismo video que quedarian con otro nombre: se ofrece aplicarles la misma especie."""
    if p["tipo"] not in SPECIES or p["estado"] != "pendiente" or len(at) != 1:
        return 0
    try:
        rows = [i for i in svc.species.list_items(folder)["items"] if i["video_id"] == at[0]["id"]]
    except FileNotFoundError:
        return 0
    mine = set(p["datos"].get("recortes") or [p["datos"]["recorte"]])
    return sum(i["id"] not in mine and (i["final"] or {}).get("etiqueta") != p["datos"]["etiqueta"] for i in rows)


def _sure(p: dict, value: float | None) -> bool:
    return not p["critica"] and (value is None or round(value, 2) >= 0.6)


def _key(p: dict) -> tuple:
    """La misma especie propuesta varias veces es una sola decision."""
    return (p["datos"]["etiqueta"], _sure(p, p["confianza"])) if p["tipo"] in SPECIES else (p["id"],)


def _merge(svc, folder: Path, rows: list[dict]) -> dict:
    """Varias propuestas de la misma especie en una tarjeta. `ids` son todas; `partes` permite decidirlas una por una."""
    if len(rows) == 1:
        return {**rows[0], "ids": [rows[0]["id"]]}
    crops = list(dict.fromkeys(c for p in rows for c in p["datos"].get("recortes") or [p["datos"]["recorte"]]))
    before, at, trust = {}, {}, [p["fiabilidad"] for p in rows if p["fiabilidad"]]
    for p in rows:
        o = p["prediccion_original"]
        for k, n in (o.get("especies") or {o.get("nombre_comun") or "sin identificar": 1}).items():
            before[k] = before.get(k, 0) + n
        for x in p["lugares"]:
            at.setdefault(x["id"], x)
    one = {**rows[0], "tipo": "especie_lote", "ids": [p["id"] for p in rows], "partes": rows, "archivo": "" if len(at) > 1 else rows[0]["archivo"],
           "camara": "" if len(at) > 1 else rows[0]["camara"], "datos": {**rows[0]["datos"], "recortes": crops}, "lugares": list(at.values()),
           "fotos": [f for p in rows for f in p["fotos"]][:4], "fotos_total": len(crops), "evidencia": {f"recorte_{k}": n for k, n in enumerate([n for p in rows for n in list(p["evidencia"].values())[-1:]][:4], 1)}, "prediccion_original": {"modelo": "SpeciesNet", "especies": before},
           "critica": any(p["critica"] for p in rows), "motivos_criticos": list(dict.fromkeys(m for p in rows for m in p["motivos_criticos"])),
           "advertencias": list(dict.fromkeys(m for p in rows for m in p["advertencias"])), "fiabilidad": min(trust, key=lambda f: f["valor"]) if trust else None,
           "justificacion": " ".join(list(dict.fromkeys(p["justificacion"] for p in rows))[:3])}
    return {**one, "video_otros": _others(svc, folder, one, one["lugares"])}


def places(svc, folder: Path, p: dict) -> list[dict]:
    """Los videos o fotos sobre los que decide, con el instante: cada decision se puede comprobar con un clic."""
    d = p["datos"]
    crops = d["recortes"] if isinstance(d.get("recortes"), list) else [d["recorte"]] if d.get("recorte") else []
    out = {}
    if crops:
        said = svc.engine.taxonomy().taxon(d["etiqueta"]) if p["tipo"] in ("especie", "especie_lote") and d.get("etiqueta") else None
        try:
            listed = {i["id"]: i for i in svc.species.list_items(folder)["items"]}
        except FileNotFoundError:                            # sin el modelo de especies
            listed = {}
        for i in (listed[c] for c in crops if c in listed):
            at = out.setdefault(i["video_id"], {"id": i["video_id"], "camara": i["camera"], "tipo": i["kind"], "segundo": i["second"], "recorte": i["id"],
                                                "recortes": [], **({"especie": said.as_dict()} if said else {})})
            at["recortes"].append(i["id"])                   # con esto el enlace abre «Identificar» y el recuadro dice la especie propuesta
    if not out:
        now_at = p["resultado"].get("archivo") if isinstance(p.get("resultado"), dict) else None      # al corregirlo cambio de carpeta
        ids = d.get("archivos") or [x for x in (now_at or p["archivo"],) if x]
        listed = {i["id"]: i for i in svc.review.list_items(folder)["items"]}
        for i in (listed[x] for x in ids if x in listed):
            at = p["segundo"] if p.get("segundo") is not None else round((i["frame_number"] - 1) / i["fps"], 2) if i.get("frame_number") and i.get("fps") else None
            out[i["id"]] = {"id": i["id"], "camara": i["camera"], "tipo": i["kind"], "segundo": at}
    return list(out.values())


class _Once:
    """list_items una sola vez para toda la bandeja."""
    def __init__(self, source):
        self.source, self.data = source, None

    def list_items(self, folder):
        self.data = self.data or self.source.list_items(folder)
        return self.data


def tray(svc, folder: Path) -> dict:
    """Bandeja de decisiones: lo que el agente ve claro, lo que conviene mirar o rechazar, y lo ya decidido."""
    once = SimpleNamespace(review=_Once(svc.review), species=_Once(svc.species), props=svc.props, engine=svc.engine)
    out, done, groups = {"claras": [], "dudosas": [], "decididas": []}, [], {}
    for p in AgentStore(folder).proposals().values():
        if p["estado"] == "pendiente":
            groups.setdefault(_key(p), []).append(card(once, folder, p))
        elif p["estado"] in ("aplicada", "rechazada", "aprobada", "deshecha"):
            done.append(p)
    for rows in groups.values():
        c = _merge(once, folder, rows)
        out["claras" if all(_sure(p, (p["fiabilidad"] or {}).get("valor")) for p in rows) else "dudosas"].append(c)
    done.sort(key=lambda p: (p.get("validacion") or {}).get("fecha") or p["creada"], reverse=True)
    out["decididas"] = [card(once, folder, p) for p in done[:60]]
    return out


def elsewhere(here: Path, recent: bool = False) -> list[dict]:
    """Decisiones que esperan en otras campañas. `recent`: solo lo propuesto en el ultimo dia, para avisar sin insistir con lo viejo."""
    since, out = dt.datetime.now() - dt.timedelta(days=1), []
    for f in map(Path, policy.authorized_folders()):
        path = f / "_craix_agente" / "propuestas.json"
        if f != here and path.exists() and not (recent and path.stat().st_mtime < since.timestamp()):
            n = len({_key(p) for p in AgentStore(f).proposals().values()
                     if p["estado"] == "pendiente" and not (recent and p["creada"] < f"{since:%Y-%m-%d %H:%M:%S}")})
            out += [{"carpeta": str(f), "total": n}] if n else []
    return out


def pending(svc, folder: Path) -> dict:
    """`activo`: algun agente trabajo en esta campaña desde que se abrio crAIX. Solo entonces se pide la decision en pantalla."""
    rows = [p for p in AgentStore(folder).proposals().values() if p["estado"] == "pendiente"]
    chat = getattr(svc, "chat", None)
    active = any(r["carpeta"] == str(folder) and r["tipo"] != "inicio" for r in svc.activity.since(0)) or svc.orch.active(folder) or bool(
        chat and any(c.thread and c.folder == str(folder) for c in list(chat.open_convs.values())))
    made = [r["nombre"] for r in svc.activity.since(0) if r["tipo"] == "archivo_creado" and r["carpeta"] == str(folder)]
    behavior = getattr(svc, "behavior", None)
    return {"comportamiento": behavior.waiting(folder) if behavior else {"total": 0, "clave": ""}, "archivos": list(dict.fromkeys(reversed(made)))[:3], "otras": elsewhere(folder, recent=True), "activo": active, "total": len({_key(p) for p in rows}), "propuesto": {c: p["datos"]["nombre_comun"] for p in rows if p["tipo"] in SPECIES
            for c in p["datos"].get("recortes") or [p["datos"]["recorte"]]}, "ids": [p["id"] for p in rows], "simples": [p["id"] for p in rows if not p["critica"]]}


def _open_files(folder: Path, actions: bool = False) -> tuple[list[dict], set[str]]:
    """Propuestas pendientes y los archivos o recortes que tocan."""
    live = [p for p in AgentStore(folder).proposals().values() if p["estado"] in ("pendiente", "aprobada")]
    live = live if actions else [p for p in live if p["tipo"] != "accion"]
    touched = set()
    for p in live:
        d = p["datos"]
        touched |= {p["archivo"], d.get("recorte")} | set(d.get("archivos") or []) | set(d.get("recortes") if isinstance(d.get("recortes"), list) else [])
    return live, touched - {None, ""}


def rejected(svc, folder: Path) -> list[dict]:
    """Lo que la persona rechazo y nadie ha vuelto a decidir, para verlo a mano: archivos por revisar y despues recortes, en el orden de crAIX."""
    crops, files, made = {}, set(), {}
    for p in AgentStore(folder).proposals().values():
        if p["estado"] == "rechazada" and p["tipo"] != "accion":
            d = p["datos"]
            for c in d["recortes"] if isinstance(d.get("recortes"), list) else [d["recorte"]] if d.get("recorte") else []:
                crops[c] = max(crops.get(c, ""), (p["cierre"] or {}).get("fecha") or "")
                made[c] = max(made.get(c, ""), p["creada"])
            files |= {p["archivo"], *(d.get("archivos") or [])} - {None, ""}
    if not crops and not files:
        return []
    _, touched = _open_files(folder)                         # lo que espera una decision va por la bandeja
    out = [{"fase": "deteccion", "id": i["id"], "visto": None} for i in (svc.review.list_items(folder)["items"] if files else [])
           if i["id"] in files and i["status"] == "pendiente" and i["id"] not in touched]
    try:
        rows = svc.species.list_items(folder)["items"] if crops else []
    except FileNotFoundError:                                # sin el modelo de especies
        rows = []
    return out + [{"fase": "especies", "id": i["id"], "visto": i["reviewed_at"]} for i in rows if i["id"] in crops and i["id"] not in touched
                  and (i["status"] == "pendiente" or ((i["reviewed_at"] or "") < made[i["id"]] if _person(i["reviewer"]) else (i["reviewed_at"] or "") <= crops[i["id"]]))]


def _person(name: str | None) -> bool:
    """Lo que una persona nombro despues de la propuesta ya quedo decidido, aunque rechazara la propuesta mas tarde."""
    return bool(name) and not name.startswith(policy.AI_PREFIX)


def held(folder: Path, phase: str, rows: list[dict]) -> dict[str, str]:
    """Lo que ni «Aprobar todo» puede cerrar, y por que: hace falta que la persona elija."""
    st, out = AgentStore(folder), {}
    seen = {k.split("|", 1)[1] for k, v in st.table("revisados").items() if v and v.get("posible_animal")}
    no = st.table("descartadas") if phase == "especies" else {}
    for i in rows:
        if i["id"] in no:
            out[i["id"]] = "usted rechazó lo que se propuso: elija la especie"
        elif {i["id"], i.get("video_id")} & seen:
            out[i["id"]] = "la IA vio un animal y no pudo ubicarlo"
    return out


def approve_all(svc, folder: Path, phase: str, person: str, channel: str, apply_many, planned: list[str] | None = None) -> dict:
    """Lo que la persona confirma con «Aprobar todo», de una sola vez: aplica las propuestas (tambien las que tienen alerta, que se le
    avisaron) y acepta el resto tal como lo dejo el modelo. Devuelve que quedo y por que.
    `planned`: camaras de un plan aprobado de antemano. Ahi lo que tiene alerta no se aprueba: la persona aun no lo ha visto."""
    if phase not in ("deteccion", "especies"):
        raise AgentError("fase: deteccion o especies.")
    live, _ = _open_files(folder)
    if planned is not None:
        live = [p for p in live if not p["critica"] and p["camara"] in planned and (p["tipo"] in (*SPECIES, "especie_nueva", "aceptar_especies", "no_es_animal")) == (phase == "especies")]
    if ids := [p["id"] for p in live if p["estado"] == "pendiente"]:
        svc.props.approve(folder, ids, person, channel)
    out = apply_many(folder, [p["id"] for p in live], person) if live else {"aplicadas": [], "fallidas": []}
    proposals = AgentStore(folder).proposals()               # otra propuesta ya cambio ese archivo: no es un error
    failed = [f for f in out["fallidas"] if proposals[f["id"]]["estado"] != "obsoleta"]
    _, touched = _open_files(folder)
    source = svc.review if phase == "deteccion" else svc.species
    rows = [i for i in source.list_items(folder)["items"] if i["status"] == "pendiente" and (planned is None or i["camera"] in planned)]
    wait = held(folder, phase, rows)
    rest = [i["id"] for i in rows if i["id"] not in wait and not touched & {i["id"], i.get("video_id")}]
    done = source.approve_many(folder, rest, person) if rest else {"approved": 0}
    left = [i for i in source.list_items(folder)["items"] if i["status"] == "pendiente"]
    return {"propuestas": len(out["aplicadas"]), "aprobados": done["approved"], "fallidas": failed, "quedan": len(left),
            "pendientes": [{"id": i["id"], "motivo": wait.get(i["id"]) or ("SpeciesNet aún no lo ha identificado" if phase == "especies" and not i["prediction"]
                                                                          else "no se pudo guardar")} for i in left[:12]]}


STEPS = (("procesar", "Procesar"), ("revisar", "Revisar"), ("identificar", "Identificar"), ("confirmar", "Confirmar"), ("informe", "Informe"))


def next_step(svc, folder: Path) -> dict:
    svc.mosaics.settle(folder)                               # puede guardar: va antes de compartir las listas
    with rutas.once():
        return _next_step(svc, folder)


def _next_step(svc, folder: Path) -> dict:
    """Recorrido de la campaña y paso que sigue, segun su estado real. Sin IA: no gasta tokens ni ofrece algo que no se pueda hacer.

    Acciones: `pedir` es un mensaje para el agente; `hacer` lo resuelve la interfaz (`op` llama la operacion indicada)."""
    num = lambda n, one, many: f"{n:,} {one if n == 1 else many}".replace(",", ".")                                                 # noqa: E731
    ask = lambda text, order: {"texto": text, "pedir": order}                                                                       # noqa: E731
    run = lambda text, op: {"texto": text, "hacer": "op", "op": op}                                                                 # noqa: E731
    agent = lambda text, steps_, order: {"texto": text, "hacer": "agente", "etapas": steps_, "pedir": order}                        # noqa: E731
    jobs = svc.orch.load(folder)
    last = jobs[-1] if jobs else None
    raw = {c.name: len(c.pending_videos) + len(c.pending_images) for c in svc.folders.scan(folder)}
    waiting = sum(raw.values())
    once = SimpleNamespace(review=_Once(svc.review), species=_Once(svc.species))
    items = once.review.list_items(folder)["items"]
    try:
        crops = once.species.list_items(folder)["items"] if items else []
    except FileNotFoundError:                                # sin el modelo de especies, las primeras etapas siguen sirviendo
        crops = []
    review = [i for i in items if i["status"] == "pendiente"]
    confirm = [i for i in crops if i["prediction"] is not None and i["status"] == "pendiente"]
    cams = svc.stage3.cameras_status(folder) if items else []
    unnamed = sum(max(0, c["recortes"] - c["identificados"]) for c in cams)
    report = (AgentStore(folder).root / "informes").is_dir() and any((AgentStore(folder).root / "informes").iterdir())
    left = [waiting, len(review), unnamed, len(confirm), 0 if report else 1]
    begun = bool(items)
    # Se puede trabajar por partes: si las camaras ya procesadas tienen algo por hacer, eso va primero y las demas esperan.
    whole_cams = {i["camera"] for i in items if not raw.get(i["camera"])}
    going = any(i["camera"] in whole_cams for i in [*review, *confirm]) or any(c["camara"] in whole_cams and c["recortes"] > c["identificados"] for c in cams)
    now = next((k for k, n in enumerate(left) if n and not (k == 0 and going)), 5) if begun or waiting else 0
    steps = [{"id": i, "titulo": t, "estado": "hecho" if k < now else "actual" if k == now else "pendiente",
              "faltan": left[k] if (k == now and k < 4) or (k == 0 and now) else 0} for k, (i, t) in enumerate(STEPS)]

    halted = bool(last and last["estado"] in ("pausado", "interrumpido") and last["tipo"] != "reanalisis")      # la segunda pasada es opcional
    idle = halted and going and last["tipo"] in ("deteccion", "especies")      # un paso suelto en pausa no se atraviesa en lo que ya se puede hacer

    def say(msg, *acts):
        if msg and idle:
            acts = (*acts, {"texto": "Continuar lo que quedó en pausa", "hacer": "reanudar", "trabajo": last["id"], "enlace": True})
        elif msg and going and waiting and now:
            acts = (*acts, {**run(f"Procesar las otras cámaras ({waiting:,})".replace(",", "."), "start_detection"), "enlace": True})
        return {"pasos": steps, "mensaje": msg, "acciones": list(acts)}

    def everything(phase, rows, one, many, doubt):
        ready = [p for p in live if p["estado"] == "pendiente"]
        hard = sum(p["critica"] for p in live)
        notes = [f"{num(len(ready), 'propuesta de INGA', 'propuestas de INGA')} se aplican"] if ready else []
        weak = sum(p["confianza"] is not None and p["confianza"] < 0.6 for p in ready)
        notes += [f"{num(weak, 'de ellas es dudosa', 'de ellas son dudosas')} (fiabilidad menor de 60 %)"] if weak else []
        notes += ["Lo demás queda como lo clasificó " + ("MegaDetector" if phase == "deteccion" else "SpeciesNet")]
        notes += [doubt] if doubt else []
        why = "; ".join(list(dict.fromkeys(m for p in live if p["critica"] for m in p["motivos_criticos"]))[:3])
        notes += [f"Incluye {num(hard, 'propuesta con alerta', 'propuestas con alerta')}: {why}"] if hard else []
        wait = len(held(folder, phase, rows))
        notes += [f"{num(wait, 'queda', 'quedan')} para usted: hay que elegir a mano"] if wait else []
        n = len(rows) - wait
        return [{"texto": f"Aprobar todo ({n})", "hacer": "todo", "fase": phase, "titulo": f"¿Aprobar {num(n, one, many)}?", "detalle": notes}] if n > 0 else []

    chat = getattr(svc, "chat", None)
    if chat and chat.direct.running(folder):
        return say("")                                       # su avance ya esta en pantalla
    if svc.jobs.is_running() or svc.stage3.is_running() or any(j["estado"] in ("en_cola", "en_curso") for j in jobs):
        return say("")                                       # la tarjeta del trabajo ya dice que pasa y que se puede hacer
    live, touched = _open_files(folder)
    pend = [p for p in _open_files(folder, actions=True)[0] if p["estado"] == "pendiente"]
    bulk = []
    if now == 1:
        signals = AgentStore(folder).table("senales")
        n = sum(bool((signals.get(i["id"]) or {}).get("sin_registrar")) and i["id"] not in touched for i in review)
        bare = sum(not i["animals"] for i in review)
        doubt = [f"{num(n, 'archivo tiene', 'archivos tienen')} un posible animal omitido sin mirar"] if n else []
        doubt += [f"{num(bare, 'quedaría', 'quedarían')} «sin animales»: deles un vistazo antes, ahí se escapan los pequeños"] if bare else []
        bulk = everything("deteccion", review, "archivo", "archivos", "; ".join(doubt))
    elif now == 3:
        n = sum((i["score"] or 0) < 0.65 and i["id"] not in touched for i in confirm)
        bulk = everything("especies", confirm, "especie", "especies", f"{num(n, 'tiene', 'tienen')} fiabilidad menor de 65 % y nadie las ha mirado" if n else "")
    cases = len({_key(p) for p in pend})                     # lo que la persona ve en la lista: una por especie
    inbox = [{"texto": f"Decisiones ({cases})", "hacer": "revisar"}] if pend else []
    no = 0 if pend else len(rejected(once, folder))
    again = [{"texto": f"Revisar los rechazados ({no})", "hacer": "repaso"}] if no else []
    inbox += again
    quick = [{"texto": "Repaso rápido desde la primera especie", "hacer": "repaso", "todo": True}] if any(i["prediction"] for i in crops) else []
    later = f" Hay {num(cases, 'decisión suya que puede', 'decisiones suyas que pueden')} esperar." if pend else ""
    if plan := next((p for p in reversed(pend) if p["tipo"] == "accion" and p["datos"].get("accion") == "programar_proceso"), None):
        # Lo que la persona pidio va antes que el recorrido: si no, «Procesar» arrancaba todas las camaras en vez de las del plan.
        d = plan["datos"]["datos"]
        cams = ", ".join(d.get("camaras") or []) or "todas las cámaras"
        return say(f"El plan que pidió espera su aprobación. Cámaras: {cams}.",
                   {"texto": "Aprobar el plan y empezar", "hacer": "plan", "propuesta": plan["id"], "titulo": "¿Aprobar el plan y empezar?",
                    "detalle": [*(PLAN[s] for s in d["pasos"]), f"Cámaras: {cams}", *(f"Atención: {m}" for m in plan["motivos_criticos"])]},
                   {"texto": "Descartar el plan", "hacer": "descartar", "propuesta": plan["id"]}, *inbox)
    if halted and not idle:
        return say(f"El proceso quedó en pausa. ¿Lo continuamos?{later}", {"texto": "Continuar", "hacer": "reanudar", "trabajo": last["id"]}, *inbox, *bulk)
    if now == 0:
        return say(f"Hay {num(waiting, 'archivo', 'archivos')} sin procesar. ¿Busco los animales?{later}", run(f"Procesar todas las cámaras ({sum(bool(n) for n in raw.values())})" if sum(bool(n) for n in raw.values()) > 1 else "Procesar ahora", "start_detection"), *inbox) if waiting else say("")
    # Lo que puede avanzar sin esperar a nadie va primero; las decisiones se acumulan en la bandeja.
    # En las detecciones la IA solo mira lo dudoso: lo claro lo confirma la persona, y mirarlo todo exige su permiso.
    seen = AgentStore(folder).table("revisados")
    own = {"texto": "Revisar yo", "hacer": "ver", "vista": "viewReview"}
    whole = []
    if now == 1:
        full = svc.mosaics.full(folder)
        cost = svc.mosaics.plan(folder, "deteccion")
        images = cost["imagenes_estimadas"]
        if full:
            whole = [{"texto": "Volver a mirar solo lo dudoso", "hacer": "completa", "modo": "no", "enlace": True}]
        else:
            every = svc.mosaics.plan(folder, "deteccion", full=True)
            if every["en_mosaico"] + every["mirar_de_cerca"] > cost["en_mosaico"] + cost["mirar_de_cerca"]:
                tokens = max(1, round(every["tokens_de_imagen_estimados"] / 1000))
                whole = [{"texto": "Revisión completa con IA…", "hacer": "completa", "enlace": True, "titulo": "Alto gasto: revisión completa con IA",
                          "detalle": [f"La IA miraría {num(every['archivos'], 'archivo', 'archivos')}, también los claros",
                                      f"Gasta cerca de {num(every['imagenes_estimadas'], 'imagen', 'imágenes')} y {tokens:,} mil tokens solo en imágenes".replace(",", ".") + "; el total será mayor",
                                      f"Mirar solo lo dudoso gasta {num(images, 'imagen', 'imágenes')}"],
                          "etapas": ["deteccion"], "pedir": "Haz la revisión completa de las detecciones pendientes; ya la autoricé. Deja las propuestas en Decisiones."}]
        if images:
            look = cost["en_mosaico"] + cost["mirar_de_cerca"] + cost["contar_individuos"]
            msg = f"La revisión completa está activada: {num(look, 'archivo', 'archivos')} por mirar, {num(images, 'imagen', 'imágenes')}." if full \
                else f"{num(len(review), 'archivo', 'archivos')} por revisar; {num(look, 'es dudoso', 'son dudosos')}. Aquí usted es más rápido que la IA: ella solo ayuda con lo dudoso ({num(images, 'imagen', 'imágenes')})."
            help_ = agent("Sí, siga" if full else "Que la IA mire lo dudoso", ["deteccion", "especies"],
                       "Revisa las detecciones " + ("pendientes" if full else "dudosas, solo las que indique plan_review") + ". No esperes aprobaciones: deja las propuestas en Decisiones y sigue con las especies de las cámaras listas.")
            return say(msg + later, *([help_, *inbox, *bulk, own] if full else [own, help_, *inbox, *bulk]), *whole)
    ready = [c["camara"] for c in cams if c["lista"] and c["recortes"] > c["identificados"]]
    if ready and not (last and last["estado"].startswith("esperando")):
        part = "" if now == 2 else f" en {num(len(ready), 'cámara lista', 'cámaras listas')}"
        return say(f"¿Identifico las especies{part}?{later}", {**run("Identificar especies", "start_species_classification"), "args": {"camaras": ready}}, *inbox, *bulk, *([own] if now == 1 else []), *whole)
    asked = sum(bool(e.get("fondo")) for e in svc.mosaics._second(folder)) if confirm else 0
    if asked:
        return say(f"Pidió mirar a detalle {num(asked, 'caso', 'casos')}. ¿Empiezo?", {**agent("Sí, mírelos", ["especies"], "Mira a fondo lo que rechacé."), "solo_pedido": True}, *inbox, *bulk)
    vague = svc.mosaics.vague(folder) if confirm else []
    if vague:
        n = sum(len(svc.mosaics._vague_crops(p)) for p in vague)
        return say(f"{num(n, 'recorte quedó', 'recortes quedaron')} sin llegar a la especie. ¿{'Lo' if n == 1 else 'Los'} miro de cerca?{later}",
                   {"texto": "Llegar a la especie", "hacer": "afinar", "etapas": ["especies"], "pedir": "Sigue con las especies: mira de cerca las que quedaron sin especie y llega a la especie."}, *inbox, *bulk)
    compare = [i for i in confirm if i["id"] not in touched and i.get("video_id") not in touched and not seen.get(f"especies|{i['id']}")]
    if compare:
        return say(f"{'Queda' if len(compare) == 1 else 'Quedan'} {num(len(compare), 'especie', 'especies')} por comparar. ¿Sigo revisando y le guardo lo dudoso en Decisiones?"
                   + (f" También {'falta' if len(review) == 1 else 'faltan'} {num(len(review), 'archivo', 'archivos')} por aprobar." if now == 1 else "") + later,
                   agent("Sí, compárelas", ["especies"], "Continúa con la revisión de las especies pendientes, con el menor número de imágenes posible. No esperes aprobaciones: deja las propuestas en Decisiones y sigue."),
                   *inbox, *bulk)
    if pend:
        return say(f"Ya hice lo que podía sin usted. {num(cases, 'decisión lo espera', 'decisiones lo esperan')}.", {"texto": f"Ver decisiones ({cases})", "hacer": "revisar"}, *([own] if now == 1 else []), *bulk, *whole)
    if again:
        return say(f"Ya decidió todo. {num(no, 'rechazado queda', 'rechazados quedan')} por ver a mano, sin gastar IA; al terminar, crAIX vuelve a la primera especie para el repaso rápido.",
                   *again, *bulk, *([own] if now == 1 else []), *whole)
    if now in (1, 3) and not bulk:                           # solo queda lo que la persona tiene que elegir
        rows = review if now == 1 else confirm
        return say(f"{num(len(rows), 'registro necesita', 'registros necesitan')} que usted elija: {'; '.join(dict.fromkeys(held(folder, 'deteccion' if now == 1 else 'especies', rows).values()))}.",
                   {"texto": "Abrirlos", "hacer": "ver", "vista": "viewReview" if now == 1 else "viewSpecies"}, *whole)
    if now == 1:
        return say(f"Lo dudoso ya está visto. {num(len(review), 'archivo queda', 'archivos quedan')} como {'lo' if len(review) == 1 else 'los'} clasificó MegaDetector. ¿Los aprueba para identificar especies?", *bulk, own, *whole)
    if now == 3:
        return say(f"{num(len(confirm), 'especie ya mirada', 'especies ya miradas')} por confirmar. ¿Las aprobamos?", *bulk, *quick)
    if now == 2:
        return say("")                                       # un trabajo en espera las identificara solo
    table = ask("Sacar la tabla", "Genera la tabla de identificaciones y dime cuántos registros hay por especie.")
    if now == 4:
        return say("Todo está revisado. ¿Preparo el informe?", ask("Crear el informe", "Genera el informe de la campaña."), *quick, table)
    if others := elsewhere(folder, recent=True):             # el agente pudo trabajar en otra campaña dentro de esta conversacion
        n = sum(o["total"] for o in others)
        return say(f"Esta campaña está completa, pero {num(n, 'decisión lo espera', 'decisiones lo esperan')} en otra.", table, *quick)
    return say("La campaña está completa. ¿Algo más?", table, ask("Interpretar los resultados",
               "Interpreta los resultados de la campaña como biólogo: riqueza, especies más registradas, horas de actividad y qué conviene verificar. Usa solo los datos de crAIX."), *quick)
