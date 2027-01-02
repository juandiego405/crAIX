"""Catálogo navegable de arquitectura. Solo biblioteca estándar, sin arrancar crAIX."""
import argparse
import ast
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src/craix"
OUT = ROOT / "docs/catalogo-tecnico.md"


def summary(node):
    note = (ast.get_docstring(node) or "").split("\n")[0].strip()
    return note.replace("|", " / ").replace("<", "&lt;") if len(note) <= 220 else ""


def catalog():
    groups = defaultdict(list)
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        url = "../src/craix/" + rel
        groups["Módulos Python"].append(f"[`{rel}`]({url}) | {summary(tree)}")
        prefix = ""
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "APIRouter":
                prefix = next(ast.literal_eval(k.value) for k in node.keywords if k.arg == "prefix")
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "AgentOps":
                for fn in node.body:
                    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and not fn.name.startswith("_"):
                        groups["Operaciones AgentOps"].append(f"[`{fn.name}`]({url}#L{fn.lineno}) | {summary(fn)}")
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not isinstance(dec, ast.Call):
                    continue
                name = ast.unparse(dec.func)
                if name == "tool" and rel == "mcp_server/server.py":
                    flags = ast.unparse(dec).replace("|", "/")
                    groups["Herramientas MCP"].append(f"[`{node.name}`]({url}#L{node.lineno}) | `{flags}` {summary(node)}")
                obj, _, method = name.partition(".")
                if obj in ("app", "router") and method in ("get", "post", "put", "patch", "delete", "websocket"):
                    route = (prefix if obj == "router" else "") + ast.literal_eval(dec.args[0])
                    groups["Rutas de " + rel].append(f"[`{method.upper()} {route}`]({url}#L{node.lineno}) | `{node.name}`")
    for path in sorted((SRC / "api/static").iterdir()):
        if path.suffix in (".js", ".html", ".css"):
            groups["Interfaz"].append(f"[`{path.name}`](../src/craix/api/static/{path.name}) | {path.suffix[1:].upper()}")
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        groups["Pruebas"].append(f"[`{path.name}`](../tests/{path.name}) | {summary(ast.parse(path.read_text(encoding='utf-8-sig')))}")
    out = ["# Catálogo técnico de crAIX", "", "[Volver al atlas](atlas.md)", "",
           "Generado con `python scripts/generar_atlas.py`. Usa `--check` para detectar diferencias. Los enlaces apuntan al código de esta rama.", "",
           "Inventario estático de declaraciones. Excluye rutas automáticas, montajes estáticos y registros dinámicos. La disponibilidad depende de la instalación y del modo. Las anotaciones MCP describen las herramientas. Los permisos se comprueban por separado.", ""]
    for i, (name, rows) in enumerate(groups.items()):
        out.append(f"- [{name} ({len(rows)})](#grupo-{i})")
    for i, (name, rows) in enumerate(groups.items()):
        out += ["", f'<a name="grupo-{i}"></a>', "", f"## {name}", "",
                "<details>", f"<summary>Mostrar {len(rows)} entradas</summary>", "",
                "Código | Referencia", "--- | ---", *sorted(rows), "", "</details>"]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    content = catalog()
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != content:
            raise SystemExit("Catálogo desactualizado")
    else:
        OUT.write_text(content, encoding="utf-8", newline="\n")
    print("\n".join(line for line in content.splitlines() if line.startswith("- [")))
