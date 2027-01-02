/* Lo que comparten la página de revisión (/agente) y el chat (/chat): peticiones y datos de una propuesta. */
"use strict";
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };

async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Error " + r.status);
  return d.datos;
}

function facts(p) {
  const ia = p.propuesta_ia, d = p.datos, o = p.prediccion_original || {}, rows = [];
  if (p.tipo === "accion") rows.push(...d.resumen);
  else if (p.tipo === "especie") rows.push(["SpeciesNet dijo", (o.nombre_comun || "sin identificar") + (o.puntaje != null ? ` (${Math.round(o.puntaje * 100)} %)` : "")],
    ["INGA propone", `${d.nombre_comun} · ${d.nombre_cientifico} (${d.nivel})`], ["Rasgos que dice ver", d.rasgos_visibles || "no los indicó"]);
  else if (p.tipo === "aceptar_especies") rows.push(["Predicciones", Object.entries(d.especies).map(([k, v]) => `${k}: ${v}`).join(" · ")]);
  else if (p.tipo === "especie_lote") rows.push(["SpeciesNet dijo", Object.entries(o.especies || {}).map(([k, v]) => `${k}: ${v}`).join(" · ")],
    ["INGA propone", `${d.nombre_comun} · ${d.nombre_cientifico} (${d.nivel}) para ${d.recortes.length} recorte(s)`], ["Rasgos que dice ver", d.rasgos_visibles || "no los indicó"]);
  else if (p.tipo === "especie_nueva") rows.push(["Agregar al diccionario", `${d.nombre_comun} · ${d.nombre_cientifico}`],
    ["Taxonomía", [d.clase, d.orden, d.familia, d.genero, d.especie].filter(Boolean).join(" › ")], ["Recortes que la usarían", d.recortes.length]);
  else if (p.tipo === "aprobar_deteccion") rows.push(["Archivos", d.archivos.length], ["Lista", d.archivos.join(" · ")]);
  else {
    rows.push(["MegaDetector dijo", `${o.clasificacion === "con_animales" ? "con animales" : "sin animales"}, ${o.individuos_modelo ?? 0} individuo(s), ${o.recortes} recorte(s)`]);
    if (d.conteo_propuesto != null) rows.push(["Conteo propuesto", d.conteo_propuesto]);
  }
  if (ia) { const i = rows.findIndex(r => r[0] === "INGA propone"); if (i >= 0) { rows[i][0] = "La persona asignó"; rows.splice(i, 0, ["INGA había propuesto", [ia.nombre_comun, ia.nombre_cientifico].filter(Boolean).join(" · ")]); } }
  if (p.segundo != null) rows.push(["Momento", `segundo ${p.segundo} · cuadro ${p.cuadro}`]);
  if (p.clasificacion_preliminar) rows.push(["SpeciesNet (preliminar)", p.clasificacion_preliminar.recortes.map(r => r.prediccion).join(" · ")]);
  rows.push(["Justificación", p.justificacion]);
  if (p.confianza != null) rows.push(["Confianza que declaró la IA", Math.round(p.confianza * 100) + " %"]);
  if (p.validacion) rows.push([p.validacion.medio === "coincidencia" ? "Aceptado porque" : "Validó", `${p.validacion.responsable} · ${p.validacion.fecha}`]);
  if (p.cierre) rows.push(["Cierre", `${p.cierre.quien} · ${p.cierre.fecha} · ${p.cierre.motivo}`]);
  return rows;
}

const loadCard = async (folder, id) => { const r = await fetch(`/api/agent/tarjeta?carpeta=${encodeURIComponent(folder)}&propuesta=${encodeURIComponent(id)}`), d = await r.json(); if (!r.ok) throw new Error(d.detail || "Error " + r.status); return d; };

/* Qué se decide, dicho como se lo diría una persona a otra. */
function plain(p) {
  const d = p.datos, n = (d.recortes && d.recortes.length) || (d.archivos || []).length, s = (x, one, many) => `${x} ${x === 1 ? one : many}`;
  return { individuo_faltante: "Hay un animal sin contar", duplicado: "Este animal está repetido", no_es_animal: "Esto no es un animal", recorte: "Hay un recorte mejor",
    conteo: d.conteo_propuesto != null ? `Son ${s(d.conteo_propuesto, "animal", "animales")}` : "Corregir el conteo", falso_positivo: "Aquí no hay animales",
    aprobar_deteccion: `Confirmar ${s(n, "archivo", "archivos")}`, especie: `Es ${d.nombre_comun}`, aceptar_especies: `Aceptar ${s(n, "identificación", "identificaciones")}`,
    especie_lote: `${s(n, "recorte es", "recortes son")} ${d.nombre_comun}`, especie_nueva: `Agregar «${d.nombre_comun}» al diccionario` }[p.tipo] || p.titulo;
}
/* Anillo de fiabilidad: siempre dice de quién es el dato. */
function trust(f) {
  const pct = Math.round(f.valor * 100), lvl = pct >= 85 ? ["alta", "Fiabilidad alta"] : pct >= 60 ? ["media", "Fiabilidad media"] : ["baja", "Fiabilidad baja"], NS = "http://www.w3.org/2000/svg";
  const box = el("div", null, "trust " + lvl[0]), svg = document.createElementNS(NS, "svg"), txt = el("div");
  svg.setAttribute("viewBox", "0 0 44 44"); svg.setAttribute("aria-hidden", "true");
  ["back", "arc"].forEach(k => { const c = document.createElementNS(NS, "circle"); c.setAttribute("cx", 22); c.setAttribute("cy", 22); c.setAttribute("r", 18); c.setAttribute("class", k); c.setAttribute("pathLength", 100); if (k === "arc") c.setAttribute("stroke-dasharray", `${pct} 100`); svg.append(c); });
  const ring = el("div", null, "ring"); ring.append(svg, el("b", pct + "%"));
  txt.append(el("b", lvl[1]), el("small", "según " + f.fuente)); box.append(ring, txt); return box;
}
const STATE = { aprobada: "Aprobada", aplicada: "✓ Aplicada", rechazada: "Rechazada", deshecha: "Deshecha" };
/* Tarjeta sin botones: foto, qué se decide, fiabilidad y por qué; lo técnico queda en «Detalles». */
/* Cada decisión lleva a su video: el nombre lo abre en crAIX en el instante exacto y ▶ lo reproduce aquí mismo. */
const clock_ = s => s == null ? "" : ` · ${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function videoLinks(p, folder, max, play) {
  const box = el("div", null, "vids"), all = p.lugares || [], draw = n => {
    box.replaceChildren(...all.slice(0, n).map(l => {
      const x = el("span", null, "vid"), a = enlaceA(l.id.split("/").pop() + (l.tipo === "video" ? clock_(l.segundo) : ""), { ...l, ...(l.recorte ? {} : { fase: "deteccion" }) }, folder);
      a.title = `Abrir en crAIX · ${l.camara}`; if (play && l.tipo === "video") { const b = el("button", "▶", "vplay"); b.type = "button"; b.title = "Ver el video aquí"; b.setAttribute("aria-label", "Ver aquí " + l.id.split("/").pop()); b.onclick = () => play(l, b); x.append(b); }
      x.append(a); return x;
    }));
    if (all.length > n) { const m = el("button", `y ${all.length - n} más`, "link"); m.type = "button"; m.onclick = () => draw(all.length); box.append(m); }
  };
  draw(max); return box;
}
function player(slot, folder) {
  return (l, b) => {
    const was = slot.dataset.id === l.id; slot.replaceChildren(); slot.dataset.id = ""; slot.parentNode.querySelectorAll(".vplay").forEach(x => { x.textContent = "▶"; }); if (was) return;
    const v = el("video"); v.controls = v.muted = v.playsInline = true; v.preload = "auto"; v.onloadedmetadata = () => { v.currentTime = Math.max(0, Math.min((l.segundo || 0) - 1, (v.duration || 1) - 0.2)); v.play().catch(() => {}); };
    v.onerror = () => slot.replaceChildren(el("div", "Este video no se puede reproducir aquí: ábralo con el enlace.", "care"));
    v.src = `/api/review/file?data_folder=${encodeURIComponent(folder)}&id=${encodeURIComponent(l.id)}`; slot.dataset.id = l.id; slot.append(v); b.textContent = "■"; slot.scrollIntoView({ block: "nearest" });
  };
}
function proposalCard(p, folder) {
  const spot = (p.lugares || []).find(l => l.recorte), place = spot ? { ...spot } : p.archivo ? { id: p.archivo, ...(p.segundo != null ? { segundo: p.segundo } : p.cuadro ? { cuadro: p.cuadro } : {}) } : null;
  const c = el("section", null, "dec"), ev = Object.entries(p.evidencia), pics = ev.length
    ? ev.map(([k, n]) => ["Evidencia: " + k, `/api/agent/evidencia?carpeta=${encodeURIComponent(folder)}&nombre=${encodeURIComponent(n)}`])
    : (p.fotos || []).map(id => ["Foto", `/api/review/file?data_folder=${encodeURIComponent(folder)}&id=${encodeURIComponent(id)}`, (l => l ? { ...l, recorte: id, segundo: l.recorte === id ? l.segundo : null } : { id })((p.lugares || []).find(l => (l.recortes || []).includes(id)))]);
  if (pics.length) { const box = el("div", null, "imgs" + (ev.length ? " ev" : " grid")); pics.slice(0, 4).forEach(([alt, src, own]) => { const i = el("img"); i.alt = alt; i.loading = "lazy"; i.src = src; i.lugares = own ? [own] : place ? [place] : []; i.onerror = () => i.remove(); box.append(i); }); c.append(box); }
  const head = el("div", null, "dhead"), tt = el("div"), o = p.prediccion_original || {};
  tt.append(el("h2", plain(p)), el("div", [...new Set((p.lugares || []).map(l => l.camara))].join(", ") || p.camara || "", "muted")); head.append(tt);
  if (p.fiabilidad) head.append(trust(p.fiabilidad)); c.append(head);
  if ((p.lugares || []).length) { const slot = el("div", null, "vslot"); c.append(videoLinks(p, folder, 6, player(slot, folder)), slot); }
  if (p.tipo === "especie") { const ch = el("div", null, "change"); ch.append(el("span", o.nombre_comun || "Sin identificar"), "→", el("b", p.datos.nombre_comun)); c.append(ch); }
  if (p.tipo === "accion") { const t = el("dl", null, "what"); p.datos.resumen.forEach(([k, v]) => t.append(el("dt", k), el("dd", v))); c.append(t); }
  c.append(el("p", p.justificacion, "why"));
  if (p.critica) { const w = el("div", null, "care"); w.append(el("b", "Mírela con calma"), el("span", p.motivos_criticos.join("; "))); c.append(w); }
  (p.advertencias || []).forEach(w => c.append(el("div", w, "care")));
  const more = el("details"), dl = el("dl"); facts(p).slice(p.tipo === "accion" ? p.datos.resumen.length : 0).filter(([k]) => k !== "Justificación").forEach(([k, v]) => dl.append(el("dt", k), el("dd", v)));
  dl.append(el("dt", "Registro"), el("dd", `${p.id} · ${p.agente.modelo} · ${p.creada}`)); more.append(el("summary", "Detalles"), dl); c.append(more);
  if (p.estado === "retirada" && p.cierre && p.cierre.sigue_a) c.append(el("span", "Ya lo decidió usted", "stamp aplicada"));
  if (STATE[p.estado]) c.append(el("span", STATE[p.estado] + (p.validacion ? " · " + p.validacion.responsable : ""), "stamp " + p.estado));
  return c;
}
