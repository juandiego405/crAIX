"""
Reporte imprimible (HTML) de la Analitica. Todo texto sale de reglas sobre cifras calculadas; no se redactan
tendencias, tamaños poblacionales ni causas. Cada reporte guarda junto a si una instantanea JSON con filtros,
fecha de corte, version de datos, IDs incluidos, exclusiones, politicas, fuentes y version de software, de modo
que actualizar una fuente despues no cambia un reporte ya emitido.
"""

from __future__ import annotations

import html

from .. import __version__


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def _bars(rows: list[tuple[str, float]], unit: str = "", width: int = 520) -> str:
    if not rows:
        return '<p class="muted">Sin datos.</p>'
    mx = max(v for _, v in rows) or 1
    h = 22
    out = [f'<svg width="{width}" height="{h * len(rows) + 6}" role="img">']
    for i, (label, v) in enumerate(rows):
        w = (width - 230) * v / mx
        y = i * h + 3
        out.append(f'<text x="0" y="{y + 14}" font-size="12">{_e(label[:34])}</text>'
                   f'<rect x="220" y="{y + 3}" width="{max(w, 1):.1f}" height="14" rx="3" fill="#2f6f62"/>'
                   f'<text x="{224 + w:.1f}" y="{y + 14}" font-size="12">{_e(v)}{_e(unit)}</text>')
    return "".join(out) + "</svg>"


def _hours(hours: list[int]) -> str:
    mx = max(hours) or 1
    out = ['<svg width="520" height="130" role="img">']
    for i, v in enumerate(hours):
        hh = 100 * v / mx
        out.append(f'<rect x="{i * 21 + 4}" y="{105 - hh:.1f}" width="17" height="{hh:.1f}" rx="2" fill="#2f6f62"/>'
                   f'<text x="{i * 21 + 12}" y="122" font-size="9" text-anchor="middle">{i}</text>')
        if v:
            out.append(f'<text x="{i * 21 + 12}" y="{100 - hh:.1f}" font-size="9" text-anchor="middle">{v}</text>')
    return "".join(out) + "</svg>"


def _table(cols: list[str], rows: list[list]) -> str:
    if not rows:
        return '<p class="muted">Sin registros.</p>'
    return ("<table><thead><tr>" + "".join(f"<th>{_e(c)}</th>" for c in cols) + "</tr></thead><tbody>" +
            "".join("<tr>" + "".join(f"<td>{_e(v)}</td>" for v in r) + "</tr>" for r in rows) + "</tbody></table>")


def render(a: dict, snap: dict, diff: dict | None, map_svg: str) -> str:
    inv, es, rt, q = a["inventario"], a["esfuerzo"], a["tasas"], a["calidad"]
    ep = a["episodios"]
    lim = []
    if not inv["universo_completo"]:
        lim.append("El universo de archivos es incompleto (importación de recortes): vacíos, personas y esfuerzo no se conocen.")
    if not es["calculable"]:
        lim.append("Esfuerzo no calculable o parcial: faltan fechas de instalación/retiro o estación en "
                   f"{len(es['pendientes'])} despliegue(s). No se muestran tasas para ellos.")
    if es.get("sin_zona_horaria"):
        lim.append("Zona horaria sin configurar en uno o más despliegues: horas sin desfase UTC.")
    if q["estaciones_sin_georreferencia"]:
        lim.append(f"{len(q['estaciones_sin_georreferencia'])} estación(es) sin georreferencia confirmada.")
    if q["recortes_pendientes"]:
        lim.append(f"{len(q['recortes_pendientes'])} recorte(s) sin verificar: no cuentan como detecciones.")
    if q["solo_ia"]:
        lim.append(f"{len(q['solo_ia'])} registro(s) con la especie aceptada solo por la IA, sin confirmación de una persona: cuentan en los resultados.")
    if q["sin_revisor"]:
        lim.append(f"{len(q['sin_revisor'])} registro(s) sin constancia de quién aceptó la especie: cuentan en los resultados.")
    out = ep["excluidas"].get("en_falla", 0)
    if out:
        lim.append(f"{out} registro(s) verificados en momentos en que la cámara figura sin funcionar: están en el inventario, "
                   "pero no en los cálculos hasta corregir las fechas.")
    crit = a["historia"]["criterio"]
    lim.append(f"Historia de detección por ocasiones de {crit['dias']} día(s): una especie solo cuenta como no detectada si la "
               f"cámara funcionó al menos {crit['horas_minimas']:g} h por día y todo estaba revisado. Lo demás queda sin dato (NA).")
    lim.append("Los eventos por 100 días son un índice relativo: no son densidad ni abundancia absoluta y no "
               "comparan especies sin considerar su detectabilidad. El uso observado no es ocupación estimada.")
    summary = (f"Se revisaron {inv['archivos']} archivos originales ({', '.join(f'{v} {k}' for k, v in inv['archivos_por_tipo'].items())}); "
               f"{inv['archivos_con_animales']} tienen animales verificados, con {inv['recortes']} recortes. "
               f"Se confirmaron {inv['n_especies']} especie(s) y {len(ep['lista'])} evento(s) independiente(s) con un umbral de "
               f"{ep['politica']['umbral_min']} min ({ep['politica']['modo']}).")
    if es["dias_camara"]:
        summary += f" Esfuerzo documentado: {es['dias_camara']} días-cámara ({es['dias_estacion']} días-estación)."
    cons = a.get("conservacion") or {}
    rows_cons = []
    for s in cons.get("especies", []):
        for e in s["evaluaciones"]:
            if e.get("estado") == "fuente no configurada" or e.get("fuente") == "todas":
                continue                       # UICN / CITES sin licencia: no se usan y no se listan
            rows_cons.append([s["taxon"], e.get("fuente"), e.get("alcance", ""), e.get("categoria") or e.get("apendice") or "",
                              e.get("estado"), e.get("version") or e.get("fecha_publicacion") or "", e.get("consultado", "")])
    groups = [[g["taxon"], g["eventos"], g["eventos_con_conteo"], g["maximo"] if g["maximo"] is not None else "—",
               ", ".join(f"{k}:{v}" for k, v in g["distribucion"].items())] for g in a["grupos"]]
    act = a["actividad"]
    st_tbl = {}
    for e in ep["lista"]:
        k = e.get("estacion") or e["camaras"][0]
        st_tbl.setdefault(k, set()).add(e["taxon"])
    dif = ""
    if diff:
        dif = "<h2>Cambios frente al reporte anterior</h2>" + (
            _table(["Taxón", "Antes", "Ahora"], [[k, v[0], v[1]] for k, v in diff["eventos"].items()])
            if diff.get("comparable") else f'<p class="muted">{_e(diff.get("motivo"))}</p>')
    from ..estilo import dress
    return dress(f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Reporte de fototrampeo</title>
<style>body{{font:13px/1.45 system-ui,Segoe UI,sans-serif;color:#17282d;max-width:960px;margin:24px auto;padding:0 18px}}
h1{{color:#0d3b44}}h2{{color:#0d3b44;border-bottom:2px solid #d9e6e3;padding-bottom:3px;margin-top:26px}}
table{{border-collapse:collapse;width:100%;margin:6px 0}}th,td{{border:1px solid #d6e0e2;padding:4px 6px;text-align:left;font-size:12px}}
th{{background:#eef4f3}}.muted{{color:#62757b}}.box{{background:#f5f9f8;border:1px solid #d9e6e3;border-radius:8px;padding:10px 12px}}
.warn{{background:#fff8ea;border-color:#efd9a6}}@media print{{h2{{break-after:avoid}}table{{break-inside:auto}}}}</style></head><body>
<h1>Reporte de fototrampeo · {_e(snap['proyecto'].get('nombre') or 'Proyecto sin nombre')}</h1>
<p class="muted">Corte: {_e(snap['fecha_corte'])} · versión de datos {_e(snap['version_datos'])} · crAIX {_e(__version__)} ·
filtros: {_e(snap['filtros'] or 'ninguno')}</p>
<h2>Resumen ejecutivo</h2><p class="box">{_e(summary)}</p>
<h2>Mapa</h2>{map_svg}
<h2>Esfuerzo y fallas</h2>
{_table(["Despliegue", "Horas activas válidas"], [[k, v] for k, v in es["horas_despliegue"].items()])}
<p>Días-cámara: <b>{_e(es['dias_camara'] if es['dias_camara'] is not None else 'No calculable')}</b> · días-estación:
<b>{_e(es['dias_estacion'] if es['dias_estacion'] is not None else 'No calculable')}</b></p>
{_table(["Despliegue pendiente", "Falta"], [[p["despliegue_id"], ", ".join(p["faltan"])] for p in es["pendientes"]])}
<h2>Especies verificadas y rangos superiores</h2>
{_table(["Rango", "Taxones"], [[k, v] for k, v in inv["taxones_por_rango"].items()])}
<p>Especies confirmadas: {_e(', '.join(inv['especies_confirmadas']) or 'ninguna')}</p>
<h2>Eventos independientes y tasa normalizada</h2>
<p class="muted">Política: {_e(ep['politica'])}</p>
{(_table(["Taxón", "Eventos", rt.get('nombre', 'Tasa')], [[r["taxon"], r["eventos"], r["tasa"]] for r in rt.get("filas", [])]) if rt["calculable"] else f'<p class="box warn">Tasa no calculable: {_e(rt.get("falta"))}</p>')}
{_bars([(t["taxon"] + " · " + t["estacion"], t["eventos"]) for t in ep["tabla"]], " ev.")}
<h3>Sensibilidad al umbral</h3>
{_table(["Taxón"] + [f"{t} min" for t in ep['politica'].get('sensibilidad', [])], [[r["taxon"]] + [r.get(str(t), 0) for t in ep['politica'].get('sensibilidad', [])] for r in ep["sensibilidad"]])}
<h2>Grupos observados</h2>{_table(["Taxón", "Eventos", "Con conteo", "Máximo", "Distribución (tamaño:eventos)"], groups)}
<p class="muted">Máximo simultáneo revisado por taxón en cada evento; no es tamaño poblacional.</p>
<h2>Actividad</h2><p class="muted">{_e(act['seleccion'])} · n = {act['n']}. {_e(act['aviso'])}</p>{_hours(act['horas'])}
<p>Fases: {_e(act['fases'])} {('(%) ' + _e(act['porcentajes'])) if act['porcentajes'] else ''} · método: {_e(', '.join(act['metodo_fase']) or '—')}</p>
<h2>Conservación por fuente</h2>
{_table(["Taxón", "Fuente", "Alcance", "Categoría", "Estado", "Versión", "Consulta"], rows_cons) if rows_cons else '<p class="muted">Fuentes no consultadas en este corte.</p>'}
<h2>Tabla por estación</h2>{_table(["Estación / cámara", "Taxones con eventos"], [[k, ", ".join(sorted(v))] for k, v in sorted(st_tbl.items())])}
<h2>Calidad</h2>
{_table(["Indicador", "Valor"], [["Archivos revisados (%)", q['revisados_pct']], ["Recortes aceptados / corregidos", f"{q['aceptados']} / {q['corregidos']}"], ["Recortes sin verificar", len(q['recortes_pendientes'])], ["Identificados a rango superior", len(q['rango_superior'])], ["Fechas estimadas (sin metadatos)", len(q['fechas_estimadas'])], ["Sin zona horaria", len(q['sin_zona_horaria'])], ["Fuera de despliegue", len(q['fuera_de_despliegue'])], ["Estaciones sin georreferencia", len(q['estaciones_sin_georreferencia'])], ["Archivos con personas", len(q['personas'])], ["Ilegibles / errores", f"{len(q['ilegibles'])} / {len(q['errores'])}"], ["Duplicados", len(q['duplicados'])]])}
<p class="muted">{_e(q['aviso_ia'])}</p>
<h2>Limitaciones</h2><ul>{''.join(f'<li>{_e(x)}</li>' for x in lim)}</ul>
{dif}
<h2>Métodos y referencias</h2><ul>{''.join(f'<li><b>{_e(f["nombre"])}.</b> {_e(f["formula"])} <span class="muted">Límites: {_e(f["limites"])}</span></li>' for f in a['formulas'])}</ul>
<p class="muted">Referencias: Chao et al. (2014) Ecological Monographs 84:45–67 · MacKenzie et al. (2002) Ecology 83:2248–2255 ·
Sollmann et al. (2013) J. Appl. Ecol. · Iannarilli et al. (2022) Ecol. Evol. e9408 · Guía de fototrampeo de GBIF · Camtrap DP 1.0.2 ·
Plantillas Darwin Core del SiB Colombia · Resolución 0126 de 2024 (MADS) · NOAA Solar Calculator.</p>
</body></html>""")


def map_svg(points: list[dict], without: list[str]) -> str:
    """Mapa esquematico local (sin teselas): puntos en coordenadas reales sobre ejes lat/lon. No es un mapa base."""
    if not points:
        return '<p class="muted">Sin estaciones georreferenciadas.' + (f' Sin coordenadas: {_e(", ".join(without))}.' if without else '') + '</p>'
    lats, lons = [p["lat"] for p in points], [p["lon"] for p in points]
    la0, la1, lo0, lo1 = min(lats), max(lats), min(lons), max(lons)
    pad = max(la1 - la0, lo1 - lo0, 0.01) * 0.15
    la0, la1, lo0, lo1 = la0 - pad, la1 + pad, lo0 - pad, lo1 + pad
    W, H = 520, 320
    sx = lambda lo: 40 + (lo - lo0) / (lo1 - lo0) * (W - 60)
    sy = lambda la: H - 30 - (la - la0) / (la1 - la0) * (H - 50)
    out = [f'<svg width="{W}" height="{H}" style="background:#f5f9f8;border:1px solid #d9e6e3;border-radius:8px">']
    out.append(f'<text x="40" y="{H - 8}" font-size="10">{lo0:.4f}</text><text x="{W - 70}" y="{H - 8}" font-size="10">{lo1:.4f}</text>'
               f'<text x="2" y="{H - 30}" font-size="10">{la0:.4f}</text><text x="2" y="16" font-size="10">{la1:.4f}</text>')
    for p in points:
        out.append(f'<circle cx="{sx(p["lon"]):.1f}" cy="{sy(p["lat"]):.1f}" r="6" fill="#2f6f62"/>'
                   f'<text x="{sx(p["lon"]) + 8:.1f}" y="{sy(p["lat"]) + 4:.1f}" font-size="11">{_e(p["nombre"])} ({p.get("eventos", 0)})</text>')
    out.append("</svg>")
    note = '<p class="muted">Esquema local de coordenadas WGS84 (sin mapa base: no se incluyó por licencia/sin conexión).'
    if without:
        note += f' Sin coordenadas: {_e(", ".join(without))}.'
    return "".join(out) + note + "</p>"
