"""Servidor MCP de punta a punta: cliente MCP real por stdio contra un crAIX real en otro puerto (sin modelos)."""

import base64
import json
import sys
import threading
import time

import anyio
import pytest

pytest.importorskip("mcp")
import uvicorn  # noqa: E402
from mcp import ClientSession, StdioServerParameters, types  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

from test_agent import AGENT, WHY, env, model_dir  # noqa: E402,F401


@pytest.fixture()
def live(env, tmp_path):  # noqa: F811
    server = uvicorn.Server(uvicorn.Config(env.app, host="127.0.0.1", port=0, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    # el proceso MCP usa este crAIX: mismo codigo, solo cambia el puerto
    boot = tmp_path / "boot.py"
    boot.write_text("import sys\nfrom craix.mcp_server import server\n"
                    f"server.client.port = {port}\nserver.client.autostart = False\n"
                    "assert 'torch' not in sys.modules\nserver.mcp.run()\n", encoding="utf-8")
    yield env, boot
    server.should_exit = True
    t.join(timeout=10)


def _session(boot, scenario, elicit=None):
    async def run():
        with anyio.fail_after(60):
            async with stdio_client(StdioServerParameters(command=sys.executable, args=[str(boot)])) as (r, w):
                async with ClientSession(r, w, elicitation_callback=elicit) as s:
                    await s.initialize()
                    await scenario(s)
    anyio.run(run)


def test_stdio_session_images_and_approval_in_the_console(live):
    env, boot = live  # noqa: F811
    fid = env.fid("uno_de_dos.mp4")
    asked = []

    async def person(ctx, params):
        asked.append(params.message)
        return types.ElicitResult(action="accept", content={"decision": "aprobar", "nombre": "Ana"})

    async def scenario(s):
        async def call(tool, **args):
            res = await s.call_tool(tool, args)
            return res

        names = {t.name for t in (await s.list_tools()).tools}
        assert {"open_project", "get_video_contact_sheet", "propose_missing_individual", "apply_review_batch"} <= names
        assert not {n for n in names if "approve" in n}                 # aprobar no es una herramienta
        opened = await call("open_project", carpeta=str(env.data), modelo="modelo-mcp")
        assert not opened.isError and json.loads(opened.content[0].text)["modo"] == "propuesta"
        sheet = await call("get_video_contact_sheet", id=fid, cuadros=4)
        img = next(c for c in sheet.content if c.type == "image")
        assert img.mimeType == "image/jpeg" and base64.b64decode(img.data)[:2] == b"\xff\xd8"
        p = json.loads((await call("propose_missing_individual", id=fid, recuadros=[[0.62, 0.37, 0.19, 0.19]],
                                   justificacion=WHY, segundo=1)).content[0].text)
        assert p["agente"]["modelo"] == "modelo-mcp" and p["agente"]["cliente"].startswith("mcp")
        denied = await call("apply_review_batch")
        assert denied.isError and "ejecucion" in denied.content[0].text
        ok = await call("request_human_approval", propuestas=[p["id"]])
        assert not ok.isError, ok.content
        env.human("modo", modo="ejecucion")
        done = json.loads((await call("apply_review_batch")).content[0].text)
        assert [d["id"] for d in done["aplicadas"]] == [p["id"]]
    _session(boot, scenario, person)
    assert len(asked) == 1 and "conteo 1 -> 2" in asked[0]
    assert AgentCheck(env).validated_by("P-0001") == ("Ana", "consola")


class AgentCheck:
    def __init__(self, env):  # noqa: F811
        self.env = env

    def validated_by(self, pid):
        v = self.env.op("get_review_proposal", propuesta=pid)["validacion"]
        return v["responsable"], v["medio"]


def test_new_folder_needs_the_person(live, tmp_path):
    env, boot = live  # noqa: F811
    new = tmp_path / "nueva"
    (new / "CAM9").mkdir(parents=True)

    async def no(ctx, params):
        return types.ElicitResult(action="accept", content={"autorizar": False})

    async def yes(ctx, params):
        return types.ElicitResult(action="accept", content={"autorizar": True})

    async def denied(s):
        r = await s.call_tool("open_project", {"carpeta": str(new), "modelo": "m"})
        assert r.isError

    async def allowed(s):
        r = await s.call_tool("open_project", {"carpeta": str(new), "modelo": "m"})
        assert not r.isError, r.content
    _session(boot, denied)            # cliente sin soporte de preguntas
    _session(boot, denied, no)
    _session(boot, allowed, yes)
