/* Revisión directa: el recorrido fijo del biólogo, sin conversación. La persona dice dónde y qué; crAIX hace el resto y deja
   las propuestas en Decisiones. Usa lo de chat.js (el, $, api, ask, person, store…). */
"use strict";
let direct = null, directTimer = 0;
const plural = (n, one, many) => `${n.toLocaleString("es-CO")} ${n === 1 ? one : many}`;
/* El mismo modelo del chat, salvo que se elija otro para esta revisión: uno guardado aparte gastaba más sin que se notara. */
let picked = {};
const directModel = () => picked[mode] || $("model").value;
/* 12.400 → «12 mil»; 1.250.000 → «1,3 millones» */
const short = n => {
  const m = Math.round(n / 1e5) / 10; if (n >= 1e6) return m.toLocaleString("es-CO") + (m === 1 ? " millón" : " millones");
  return n >= 1e4 ? Math.round(n / 1e3).toLocaleString("es-CO") + " mil" : Math.round(n).toLocaleString("es-CO");
};
const modelName = id => (((provider() || {}).modelos || []).find(m => m.id === id) || { nombre: id }).nombre;

async function startDirect(body) {
  const r = await api("directo/iniciar", { carpeta: $("folder").value, proveedor: PROV[mode], modelo: directModel(), ...body });
  direct = { corriendo: true, revision: r }; drawDirect(); pollDirect(); return r;
}
/* Antes de empezar: zona, cámaras, qué revisar y cuánto gasta. */
async function directForm(a, box) {
  box = box || $("next") || $("nextHome"); if (!box) return;
  if (mode === "suscripcion") { if (!await send(a.pedir || "Revisa con crAIX lo que está pendiente: ayúdame con las detecciones dudosas y las especies por confirmar, y deja las propuestas en Decisiones.")) nextStep(); return; }
  if (!PROV[mode]) { say("Conecte una IA en Ajustes para usar la revisión con el agente."); return; }
  if (a.solo_pedido) { try { await startDirect({ etapas: a.etapas, solo_pedido: true }); } catch (e) { say(e.message); } return nextStep(); }
  let s; try { s = await ask("directo?carpeta=" + encodeURIComponent($("folder").value)); } catch (e) { return say(e.message); }
  if (s.corriendo) return say("El agente ya está revisando.");
  const f = el("form", null, "dform"), zone = el("input"), note = el("input"), model = el("select"), cams = el("div", null, "ticks"), parts = el("div", null, "ticks"), info = el("div", null, "err"), acts = el("div", null, "acts"), yes = el("button", "Comenzar", "ok"), no = el("button", "Volver");
  const field = (t, x) => { const l = el("label", t); l.append(x); return l; }, tick = (v, t, on) => { const l = el("label", null, "tick"), i = el("input"); i.type = "checkbox"; i.value = v; i.checked = on; l.append(i, el("span", t)); return l; };
  const chosen = x => [...x.querySelectorAll("input:checked")].map(i => i.value);
  zone.value = s.zona || store.get("craix.zona"); zone.placeholder = "p. ej. Bajo Cauca, Antioquia"; zone.maxLength = 120; note.placeholder = "p. ej. fíjese en la cola"; note.maxLength = 400; info.setAttribute("role", "alert");
  const want = a.etapas || ["especies"]; let guess = !a.etapas; parts.append(tick("deteccion", "Ayuda con detecciones dudosas", want.includes("deteccion")), tick("especies", "Especies", want.includes("especies")), tick("conteo", "Contar individuos con la IA", want.includes("conteo")));
  s.camaras.forEach(c => cams.append(tick(c, c, true)));
  ((provider() || {}).modelos || []).filter(m => m.vision !== false).forEach(m => { const o = el("option", m.nombre); o.value = m.id; model.append(o); }); model.value = directModel(); if (!model.value && model.options.length) model.selectedIndex = 0;
  let asked = 0;
  const cost = async () => {
    const n = ++asked, on = chosen(cams), all = on.length === s.camaras.length;
    let p; try { p = await ask("directo/plan?carpeta=" + encodeURIComponent($("folder").value) + "&camaras=" + encodeURIComponent(all ? "" : on.join("|"))); } catch (e) { return; } if (n !== asked) return;
    if (guess) { guess = false; const none = !p.especies.por_identificar && !p.especies.imagenes_estimadas; if (none && p.deteccion.imagenes_estimadas) parts.children[0].firstChild.checked = true; }     // sin especies por mirar, ayuda con lo dudoso
    [["deteccion", "Ayuda con detecciones dudosas"], ["especies", "Especies"], ["conteo", "Contar individuos con la IA (lento)"]].forEach(([k, t], i) => { const q = p[k].imagenes_estimadas; parts.children[i].lastChild.textContent = t + (on.length ? ` · ${p[k].por_identificar ? plural(p[k].por_identificar, "recorte nuevo", "recortes nuevos") : q ? plural(q, "imagen", "imágenes") : "nada por mirar"}` : ""); });
  };
  cams.onchange = cost; cost();
  no.type = "button"; no.onclick = () => { f.remove(); nextStep(); };
  f.onsubmit = async e => {
    e.preventDefault(); const c = chosen(cams), p = chosen(parts);
    if (!p.length || (s.camaras.length && !c.length)) { info.textContent = !p.length ? "Marque qué revisar." : "Marque al menos una cámara."; return; }
    yes.disabled = true; picked = { [mode]: model.value }; if (zone.value.trim()) store.set("craix.zona", zone.value.trim());
    try { await startDirect({ etapas: p, camaras: c.length === s.camaras.length ? [] : c, zona: zone.value, indicaciones: note.value }); f.remove(); nextStep(); }
    catch (x) { info.textContent = x.message; yes.disabled = false; }
  };
  const more = el("details"); more.append(el("summary", "Más opciones"), field("Indicaciones", note)); auditBox(more, model);
  acts.append(yes, no); f.append(el("b", "Revisión con el agente"), field("¿En qué zona están las cámaras?", zone), el("small", "Le ayuda a descartar especies que no viven ahí."));
  if (s.camaras.length > 1) f.append(el("span", "Cámaras", "lbl"), cams);
  f.append(el("span", "Qué revisar", "lbl"), parts, field("Modelo de IA", model), el("small", "Empieza con el mismo del chat. Los más grandes gastan más; los pequeños confunden más las especies parecidas."), more, info, acts); box.classList.add("sure"); box.replaceChildren(f); f.scrollIntoView({ block: "nearest" }); (zone.value ? yes : zone).focus({ preventScroll: true });
}
/* Medir a la IA: identifica a ciegas recortes que la persona ya identificó. No cambia nada en la campaña. */
async function auditBox(more, model) {
  let p; try { p = (await ask("directo/plan?carpeta=" + encodeURIComponent($("folder").value))).auditoria; } catch (e) { return; }
  const b = el("button", "Medir cuánto acierta la IA"), t = el("small", p.muestra ? `Le muestra sin pistas ${plural(p.muestra, "recorte que usted ya identificó", "recortes que usted ya identificó")} y compara. Usa ${plural(p.imagenes, "imagen", "imágenes")}.`
    : "Para medirla hacen falta recortes que usted haya identificado uno por uno, hasta especie. Los aprobados en bloque no cuentan.");
  const how = el("select"); how.setAttribute("aria-label", "Cómo medirla"); [["ninguna", "Sin ayudas (primero esta)"], ["fichas", "Con fichas de rasgos"], ["opciones", "Con fichas y lista de especies"], ["parecidos", "Con la pista de lo que usted ya confirmó"]].forEach(([v, n]) => { const o = el("option", n); o.value = v; how.append(o); });
  b.type = "button"; b.disabled = how.disabled = !p.muestra; b.style.margin = "8px 0 4px"; how.style.marginTop = "14px"; t.style.display = "block"; more.append(how, b, t);
  b.onclick = async () => {
    b.disabled = true; picked = { [mode]: model.value };
    try { direct = { corriendo: true, revision: await api("directo/auditar", { carpeta: $("folder").value, proveedor: PROV[mode], modelo: directModel(), ayudas: how.value }) }; drawDirect(); pollDirect(); nextStep(); }
    catch (e) { t.textContent = e.message; b.disabled = false; }
  };
}
/* Avance: una línea fija junto al cuadro de texto. */
function drawDirect() {
  const box = $("direct"), r = direct && direct.revision; box.hidden = !r || (r.estado !== "en_curso" && store.get("craix.directo.visto") === r.id); if (box.hidden) return;
  const live = r.estado === "en_curso", t = el("div"), audit = r.etapas[0] === "auditoria", b = el("button", live ? "Detener" : r.propuestas.length || (audit && r.auditoria) ? "Ver" : "Cerrar", live ? "no" : "ok"), n = r.propuestas.length;
  const near = r.auditoria && r.auditoria.niveles.find(x => x.nivel === "cerca");
  const made = [near && `acertó la especie en ${near.aciertos} de ${near.casos} mirando de cerca`, r.coinciden && plural(r.coinciden, "coincide con crAIX", "coinciden con crAIX"), n && plural(n, "propuesta por decidir", "propuestas por decidir"), r.para_la_persona && plural(r.para_la_persona, "queda para usted", "quedan para usted")].filter(Boolean).join(" · ");
  t.append(el("b", live ? r.titulo : { terminado: made ? "Revisión terminada" : "No había nada más por mirar", detenido: "Revisión detenida", error: "La revisión se interrumpió" }[r.estado]),
    el("small", [r.mensaje, made, r.imagenes && plural(r.imagenes, "imagen", "imágenes"), r.tokens && `${short(r.tokens)} tokens`, r.usd && `≈ US$ ${r.usd.toFixed(2)}`, live && r.camaras.length && r.camaras.join(", "), r.modelo && modelName(r.modelo)].filter(Boolean).join(" · ")));
  b.type = "button"; b.onclick = async () => { b.disabled = true; if (live) { b.textContent = "Deteniendo…"; await api("directo/detener").catch(e => say(e.message)); return; } store.set("craix.directo.visto", r.id); box.hidden = true; if (n) deck(true); else if (audit && r.auditoria) window.open("/agente#auditoria", "_blank"); };
  const o = el("span", null, "orb" + (live ? " on" : "")), i = el("img"); i.src = "/static/craix_ave.png"; i.alt = ""; o.append(i); box.className = r.estado; box.replaceChildren(o, t, b);
}
async function pollDirect() {
  clearTimeout(directTimer); const folder = $("folder").value, was = direct && direct.revision && direct.revision.estado === "en_curso" ? direct.revision.id : "";
  if (folder && !document.hidden) try {
    const old = JSON.stringify(direct && direct.revision); direct = await ask("directo?carpeta=" + encodeURIComponent(folder));
    if (JSON.stringify(direct.revision) !== old) drawDirect(); else if (!direct.revision) $("direct").hidden = true;
    if (was && !direct.corriendo) { refreshPending(); nextStep(); if (!$("deck").hidden && !$("deck").querySelector(".again")) tray(); }
  } catch (e) { /* se vuelve a intentar */ }
  directTimer = setTimeout(pollDirect, direct && direct.corriendo ? 1200 : 5000);
}
/* Después de rechazar: ¿la reviso yo, o que el agente la mire mejor? */
const canDeepen = p => p.tipo !== "especie_nueva" && p.tipo !== "accion";
function offerDetail(ids, after) {
  const c = el("form", null, "again"), note = el("input"), acts = el("div", null, "acts"), yes = el("button", ids.length > 1 ? "Sí, mírelas" : "Sí, mírela", "ok"), no = el("button", ids.length > 1 ? "No, las reviso yo" : "No, la reviso yo"), info = el("div", null, "err");
  note.placeholder = "¿Qué vio usted? (opcional)"; note.setAttribute("aria-label", "Qué vio usted"); note.maxLength = 300; no.type = "button"; no.onclick = () => after(); info.setAttribute("role", "alert");
  c.onsubmit = async e => {
    e.preventDefault(); yes.disabled = no.disabled = true;
    try {
      const r = await person("detalle", { propuestas: ids, motivo: note.value });
      if (!r.por_mirar) { info.textContent = "Usted ya revisó esos registros: no queda nada por mirar."; no.disabled = false; no.textContent = "Volver"; return; }
      if (PROV[mode] && !(direct && direct.corriendo)) await startDirect({ etapas: ["deteccion", "especies"], solo_pedido: true });
      if (!PROV[mode]) say("Quedó anotado: el agente la mirará a detalle en su próxima revisión.");
      after();
    } catch (x) { info.textContent = x.message; yes.disabled = no.disabled = false; }
  };
  acts.append(yes, no); c.append(el("b", ids.length > 1 ? `${ids.length} rechazadas. ¿Quiere que el agente las mire más a detalle?` : "Rechazada. ¿Quiere que el agente la mire más a detalle?"),
    el("small", (ids.length > 1 ? "Las" : "La") + " verá en grande y en varios momentos, sin repetir lo que usted descartó."), note, info, acts); return c;
}
/* La zona se pregunta al abrir la campaña y queda guardada en ella. */
async function askZone() {
  const box = $("zoneHome"), folder = $("folder").value; if (!box || !folder) return;
  let s; try { s = await ask("directo?carpeta=" + encodeURIComponent(folder)); } catch (e) { return; } if (folder !== $("folder").value || !box.isConnected) return;
  const edit = () => {
    const f = el("form"), i = el("input"), b = el("button", "Guardar", "ok"); i.value = s.zona || store.get("craix.zona"); i.placeholder = "p. ej. Bajo Cauca, Antioquia"; i.maxLength = 120; i.setAttribute("aria-label", "Zona de las cámaras");
    f.onsubmit = async e => { e.preventDefault(); try { await api("directo/zona", { carpeta: folder, zona: i.value }); if (i.value.trim()) store.set("craix.zona", i.value.trim()); askZone(); } catch (x) { say(x.message); } };
    f.append(el("span", "¿En qué zona están las cámaras?"), i, b); box.replaceChildren(f); return i;
  };
  if (!s.zona) return edit();
  const b = el("button", "Cambiar", "link"); b.type = "button"; b.onclick = () => edit().focus(); box.replaceChildren(el("span", "Zona: " + s.zona), b);
}
