"""Revision aparte: los revisores no reciben lo mismo, y la conversacion no carga con lo que vieron."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("mcp")
from craix.agent import api, mosaics  # noqa: E402
from craix.agent.store import AgentStore  # noqa: E402
from craix.chat import claude_cli, revisor  # noqa: E402

from test_agent import AGENT, env, model_dir  # noqa: E402,F401
from test_species import PECARI  # noqa: E402

API = "/api/agent/chat"


def ids(env, mid):  # noqa: F811
    return {i for e in AgentStore(env.data).table("mosaicos")[mid]["entradas"].values() for i in e["ids"]}


def test_two_reviewers_never_get_the_same(env, monkeypatch):  # noqa: F811
    env.to_species()
    monkeypatch.setattr(mosaics, "group_events", lambda items, minutes: [[i] for i in items])
    monkeypatch.setattr(mosaics, "PER_SHEET", 1)
    monkeypatch.setattr(mosaics, "PER_NEAR", 1)
    with ThreadPoolExecutor(4) as pool:
        got = [f.result() for f in [pool.submit(env.op, "get_review_mosaic", fase="especies", reservar=True) for _ in range(4)]]
    mids = [m["mosaico"] for m in got if m["mosaico"]]
    seen = [ids(env, m) for m in mids]
    assert len(mids) > 1 and len(set(mids)) == len(mids) and sum(map(len, seen)) == len(set().union(*seen))


def test_a_reviewer_gets_a_few_and_stops(env, monkeypatch):  # noqa: F811
    env.to_species()
    monkeypatch.setattr(mosaics, "group_events", lambda items, minutes: [[i] for i in items])
    monkeypatch.setattr(mosaics, "PER_SHEET", 1)
    monkeypatch.setattr(mosaics, "PER_NEAR", 1)
    monkeypatch.setattr(api, "IN_A_ROW", 2)
    m = env.op("get_review_mosaic", fase="especies", reservar=True)
    bad = env.op("resolve_review_mosaic", ok=False, mosaico=m["mosaico"], respuestas={"1": "unicornio"}, agente=AGENT)
    assert "No reconozco" in bad and env.svc.mosaics.reserved(env.data, m["mosaico"]) == 1      # lo corrige el mismo revisor
    say = lambda mid: env.op("resolve_review_mosaic", mosaico=mid, respuestas={"1": PECARI}, rasgos={"1": "collar claro"}, confianza={"1": 0.9}, agente=AGENT, siguiente=True)     # noqa: E731
    r = say(m["mosaico"])
    assert env.svc.mosaics.reserved(env.data, r["siguiente"]["mosaico"]) == 2 and not env.svc.mosaics.reserved(env.data, m["mosaico"])
    last = say(r["siguiente"]["mosaico"])["siguiente"]
    assert last["mosaico"] is None and "siga" in last["nota"]


def test_the_index_finds_it_without_loading_everything(env):  # noqa: F811
    env.to_species()
    m = env.op("get_review_mosaic", fase="especies")
    assert env.op("get_review_index")["total"] == 0 and "aún no" in env.op("get_review_index", ok=False, mosaico=m["mosaico"])
    env.op("resolve_review_mosaic", mosaico=m["mosaico"], respuestas={"1": PECARI}, rasgos={"1": "collar claro"}, confianza={"1": 0.9}, agente=AGENT)
    row = env.op("get_review_index", busca=PECARI[:12].upper())["mosaicos"][0]
    assert row["mosaico"] == m["mosaico"] and row["dijo"] == {PECARI: 1} and row["casillas"] == ["1"] and "rasgos" not in json.dumps(row)
    cell = env.op("get_review_index", mosaico=m["mosaico"])["casillas"]["1"]
    assert cell["rasgos"] == "collar claro" and cell["confianza"] == 0.9 and cell["camara"]
    assert env.op("get_review_index", busca="no está")["mosaicos"] == []


def test_an_abandoned_one_comes_back_and_the_late_answer_is_refused(env, monkeypatch):  # noqa: F811
    env.to_species()
    first = env.op("get_review_mosaic", fase="especies", reservar=True)
    clock = mosaics.time.monotonic() + mosaics.LEASE_S + 1
    monkeypatch.setattr(mosaics.time, "monotonic", lambda: clock)
    again = env.op("get_review_mosaic", fase="especies", reservar=True)
    assert ids(env, again["mosaico"]) == ids(env, first["mosaico"])
    assert "otro revisor" in env.op("resolve_review_mosaic", ok=False, mosaico=first["mosaico"], respuestas={"1": "?"}, agente=AGENT)
    env.op("resolve_review_mosaic", mosaico=again["mosaico"], respuestas={"1": "?"}, agente=AGENT)


def test_the_conversation_keeps_working_as_before(env):  # noqa: F811
    env.to_species()
    a, b = env.op("get_review_mosaic", fase="especies"), env.op("get_review_mosaic", fase="especies")
    assert ids(env, a["mosaico"]) == ids(env, b["mosaico"])                     # sin reservar, pedirlo otra vez da lo mismo
    assert "siguiente" in env.op("resolve_review_mosaic", mosaico=a["mosaico"], respuestas={"1": "?"}, agente=AGENT, siguiente=True)


def test_the_same_chat_has_the_reviewer_and_it_can_be_switched_off(env, monkeypatch, tmp_path):  # noqa: F811
    winpty = pytest.importorskip("winpty")
    seen = []

    class Pty:
        def isalive(self): return False
        def read(self, n): raise EOFError
    monkeypatch.setattr(winpty.PtyProcess, "spawn", classmethod(lambda c, argv, **k: seen.append((argv, k["env"])) or Pty()))
    monkeypatch.setattr(claude_cli, "workspace", lambda: tmp_path)
    monkeypatch.setattr(claude_cli, "executable", lambda: "C:/x/claude.exe")
    ask = lambda **b: env.http.post(f"{API}/terminal", json={"carpeta": str(env.data), **b}).json()["datos"]                # noqa: E731
    file = tmp_path / ".claude" / "agents" / f"{revisor.NAME}.md"
    sid = ask(modo="claude", texto="Revise los pumas")["sesion"]
    args, env_ = seen[-1]
    assert args[1] == "Revise los pumas" and file.read_text(encoding="utf-8") == revisor.AGENT and env_["CRAIX_REVISOR"] == "1"
    assert not {"-p", "--print", "--tools", "--strict-mcp-config"} & set(args)            # el chat conserva todo lo suyo
    ask(modo="continuar", sesion=sid)
    assert seen[-1][1]["CRAIX_REVISOR"] == "1"
    env.svc.chat.cfg["revision_aparte"] = False
    ask(modo="claude", texto="Revise")
    assert not file.exists() and "CRAIX_REVISOR" not in seen[-1][1]


def test_only_that_claude_is_told(tmp_path):
    say = "from craix.mcp_server.server import INSTRUCTIONS as t; print('revisor-mosaico' in t)"
    run = lambda **e: subprocess.run([sys.executable, "-c", say], env={**os.environ, **e}, capture_output=True, text=True).stdout.strip()     # noqa: E731
    assert run(CRAIX_REVISOR="1") == "True" and run(CRAIX_REVISOR="") == "False"


def test_the_chat_cannot_look_at_mosaics_itself(monkeypatch):
    """Paso de verdad: Claude tenia el revisor y la instruccion, y miro 36 mosaicos en la conversacion."""
    import asyncio
    from craix.mcp_server import server
    asked = []

    async def call(name, *a, **k):
        asked.append(k)
        return []
    monkeypatch.setattr(server, "_call", call)
    monkeypatch.setattr(server, "APART", "si")
    monkeypatch.setattr(server.S, "client", "")
    get = lambda **k: asyncio.run(server.get_review_mosaic(**k))                             # noqa: E731
    monkeypatch.setattr(server.S, "model", "")
    with pytest.raises(Exception, match="open_project"):                                     # sin modelo no se gasta la imagen
        get(reservar=True)
    monkeypatch.setattr(server.S, "model", "claude-opus-5-6")
    with pytest.raises(Exception, match="revisor-mosaico.*especies.*CAM1"):
        get(camaras=["CAM1"])
    assert asked == []
    get(reservar=True)
    get(fase="conteo")
    monkeypatch.setattr(server, "APART", "")
    get()
    assert len(asked) == 3
