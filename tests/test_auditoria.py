"""Auditoria a ciegas y reglas que se aprenden de ella: con que se mide, que ve la IA y que cambia despues."""

import json

import pytest

pytest.importorskip("mcp")
from craix.agent import audit  # noqa: E402
from craix.agent.store import AgentStore  # noqa: E402

from test_agent import AGENT, env, model_dir  # noqa: E402,F401
from test_directo import AI, API, go  # noqa: E402,F401
from test_species import CIERVO, PECARI  # noqa: E402

U = lambda label: label.split(";")[0]                                              # noqa: E731


def verified(env, label=PECARI, origin="busqueda"):  # noqa: F811
    env.to_species()
    ids = [i["id"] for i in env.svc.species.list_items(env.data)["items"]]
    for c in ids:
        env.svc.species.decide(env.data, c, "corregir", "Ana", label, origin)
    return ids


def test_only_what_a_person_looked_at_one_by_one_measures_the_ai(env):  # noqa: F811
    a, b, c = verified(env)
    assert len(env.svc.audit.usable(env.data)[0]) == 3
    env.svc.species.decide(env.data, a, "corregir", "Ana", PECARI, "aceptacion_en_bloque")
    env.svc.species.decide(env.data, b, "corregir", "Ana", PECARI, "propuesta_agente")
    env.svc.species.decide(env.data, c, "corregir", "IA · m", PECARI, "busqueda")
    good, skip = env.svc.audit.usable(env.data)
    assert good == [] and skip == {"aceptados_en_bloque": 1, "propuestos_por_la_ia": 1, "aceptados_por_la_ia": 1}
    assert "uno por uno" in env.op("start_audit", ok=False, agente=AGENT)


def test_the_sheet_says_nothing_about_the_answer(env):  # noqa: F811
    ids = verified(env)
    r = env.op("start_audit", agente=AGENT)
    text = json.dumps(r, ensure_ascii=False).lower()
    assert r["casillas"] >= 1 and not any(x in text for x in ("tajacu", "tayassu", "speciesnet", "roi_animal", "cam1", *[i.lower() for i in ids]))
    r2 = env.op("answer_audit", auditoria=r["auditoria"], hoja=r["hoja"], respuestas={"1": U(PECARI)}, agente=AGENT)
    assert "acierto" not in json.dumps(r2) and r2["nivel"] == "cerca"                       # ni si acerto, hasta terminar


def test_audit_from_the_panel_is_blind_and_changes_nothing(env, go):  # noqa: F811
    verified(env)
    before = env.records()
    env.svc.mosaics.s.operate("set_campaign_zone", str(env.data), {"zona": "Bajo Cauca"})
    AI.asked = []
    env.svc.chat._provider = lambda p, m, tools, system: AI(lambda ai, d: {str(n): {"respuesta": U(PECARI), "confianza": 0.9} for n in range(1, d["casillas"] + 1)}, tools)
    plan = env.http.get(f"{API}/plan", params={"carpeta": str(env.data)}).json()["datos"]["auditoria"]
    r = env.http.post(f"{API}/auditar", json={"carpeta": str(env.data), "proveedor": "claude", "modelo": "m"})
    assert r.status_code == 200, r.text
    env.svc.chat.direct.thread.join(60)
    run = env.svc.chat.direct.run
    assert run["estado"] == "terminado" and run["imagenes"] == plan["imagenes"] == 2 and run["propuestas"] == [], run
    for a in AI.asked:
        low = a.texts[0].lower()
        assert "bajo cauca" in low and "speciesnet" not in low and "tajacu" not in low and "persona" not in low
    near = run["auditoria"]["niveles"][1]
    assert near["nivel"] == "cerca" and near["aciertos"] == near["casos"] == plan["muestra"]
    assert env.records() == before
    # otra vez con el mismo modelo: el mismo recorte no cuenta doble
    env.http.post(f"{API}/auditar", json={"carpeta": str(env.data), "proveedor": "claude", "modelo": "m"})
    env.svc.chat.direct.thread.join(60)
    assert env.svc.chat.direct.run["auditoria"]["niveles"][1]["casos"] == near["casos"]


@pytest.mark.parametrize("said,want", [(PECARI, "acierto"), (CIERVO, "error"), ("mamifero_familia", "general"), (None, "no_sabe")])
def test_score(env, said, want):  # noqa: F811
    tax = env.svc.engine.taxonomy()
    truth = tax.taxon(PECARI)
    t = None if said is None else next(tax.taxon(k) for k in tax.by_uuid if tax.taxon(k).nivel == "familia" and tax.taxon(k).familia == truth.familia) \
        if said == "mamifero_familia" else tax.taxon(said)
    assert audit.score(truth, t) == want


def cases(env, model, right, wrong, crop="x", campaign="otra"):  # noqa: F811
    tax = env.svc.engine.taxonomy()
    p, c = tax.taxon(PECARI).nombre_cientifico, tax.taxon(CIERVO).nombre_cientifico
    data = audit.load()
    for k in range(right + wrong):
        data["casos"][f"{campaign}|{crop}{k}|cerca|{model}"] = {
            "campana": campaign, "recorte": f"{crop}{k}", "nivel": "cerca", "modelo": model, "verdad": p, "dijo": p if k < right else c,
            "nivel_dicho": "especie", "resultado": "acierto" if k < right else "error", "speciesnet": "acierto"}
    audit._save(data)
    return audit.pair_key(p, c)


def test_a_rule_needs_enough_cases_says_its_data_and_is_only_for_that_model(env):  # noqa: F811
    a = env.svc.audit
    par = cases(env, "m", 4, 5)
    assert a.learn(env.data, "m", "A-1") == [] and audit.blocked_pairs() == {}              # 9 casos: aun no
    cases(env, "m", 4, 6)
    new, = a.learn(env.data, "m", "A-2")
    assert (new["accion"], new["par"], new["casos"], new["aciertos"], new["min_casos"], new["acierto_min"]) == ("nueva", par, 10, 4, 10, 0.8)
    assert set(audit.blocked_pairs("m")) == {par} and audit.blocked_pairs("otro") == {}
    assert [h["evento"] for h in AgentStore(env.data).history()].count("regla_aprendida") == 1
    assert a.learn(env.data, "m", "A-3") == []                                              # sin cambio no se anota nada
    rule = env.op("audit_status")["reglas"][0]
    env.human("regla", motivo=rule["id"], modo="no")
    assert audit.blocked_pairs("m") == {} and env.op("audit_status")["historial"][0]["quien"] == "Ana"
    a.learn(env.data, "m", "A-4")
    assert audit.blocked_pairs("m") == {}                                                   # lo que la persona apago no vuelve solo
    cases(env, "m", 30, 0, crop="y")
    out, = a.learn(env.data, "m", "A-5")
    assert out["accion"] == "retirada" and env.op("audit_status")["reglas"] == []


def test_a_confused_pair_goes_to_the_person_without_spending(env, go, monkeypatch):  # noqa: F811
    env.to_species()
    items = env.svc.species.list_items(env.data)["items"]
    say = lambda ai, d: {n: {"respuesta": U(PECARI), "confianza": 0.9, "rasgos": "collar"} for n in d["detalle"]}    # noqa: E731
    par = cases(env, "m", 2, 10)
    env.svc.audit.learn(env.data, "m", "A-1")
    monkeypatch.setattr(type(env.svc.mosaics), "_rivals", staticmethod(lambda i: par))
    assert env.op("plan_review")["directo_a_la_persona"]["recortes"] == len(items) and "2 de 12" in env.op("plan_review")["directo_a_la_persona"]["motivos"][0]
    r = go(say, etapas=["especies"])
    assert r["imagenes"] == 0 and r["propuestas"] == [] and r["para_la_persona"] == len(items)
    assert {i["status"] for i in env.svc.species.list_items(env.data)["items"]} == {"pendiente"}
    assert go(say, etapas=["especies"], modelo="otro")["imagenes"] == 1                      # a otro modelo no lo midieron


def test_undoing_the_answer_takes_the_case_out(env):  # noqa: F811
    ids = verified(env)
    r = env.op("start_audit", agente=AGENT)
    while r.get("hoja"):
        r = env.op("answer_audit", auditoria=r["auditoria"], hoja=r["hoja"], respuestas={str(k): U(CIERVO) for k in range(1, r["casillas"] + 1)}, agente=AGENT)
    n = len(audit.load()["casos"])
    assert n and all(c["resultado"] == "error" for c in audit.load()["casos"].values())
    for c in ids:
        env.svc.species.decide(env.data, c, "corregir", "Ana", CIERVO, "busqueda")
    env.svc.audit.learn(env.data, AGENT["modelo"], "A-9")
    assert audit.load()["casos"] == {}


def test_a_bad_answer_registers_nothing(env):  # noqa: F811
    verified(env)
    r = env.op("start_audit", agente=AGENT)
    assert "No reconozco" in env.op("answer_audit", ok=False, auditoria=r["auditoria"], hoja=r["hoja"], respuestas={"1": "unicornio"}, agente=AGENT)
    assert audit.load()["casos"] == {}


# ------------------------------------------------------------------ ayudas: fichas de rasgos y opciones
def on(env, **k):  # noqa: F811
    env.settings.raw["agente"].update(k)


def ask_near(env, go):  # noqa: F811
    env.to_species()
    go(lambda ai, d: {n: {"respuesta": "?", "confianza": 0.5} for n in d["detalle"]}, etapas=["especies"])
    return AI.asked[0].texts[0]


def test_nothing_changes_while_the_aids_are_off(env, go):  # noqa: F811
    text = ask_near(env, go)
    assert "Diferencias utiles" in text and "Fichas de rasgos" not in text and "opciones" not in text and "ya_confirmadas" not in text


def test_cards_replace_the_fixed_text_and_options_do_not_suggest_an_order(env, go):  # noqa: F811
    on(env, fichas_de_rasgos=True, opciones_cerradas=True)
    text = ask_near(env, go)
    assert "Fichas de rasgos" in text and "Tayassu pecari = " in text and "Diferencias utiles" not in text and "no fuerce" in text
    for c in json.loads(text.split("\nDatos: ")[1])["detalle"].values():
        assert c["opciones"] == sorted(c["opciones"]) and not any("%" in o for o in c["opciones"])


def test_a_badly_written_file_is_said_before_spending(env, go):  # noqa: F811
    from craix.agent import aids
    verified(env)
    aids.path().write_text("fichas:\n  - titulo: [", encoding="utf-8")
    assert "línea" in env.op("start_audit", ok=False, ayudas="fichas", agente=AGENT)
    aids.path().write_text("fichas:\n  - titulo: x\n    grupos: {Pecari: collar}\n", encoding="utf-8")
    assert "ficha 1" in env.op("start_audit", ok=False, ayudas="fichas", agente=AGENT)
    assert env.op("audit_status")["sin_terminar"] == []
    assert env.op("start_audit", agente=AGENT)["ayudas"] == "ninguna"                      # sin ayudas no hacen falta


def test_with_aids_the_same_crops_are_compared_and_the_answer_is_not_leaked(env, monkeypatch):  # noqa: F811
    from craix.lector import memoria
    ids = verified(env)
    seen = []
    monkeypatch.setattr(memoria, "known_species", lambda tax, skip=frozenset(): seen.append(skip) or [])
    env.svc.chat._provider = lambda p, m, tools, system: AI(lambda ai, d: (seen.append(system) or {str(n): U(CIERVO if "Fichas" not in ai.texts[0] and "Describa" in ai.texts[0] else PECARI)
                                                                                                    for n in range(1, d["casillas"] + 1)}), tools)
    for aid in ("ninguna", "opciones"):
        r = env.http.post(f"{API}/auditar", json={"carpeta": str(env.data), "proveedor": "claude", "modelo": "m", "ayudas": aid})
        assert r.status_code == 200, r.text
        env.svc.chat.direct.thread.join(60)
        assert env.svc.chat.direct.run["estado"] == "terminado", env.svc.chat.direct.run
    skip = next(s for s in seen if isinstance(s, set))
    assert skip and {c for _, c in skip} <= set(ids)                                        # los auditados no cuentan como «ya confirmados»
    assert sum("nombre científico\", \"2\"" in s for s in seen if isinstance(s, str)) == 1   # respuesta corta: solo en el mosaico con ayudas
    base, helped = env.op("audit_status")["modelos"]
    n = base["niveles"][1]["casos"]
    assert (base["ayudas"], helped["ayudas"]) == ("ninguna", "opciones") and helped["mismos_recortes"] == {"recortes": n, "sin_ayudas": 0, "con_ayudas": n}


def test_rules_come_only_from_how_it_is_reviewed_today(env):  # noqa: F811
    cases(env, "m", 2, 10)
    on(env, fichas_de_rasgos=True)
    assert env.svc.audit.learn(env.data, "m", "A-1") == []
    on(env, fichas_de_rasgos=False)
    assert len(env.svc.audit.learn(env.data, "m", "A-2")) == 1


def test_only_the_person_turns_the_aids_on(env):  # noqa: F811
    from craix.config import load_settings
    assert env.human("ayudas", modo="opciones")["ayudas"] == "opciones"
    saved = load_settings(env.settings.source).section("agente")
    assert saved["opciones_cerradas"] is True and saved["fichas_de_rasgos"] is True and saved["respuesta_corta"] is True
    env.human("ayudas", modo="ninguna")
    assert load_settings(env.settings.source).section("agente")["fichas_de_rasgos"] is False
    assert AgentStore(env.data).history()[-1]["evento"] == "ayudas"


def test_the_delivered_cards_can_be_read():
    from craix.agent import aids
    assert len(aids.cards()) >= 5 and all(x in aids.text() for x in ("Pecari tajacu", "Tayassu pecari", "Dasyprocta", "Leopardus wiedii"))
