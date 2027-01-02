"""Rutas de «Analizar comportamiento» (pestaña Resumen). Solo las usa la pagina de crAIX: unas gastan dinero y otra descarga 3,4 GB."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from ..chat.providers import ProviderError
from ..review.service import ReviewError
from ..storage.escritor import StoreError
from .servicio import Behavior


class Ask(BaseModel):
    carpeta: str = ""
    opcion: str = ""
    modelo: str = ""
    ids: list[str] | None = None
    video: str = ""                     # solo ese, desde su tarjeta
    cerrar: bool = False                # cerrar la conversacion con Claude que este abierta (queda en el historial)


class Decision(BaseModel):
    carpeta: str
    id: str
    persona: str = ""
    conductas: list[str] | None = None
    descripcion: str | None = None
    detalle: str | None = None
    usar: bool = False                  # /elegir: dejar el analisis nuevo en vez del ya revisado
    seen: str | None = None


class Many(BaseModel):
    carpeta: str
    persona: str = ""
    videos: dict[str, str]              # id -> la version que la persona tenia a la vista
    aprobar: bool


class Who(BaseModel):
    carpeta: str
    persona: str = ""


def install(app, svc, guard) -> Behavior:
    b = svc.behavior = Behavior(svc)
    router = APIRouter(prefix="/api/comportamiento", dependencies=[Depends(guard)])

    def run(fn):
        try:
            return {"datos": fn()}
        except StoreError:                                   # 409: la pantalla pregunta o avisa
            raise
        except (ReviewError, ProviderError, OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc))

    @router.get("/opciones")
    def options(carpeta: str):
        return run(lambda: b.options(carpeta))

    @router.get("/avance")
    def progress(carpeta: str):
        return run(lambda: b.progress(carpeta))

    @router.get("/resultados")
    def results(carpeta: str):
        return run(lambda: b.results(carpeta))

    @router.post("/iniciar")
    def start(a: Ask):
        return run(lambda: b.start(a.carpeta, a.opcion, a.modelo, a.ids, a.cerrar, a.video))

    @router.post("/detener")
    def stop():
        return run(b.stop)

    @router.post("/descargar")
    def download():
        return run(b.files.download)

    @router.post("/descargar/detener")
    def cancel():
        return run(b.files.cancel)

    @router.post("/decidir")
    def decide(d: Decision):
        return run(lambda: b.decide(d.carpeta, d.id, d.persona, d.conductas, d.descripcion, d.seen, d.detalle))

    @router.get("/por_confirmar")
    def to_decide(carpeta: str):
        return run(lambda: b.to_decide(carpeta))

    @router.post("/decidir_varios")
    def decide_many(d: Many):
        return run(lambda: b.decide_many(d.carpeta, d.videos, d.persona, d.aprobar))

    @router.post("/elegir")
    def choose(d: Decision):
        return run(lambda: b.choose(d.carpeta, d.id, d.persona, d.usar, d.seen))

    @router.post("/eliminar")
    def remove(d: Decision):
        return run(lambda: b.remove(d.carpeta, d.id, d.persona, d.seen))

    @router.post("/deshacer")
    def undo(d: Who):
        return run(lambda: b.undo(d.carpeta, d.persona))

    @router.post("/rehacer")
    def redo(d: Who):
        return run(lambda: b.undo(d.carpeta, d.persona, again=True))

    @router.get("/tabla.csv")
    def table(carpeta: str):
        text = run(lambda: b.table(carpeta))["datos"]
        return Response(text.encode("utf-8"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="comportamiento.csv"'})

    app.include_router(router)
    return b
