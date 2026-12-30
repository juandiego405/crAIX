"""
python -m craix.mcp_server                                  servidor MCP por stdio (lo abre el cliente, p. ej. Claude Code)
python -m craix.mcp_server esperar T-xxxx --proyecto RUTA   termina cuando el trabajo acaba o necesita atencion
python -m craix.mcp_server autorizar RUTA                   una persona autoriza una carpeta para los agentes
python -m craix.mcp_server estado --proyecto RUTA           etapas y trabajos del proyecto
"""

from __future__ import annotations

import argparse
import json
import sys
import time


def _wait(client, folder: str, job_id: str, every: float) -> int:
    lost = 0
    while True:
        try:
            job, lost = client.op("get_job_status", folder, trabajo=job_id)["datos"], 0
        except Exception as exc:                  # noqa: BLE001 - un corte breve no termina la espera
            lost += 1
            if lost >= 5:
                print(f"No se pudo consultar crAIX: {exc}")
                return 2
            time.sleep(every)
            continue
        if job["estado"] not in ("en_cola", "en_curso"):
            print(json.dumps({k: job[k] for k in ("id", "tipo", "estado", "etapa", "mensaje", "fallidos", "resultados")},
                             ensure_ascii=False, indent=1))
            return 1 if job["estado"] == "error" else 0
        time.sleep(every)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="craix-mcp", description="Servidor MCP de crAIX")
    sub = ap.add_subparsers(dest="cmd")
    w = sub.add_parser("esperar")
    w.add_argument("trabajo")
    w.add_argument("--proyecto", required=True)
    w.add_argument("--cada", type=float, default=5.0)
    a = sub.add_parser("autorizar")
    a.add_argument("carpeta")
    e = sub.add_parser("estado")
    e.add_argument("--proyecto", required=True)
    args = ap.parse_args()

    if args.cmd is None:
        try:
            from .server import mcp
        except ImportError as exc:
            print(f"Falta el paquete opcional «mcp» ({exc}). Instale: pip install \"mcp>=1.27,<2\"", file=sys.stderr)
            return 1
        mcp.run()
        return 0
    from .client import CraixClient, CraixError
    client = CraixClient()
    try:
        if args.cmd == "esperar":
            return _wait(client, args.proyecto, args.trabajo, args.cada)
        if args.cmd == "autorizar":
            print("Autorizada:", client.human("autorizar", carpeta=args.carpeta)["datos"]["carpeta"])
        else:
            print(json.dumps(client.op("get_pipeline_status", args.proyecto)["datos"], ensure_ascii=False, indent=1))
    except CraixError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
