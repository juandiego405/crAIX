/* Agente crAIX. Los eventos llegan por SSE y se dibujan siempre como texto o nodos propios: nada de lo que escribe la IA
   se interpreta como HTML ni carga direcciones externas. Las conexiones, MCP, equipo y terminal están en chatpaneles.js. */
"use strict";
const $ = id => document.getElementById(id);
const store = { get: k => { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* */ } } };
const api = (n, body) => post("/api/agent/chat/" + n, body);
const ask = async n => { const r = await fetch("/api/agent/chat/" + n), d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.detail || "Error " + r.status); return d.datos; };
const op = (n, args = {}) => post("/api/agent/op/" + n, { carpeta: $("folder").value, args });
const person = (n, extra = {}) => post("/api/agent/persona/" + n, { carpeta: $("folder").value, persona: $("who").value, medio: "chat", ...extra });
const say = t => { $("msg").textContent = t || ""; };
const base = p => (p || "").split(/[\\/]/).filter(Boolean).pop() || "";
const icon = n => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), u = document.createElementNS("http://www.w3.org/2000/svg", "use"); s.setAttribute("viewBox", "0 0 24 24"); u.setAttribute("href", "#i-" + n); s.append(u); return s; };
const log = $("log");
let state = null, source = null, convId = "", started = false, bubble = null, raw = "", tools = {}, steps = null, replay = false;
let mode = "";                       // chatgpt | claude_app | api | local | suscripcion: solo cambia si la persona lo elige
const PROV = { api: "claude", local: "ollama", chatgpt: "chatgpt" };
const here = () => !!PROV[mode] || mode === "suscripcion";      // se conversa en este panel; con Claude Code, dibujando su registro

/* ---------------------------------------------------------------- texto de la IA (Markdown) */
/* Un archivo mencionado (con su instante, si lo dice) es un enlace que lo abre: en «Identificar» si ya tiene especie; si no, en «Revisar». */
const FILE = /(?:[^\s/()[\],;«»"]+\/){0,3}[\w-]+\.(?:mov|mp4|avi|jpe?g)\b(?:(?:\s+(?:de|en)\s+[\w-]{2,24})?[\s,(·–-]*(?:(?:en\s+)?(?:el\s+)?segundos?\s+(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*s\b))?/gi;
function linkify(node, s, line) {
  let at = 0;
  for (const m of s.matchAll(FILE)) {
    const id = /^.*?\.(?:mov|mp4|avi|jpe?g)/i.exec(m[0])[0], sec = m[1] || m[2];
    node.append(s.slice(at, m.index), enlaceA(m[0].includes("/") ? m[0].replace(id, base(id)) : m[0], { id, texto: line, ...(sec ? { segundo: parseFloat(sec.replace(",", ".")) } : {}) }, $("folder").value)); at = m.index + m[0].length;
  }
  node.append(s.slice(at)); return node;
}
/* Enlace a una función de crAIX (ayuda.json): abre el lugar y señala el botón. Si la función no existe, queda como texto. */
let helpIds = null; Promise.all(["ayuda.json", "ayuda_articulos.md"].map(f => fetch("/static/" + f, { cache: "no-cache" }).then(r => r.ok ? r.text() : Promise.reject(r)))).then(([t, a]) => { helpIds = new Set([...JSON.parse(t).map(x => x.id), ...[...a.matchAll(/^# ([\w-]+) \|/gm)].map(m => m[1])]); document.querySelectorAll("a.to-help").forEach(a => { if (!helpIds.has(a.dataset.id)) a.replaceWith(a.textContent); }); }).catch(() => {});
function helpLink(text, id) {
  if (helpIds && !helpIds.has(id)) return document.createTextNode(text);
  const a = el("a", text, "ir to-help"); a.href = "/#ayuda=" + id; a.dataset.id = id; a.title = "Mostrármelo en crAIX";
  a.onclick = e => { if (window.parent !== window) { e.preventDefault(); window.parent.postMessage({ craix: "ayuda", id }, location.origin); } };
  return a;
}
/* Enlace a un punto de la línea de tiempo (trazabilidad.js). */
function pastLink(text, id) {
  const a = el("a", text, "ir"); a.href = "/#trazabilidad=" + id; a.title = "Ver en la línea de tiempo";
  a.onclick = e => { if (window.parent !== window) { e.preventDefault(); window.parent.postMessage({ craix: "trazabilidad", id }, location.origin); } };
  return a;
}
function inline(node, text, line = text) {
  text.split(/(\*\*(?:[^*]|\*[^*]+\*)+\*\*|`[^`]+`|\[[^\]]+\]\((?:https:\/\/[^\s)]+|craix:(?:ayuda|trazabilidad)\/[\w-]+)\)|(?<![\w*])\*[^*\s][^*]*\*(?![\w*]))/).forEach(s => {
    const link = s && /^\[([^\]]+)\]\((https:\/\/[^\s)]+)\)$/.exec(s);
    const past = s && /^\[([^\]]+)\]\(craix:trazabilidad\/([\w-]+)\)$/.exec(s);
    const help = s && /^\[([^\]]+)\]\(craix:ayuda\/([\w-]+)\)$/.exec(s);
    if (past) node.append(pastLink(past[1], past[2]));
    else if (help) node.append(helpLink(help[1], help[2]));
    else if (link) { const a = el("a", link[1]); a.href = link[2]; a.title = link[2]; a.target = "_blank"; a.rel = "noopener noreferrer"; node.append(a); }
    else if (s && s.length > 4 && s.startsWith("**") && s.endsWith("**")) node.append(inline(el("b"), s.slice(2, -2), line));
    else if (s && s.length > 2 && s.startsWith("`") && s.endsWith("`")) node.append(linkify(el("code"), s.slice(1, -1), line));
    else if (s && s.length > 2 && s.startsWith("*") && s.endsWith("*")) node.append(el("i", s.slice(1, -1)));
    else if (s) linkify(node, s, line);
  });
  return node;
}
async function copy(text, btn) {
  try { await navigator.clipboard.writeText(text); btn.textContent = "Copiado"; } catch (e) { btn.textContent = "No se pudo"; }
  setTimeout(() => { btn.textContent = "Copiar"; }, 1500);
}
function codeBlock(lang, text) {
  const box = el("div", null, "code"), head = el("div"), b = el("button", "Copiar"), pre = el("pre"), code = el("code");
  b.type = "button"; b.onclick = () => copy(text, b);
  // highlight.js escapa el texto: su resultado solo contiene <span class="hljs-…">.
  if (window.hljs && lang && hljs.getLanguage(lang) && text.length < 60000) code.innerHTML = hljs.highlight(text, { language: lang, ignoreIllegals: true }).value;
  else code.textContent = text;
  head.append(el("span", lang || "texto"), b); pre.append(code); box.append(head, pre);
  return box;
}
function markdown(text) {
  const out = document.createDocumentFragment(), lines = text.split("\n");
  const cells = l => l.trim().replace(/^\||\|$/g, "").split("|").map(s => s.trim());
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i], item = /^\s*([-*•]|\d+[.)])\s+(.*)/.exec(l), head = /^#{1,6}\s+(.*)/.exec(l), fence = /^\s*```\s*([\w+#-]*)/.exec(l);
    if (fence) {
      const body = [];
      for (i++; i < lines.length && !/^\s*```\s*$/.test(lines[i]); i++) body.push(lines[i]);
      out.append(codeBlock(fence[1].toLowerCase(), body.join("\n")));
    } else if (!l.trim() || /^\s*(-{3,}|\*{3,})\s*$/.test(l)) continue;
    else if (head) out.append(inline(el("h3"), head[1]));
    else if (/^\s*>\s?/.test(l)) out.append(inline(el("blockquote"), l.replace(/^\s*>\s?/, "")));
    else if (l.trim().startsWith("|") && /^\s*\|?[\s:|-]*-[\s:|-]*$/.test(lines[i + 1] || "")) {
      const t = el("table"), wrap = el("div", null, "scroll"), row = (src, tag) => { const r = el("tr"); cells(src).forEach(c => r.append(inline(el(tag), c))); t.append(r); };
      row(l, "th");
      for (i += 2; i < lines.length && lines[i].trim().startsWith("|"); i++) row(lines[i], "td");
      i--; wrap.append(t); out.append(wrap);
    } else if (item) {
      const tag = /\d/.test(item[1]) ? "OL" : "UL";
      let list = out.lastChild;
      if (!list || list.nodeName !== tag) { list = el(tag); if (tag === "OL") list.start = parseInt(item[1], 10); out.append(list); }
      list.append(inline(el("li"), item[2]));
    } else out.append(inline(el("p"), l));
  }
  return out;
}

/* ---------------------------------------------------------------- eventos */
let lastShown = [];                   // imágenes del último paso: una gráfica se ve una sola vez, como archivo
const TOOL = { get_review_candidates: "Buscar lo más dudoso", get_original_image: "Mirar una foto", get_video_contact_sheet: "Mirar un resumen del video",
  get_video_frames: "Mirar cuadros del video", get_animal_crop: "Mirar un recorte", get_similar_records: "Comparar con registros parecidos", get_species_predictions: "Consultar SpeciesNet",
  get_pipeline_status: "Consultar el estado", list_cameras: "Consultar las cámaras", get_statistics: "Calcular estadísticas", generate_chart: "Hacer una gráfica", create_report: "Armar el reporte", validate_stage_completion: "Comprobar qué falta",
  open_project: "Abrir la campaña", get_pending_files: "Ver los archivos pendientes", get_processing_configuration: "Consultar la configuración", pause_processing: "Pausar el proceso",
  resume_processing: "Reanudar el proceso", cancel_processing: "Detener el proceso", get_processing_errors: "Consultar los errores", retry_failed_files: "Reintentar los archivos fallidos",
  list_processed_files: "Consultar los archivos", get_detection_results: "Consultar las detecciones", start_audit: "Preparar una auditoría", answer_audit: "Responder la auditoría", audit_status: "Consultar la auditoría",
  propose_species_batch: "Proponer especies", classify_animal_crop: "Identificar con SpeciesNet", get_review_proposal: "Consultar una propuesta", request_human_approval: "Pedir su aprobación",
  apply_review_proposal: "Aplicar un cambio aprobado", apply_review_batch: "Aplicar los cambios aprobados", reject_review_proposal: "Retirar una propuesta", undo_review_decision: "Deshacer un cambio",
  get_review_history: "Consultar el historial", get_traceability: "Consultar la trazabilidad", get_review_index: "Buscar en lo ya revisado", get_behavior_videos: "Mirar videos", save_behavior: "Guardar el comportamiento", propose_behavior: "Guardar el comportamiento", compare_campaigns: "Comparar campañas", find_species: "Buscar la especie en sus campañas",
  start_campaign_processing: "Iniciar el procesamiento", start_detection: "Iniciar la detección", start_species_classification: "Iniciar la identificación", start_recheck: "Iniciar el reanálisis",
  mark_reviewed: "Marcar como mirado", get_job_status: "Consultar un trabajo", detect_animals_in_frame: "Pasar MegaDetector", rerun_detection: "Repetir la detección", preview_bounding_box: "Comprobar un recuadro",
  plan_review: "Calcular cuánto cuesta revisar", get_review_mosaic: "Mirar varios eventos en una imagen", resolve_review_mosaic: "Comparar con SpeciesNet y armar propuestas",
  propose_rule_acceptance: "Proponer lo seguro sin gastar imágenes", propose_new_species: "Proponer una especie nueva", list_generated_files: "Buscar archivos generados", query_campaign_data: "Consultar los datos", get_behavior_results: "Consultar el comportamiento", create_document: "Crear el documento",
  read_generated_file: "Leer un archivo", edit_generated_file: "Modificar un archivo", export_results: "Generar la tabla", generate_campaign_report: "Generar el informe",
  analyze_local_file: "Analizar el adjunto en este equipo", search_species_taxonomy: "Buscar en el diccionario de especies", list_review_proposals: "Consultar las propuestas",
  set_camera_locations: "Preparar las ubicaciones", list_app_actions: "Buscar cómo hacerlo en crAIX", run_app_action: "Usar crAIX", set_campaign_zone: "Guardar la zona", start_agent_review: "Empezar la revisión",
  Read: "Leer un archivo", Write: "Escribir un archivo", Edit: "Modificar un archivo", Bash: "Ejecutar un comando", PowerShell: "Ejecutar un comando", Glob: "Buscar archivos", Grep: "Buscar en archivos",
  WebSearch: "Buscar en internet", WebFetch: "Leer una página", Agent: "Encargar una tarea", Task: "Encargar una tarea", Skill: "Usar una guía", SendUserFile: "Mostrarle archivos", AskUserQuestion: "Preguntarle algo" };
const atEnd = () => log.scrollHeight - log.scrollTop - log.clientHeight < 80;
const toEnd = () => { log.scrollTop = log.scrollHeight; };
function add(node) { const end = atEnd(); log.append(node); if (end) toEnd(); return node; }
function agentCard() { const c = el("div", null, "agent"), i = el("img", null, "ave"); i.src = "/static/inga.svg"; i.alt = ""; c.append(i); return c; }
function draw() { const end = atEnd(); bubble.replaceChildren(markdown(raw)); if (end) toEnd(); }
function mark(li, cls, label) { li.className = cls; li.querySelector(".ic").textContent = cls === "done" ? "✓" : cls === "fail" ? "!" : cls === "redo" ? "↻" : cls === "off" ? "–" : ""; li.querySelector(".st").textContent = label; }
/* Un intento que no sirvió no es una falla del trabajo: INGA lo corrige y sigue. Solo queda dicho, sin alarma, lo que al final no se hizo. */
let missed = [];
function settle(name) { missed = missed.filter(m => { if (name && m.name !== name) return true; mark(m.li, name ? "done" : "off", name ? "Corregido" : "No se hizo"); return false; }); }
function stepRow(title) { const li = el("li"), body = el("details"); body.append(el("summary", title)); li.append(el("span", "", "ic"), body, el("span", "", "st")); return li; }
let pending = 0, turn = [], convModel = "", spent = null;       // modelo y tokens de la conversación en pantalla
const on = {
  inicio(e) { convId = e.id || convId; log.replaceChildren(); bubble = steps = null; tools = {}; missed = []; turn = []; started = true; convModel = e.modelo || ""; spent = null; drawCost(); badge(); if (e.carpeta) { $("folder").value = e.carpeta; header(e.carpeta); } if (e.proveedor === "claude_code") { busy(!!echo); if (echo) think(); refreshPending(); } },
  sigue(e) { termSession = e.id; listen(e.id); },                    // /clear en Claude Code: sigue en otra conversación
  pensando() { busy(true); think(); },
  persona(e) {
    if (mode === "suscripcion") echoed();
    bubble = steps = null; turn = []; if ($("next")) $("next").remove();
    const m = el("div", e.texto, "me"), n = log.querySelectorAll(".me").length;
    if (e.adjuntos) { const f = el("div", null, "files"); e.adjuntos.forEach(a => { if (a.imagen != null) { const i = el("img"); i.alt = a.nombre; i.src = withPase(`/api/agent/chat/imagen/${convId}/${a.imagen}`); f.append(i); } else f.append(el("span", `📎 ${a.nombre}${a.vista ? "" : " · solo local"}`)); }); m.append(f); }
    const pen = el("button", null, "pen"); pen.type = "button"; pen.title = "Editar y seguir desde aquí"; pen.setAttribute("aria-label", pen.title); pen.append(icon("pen")); pen.onclick = () => mode === "suscripcion" ? rewind(e.texto) : edit(m, e, n); m.append(pen);
    add(m); busy(true); think(); toEnd();
  },
  texto(e) {
    think(false);
    steps = null;
    if (!bubble) { const c = agentCard(); bubble = el("div", null, "ai"); c.append(bubble); add(c); raw = ""; }
    raw += e.texto;
    if (!pending) pending = requestAnimationFrame(() => { pending = 0; if (bubble) draw(); });
  },
  herramienta(e) {
    think(false); closeText();
    if (!steps) { const c = agentCard(); steps = el("ul", null, "steps"); c.append(steps, el("div", null, "imgs")); add(c); }
    const li = stepRow(TOOL[e.nombre] || (e.nombre.startsWith("propose_") ? "Registrar una propuesta" : e.nombre.replaceAll("_", " ")));
    li.querySelector("details").append(el("pre", e.nombre + " " + JSON.stringify(e.argumentos)));
    li.tool = e.nombre; li.args = e.argumentos; mark(li, "run", "Procesando"); li.box = steps.nextSibling; tools[e.id] = li;
    const end = atEnd(); steps.append(li); if (end) toEnd();
  },
  resultado(e) {
    const li = tools[e.id]; if (!li) return;
    const end = atEnd();
    mark(li, e.error ? "redo" : "done", e.error ? "Ajustando…" : "Listo");
    if (e.error) { li.querySelector("details").append(el("pre", e.error.replace(/^Error executing tool \w+: /, ""))); missed.push({ name: li.tool, li }); if (e.error.includes("CARPETA_NO_AUTORIZADA") && window.askFolder) askFolder(li.args && li.args.carpeta); }
    else { settle(li.tool); if (li.tool === "open_project" && window.folderDone) folderDone(); }
    lastShown = []; e.imagenes.forEach(n => { const i = el("img"); i.alt = "Imagen que consultó la IA"; i.loading = "lazy"; i.src = withPase(`/api/agent/chat/imagen/${convId}/${n}`); i.lugares = e.lugares || []; li.box.append(i); lastShown.push(i); });
    (e.fotos || []).forEach(id => { const i = el("img"); i.alt = base(id); i.loading = "lazy"; i.src = `/api/review/file?data_folder=${encodeURIComponent($("folder").value)}&id=${encodeURIComponent(id)}`; i.onerror = () => i.remove(); li.box.append(i); });
    [...new Set((e.lugares || []).map(l => l.id))].slice(0, 4).forEach(id => li.box.append(enlaceA(base(id), e.lugares.find(l => l.id === id), $("folder").value)));
    if (clock && !Object.values(tools).some(x => x.className === "run")) think();
    if (end) toEnd();
  },
  propuesta(e) { turn.push(e.id); const slot = add(el("div")); showProposal(slot, e.id); },
  archivo(e) { if (/\.png$/i.test(e.nombre)) lastShown.forEach(i => i.remove()); lastShown = []; add(e.anexo ? fileCard(e.nombre) : filePreview(e.nombre)); },
  uso(e) { spent = { ...(e.consumo || {}), usd: e.usd, imagenes: e.imagenes, tamano: e.tamano || 0 }; drawCost(); },
  aviso(e) { closeText(); add(el("div", e.texto, "note")); if (e.compacto && window.shrunk) shrunk(); },
  error(e) {
    closeText();
    const n = add(el("div", e.texto, "note err"));
    if (e.enlace === "https://chatgpt.com/settings/usage") { const a = el("a", "Administrar uso", "btnlink"); a.href = e.enlace; a.target = "_blank"; a.rel = "noopener"; n.append(a); }
  },
  limite(e) {
    closeText();
    const n = el("div", `La conversación llegó al límite de gasto (≈ US$ ${e.usd} de ${e.limite}). `, "note"), b = el("button", "Ampliar y seguir");
    b.onclick = async () => { b.disabled = true; try { await api("ampliar", { id: convId }); await send("Continúe."); } catch (x) { say(x.message); b.disabled = false; } };
    n.append(b); add(n);
  },
  fin() { think(false); closeText(); settle(); steps = null; busy(false); refreshPending(); nextStep(); if (window.histLoad) histLoad(); },
};
/* Qué sigue: la pregunta y sus botones salen del estado real de la campaña, no de la IA. */
let nextTimer = 0;
function nextStep() { clearTimeout(nextTimer); nextTimer = setTimeout(drawNext, 250); }
const VIEW = { procesar: "viewProcess", revisar: "viewReview", identificar: "viewSpecies", confirmar: "viewSpecies", informe: "viewSummary" };
let offer = [], doneMsg = "";
/* Recorrido fijo: procesar → revisar → identificar → confirmar → informe. Tocar un paso lo abre en crAIX. */
function drawGuide(steps) {
  const box = $("guide"); box.hidden = !steps || !steps.length; if (box.hidden) return;
  box.replaceChildren(...steps.map((s, i) => {
    const li = el("li", null, s.estado), b = el("button"); b.type = "button"; if (s.estado === "actual") b.setAttribute("aria-current", "step");
    b.append(el("i", s.estado === "hecho" ? "✓" : i + 1), el("span", s.titulo)); if (s.faltan) b.append(el("small", s.faltan.toLocaleString("es-CO")));
    b.title = s.titulo + (s.faltan ? `: faltan ${s.faltan}` : s.estado === "hecho" ? ": listo" : ""); b.onclick = () => { if (parent !== window) parent.postMessage({ craix: "ver", vista: VIEW[s.id] }, location.origin); };
    li.append(b); return li;
  }));
}
/* Se confirma en el mismo panel, diciendo exactamente qué va a pasar. */
let left_ = [], leftAll = 0;             // lo que no se pudo aprobar en bloque, con su motivo y su enlace
function leftList() {
  const box = el("div", null, "left"); if (!left_.length) return box; box.append(el("b", leftAll === 1 ? "Queda 1 para usted" : `Quedan ${leftAll} para usted`));
  left_.forEach(l => { const x = el("div"); x.append(enlaceA(base(l.id), { id: l.id, fase: "deteccion" }, $("folder").value), " · " + l.motivo); box.append(x); }); left_ = []; return box;
}
function confirmAll(a, box) {
  const list = el("ul"), who = el("input"), info = el("div", null, "err"), acts = el("div", null, "acts"), yes = el("button", "Sí, aprobar", "ok"), no = el("button", "Volver");
  a.detalle.forEach(x => list.append(el("li", x))); who.className = "dwho"; who.placeholder = "Su nombre, para el registro"; who.autocomplete = "name"; who.hidden = !!$("who").value.trim(); info.setAttribute("role", "alert");
  no.onclick = nextStep;
  yes.onclick = async () => {
    if (!who.hidden) { $("who").value = who.value; store.set("craix.agente.quien", who.value); }
    if (!$("who").value.trim()) { info.textContent = "Escriba su nombre."; who.focus(); return; }
    yes.disabled = no.disabled = true; yes.textContent = "Aprobando…";
    try {
      if (a.propuesta) {
        const r = await person("aprobar", { propuestas: [a.propuesta], aplicar: true, con_alertas: true }), bad = (r.fallidas || []).map(f => f.error).join(" · "); if (bad) throw new Error(bad);
        doneMsg = ""; await decided(); return jobs().catch(() => {});
      }
      const r = await person("aprobar_todo", { fase: a.fase }), n = r.propuestas + r.aprobados;
      doneMsg = `Listo: ${r.propuestas ? `${r.propuestas} propuesta(s) aplicadas y ` : ""}${r.aprobados} aprobado(s). Se puede deshacer en crAIX.`; left_ = r.pendientes || []; leftAll = r.quedan;
      if (r.fallidas.length) doneMsg += ` No se pudo: ${r.fallidas.map(f => f.error).join(" · ")}`;
      log.querySelectorAll("[data-id]").forEach(s => showProposal(s, s.dataset.id)); refreshPending(); jobs().catch(() => {}); nextStep();
    } catch (e) { info.textContent = e.message; yes.disabled = no.disabled = false; yes.textContent = "Sí, aprobar"; }
  };
  acts.append(yes, no); box.classList.add("sure"); box.replaceChildren(el("b", a.titulo), list, who, info, acts); box.scrollIntoView({ block: "nearest" }); (who.hidden ? yes : who).focus();
}
/* Mirarlo todo gasta mucho: se dice cuánto y solo lo activa la persona. */
function confirmFull(a, box) {
  const list = el("ul"), acts = el("div", null, "acts"), yes = el("button", "Activar y empezar", "no"), no = el("button", "Mejor no", "ok");
  a.detalle.forEach(x => list.append(el("li", x))); no.onclick = nextStep;
  yes.onclick = async () => { yes.disabled = no.disabled = true; try { await person("revision_completa"); } catch (e) { say(e.message); return nextStep(); } box.classList.remove("costly"); directForm(a, box); };
  acts.append(no, yes); box.classList.add("sure", "costly"); box.replaceChildren(el("b", "⚠ " + a.titulo), list, acts); box.scrollIntoView({ block: "nearest" }); no.focus();
}
/* Repaso a mano en la pantalla de crAIX: los rechazados y después todas las especies desde la primera. */
function review_(todo) {
  if (!$("deck").hidden) deck(false);
  if (parent !== window) parent.postMessage({ craix: "repaso", todo: !!todo }, location.origin);
  else window.open("/#repaso=" + encodeURIComponent(JSON.stringify({ carpeta: $("folder").value, todo: !!todo })), "_blank");
}
async function act(a, b, box) {
  if (a.hacer === "repaso") return review_(a.todo);
  if (a.hacer === "revisar") return deck(true);
  if (a.hacer === "todo" || a.hacer === "plan") return confirmAll(a, box);
  if (a.hacer === "descartar") { b.disabled = true; try { await person("rechazar", { propuestas: [a.propuesta] }); return decided(); } catch (e) { b.disabled = false; return say(e.message); } }
  if (a.hacer === "ver") return parent !== window ? parent.postMessage({ craix: "ver", vista: a.vista }, location.origin) : window.open("/", "_blank");
  if (a.hacer === "afinar") { try { await person("afinar"); refreshPending(); } catch (e) { say(e.message); return nextStep(); } return directForm(a, box); }
  if (a.hacer === "agente") return directForm(a, box);
  if (a.hacer === "completa") return a.modo === "no" ? person("revision_completa", { modo: "no" }).then(nextStep, e => say(e.message)) : confirmFull(a, box);
  box.querySelectorAll("button").forEach(x => { x.disabled = true; });
  if (a.hacer === "reanudar") return jobDo("resume_processing", a.trabajo, b).then(nextStep);
  if (a.hacer === "op") { try { await op(a.op, a.args || {}); await jobs(); } catch (e) { say(e.message); } return nextStep(); }
  if (!await send(a.pedir)) nextStep();
}
async function drawNext() {
  const folder = $("folder").value; if (!folder) return drawGuide(null);
  const r = await fetch("/api/agent/siguiente?carpeta=" + encodeURIComponent(folder)).catch(() => null);
  if (folder !== $("folder").value) return;
  if (r && r.status === 404) say("crAIX se actualizó: ciérrelo y ábralo de nuevo para terminar.");
  const d = r && r.ok ? await r.json() : { mensaje: "", acciones: [] }, home = $("nextHome"); drawGuide(d.pasos); offer = d.acciones; if (!$("pend").hidden) d.acciones = d.acciones.filter(a => a.hacer !== "revisar");       // ya están en la lista de abajo
  if (mode === "suscripcion") d.acciones = d.acciones.filter(a => a.hacer !== "completa");       // esa revisión no pasa por la conversación
  if (!here() || !$("busy").hidden || (!home && !started) || document.querySelector(".dform")) return;
  const old = $("next"), end = atEnd(); if (old) old.remove();
  if (home) $("helloTitle").textContent = d.mensaje || "¿Qué quiere hacer?";
  if (!d.mensaje && !doneMsg) { if (home) home.replaceChildren(); return; }
  const c = home || el("div", null, "next"), acts = el("div", null, "acts"); if (!home) c.id = "next";
  d.acciones.forEach((a, i) => { const b = el("button", a.texto, a.enlace ? "link" : i ? "" : "ok"); b.type = "button"; b.onclick = () => act(a, b, c); acts.append(b); });
  c.classList.remove("sure", "costly"); c.replaceChildren(...(doneMsg ? [el("div", doneMsg, "did"), leftList()] : []), ...(home ? [] : [el("b", d.mensaje)]), acts); doneMsg = "";
  if (!home) { add(c); if (end) toEnd(); }
}
/* «Apruebo todo» escrito en el cuadro: no aprueba por sí solo; abre la confirmación en vez de gastar una consulta. */
const ALL = /^\W*((s[ií]|ok|listo|bueno|dale)\W+)?(yo\s+)?(te\s+)?(lo\s+)?apr(ue|o)b\w*\s+(todo|todos|todas)(\s+(lo|los|las)\s+(pendientes?|archivos|dem[aá]s))?\W*$/i;
async function askAll(text) {
  if (!ALL.test(text)) return false;
  await drawNext(); const a = offer.find(x => x.hacer === "todo"), box = $("next") || $("nextHome"); if (!a || !box) return false;
  confirmAll(a, box); return true;
}
function closeText() { if (bubble) draw(); bubble = null; }
let since = 0, clock = 0, thinking = null;
/* El ave de crAIX gira mientras la IA piensa: aquí y en el círculo junto a la barra. */
function orb() { const o = el("span", null, "orb on"), i = el("img"); i.src = "/static/inga.svg"; i.alt = ""; o.append(i); return o; }
function think(show = true) {
  if (thinking) thinking.remove(); thinking = null;
  if (show) { thinking = el("div", null, "think"); thinking.append(orb(), el("span", "Pensando…")); add(thinking); }
}
function busy(b) {
  if (b && !clock) { since = Date.now(); clock = setInterval(tick, 1000); tick(); }
  if (!b) { clearInterval(clock); clock = 0; if (craixOriginal($("msg")).startsWith("La IA está trabajando.")) say(""); }
  $("orb").classList.toggle("on", b); if (!b) think(false);
  $("busy").hidden = !b; $("stop").hidden = !b; $("send").hidden = b; $("stop").disabled = false; $("stop").textContent = "Detener";
  pill();
}
function pill() { const w = !!clock; $("pill").textContent = w ? "Trabajando" : "Activo"; $("pill").className = "pill" + (w ? " wait" : ""); if (window.connPill && !w) connPill(); }
function tick() { const s = Math.round((Date.now() - since) / 1000); $("busy").textContent = `${s} s`; }

function listen(id) {
  if (source) source.close();
  convId = id; stick = true;
  source = new EventSource(withPase("/api/agent/chat/eventos?conversacion=" + id));
  source.onmessage = m => { const e = JSON.parse(m.data); if (on[e.tipo]) on[e.tipo](e); };
  source.addEventListener("vacia", () => { if (source) source.close(); source = null; });
}
async function openConv(id) {
  await api("abrir", { id }); say("");
  busy(false); listen(id);
  if (window.histLoad) histLoad();
}

/* ---------------------------------------------------------------- propuestas: solo la persona decide */
function needName(where) { if ($("who").value.trim()) return false; setup(true); $("who").focus(); where("Escriba su nombre antes de decidir."); return true; }
async function showProposal(slot, id) {
  let p;
  try { p = await loadCard($("folder").value, id); } catch (e) { slot.replaceChildren(el("div", `${id}: ${e.message}`, "note")); return; }
  const c = proposalCard(p, $("folder").value), a = el("div", null, "acts"), info = el("div", null, "err"); let named = null;
  const button = (t, cls, name, extra) => {
    const b = el("button", t, cls);
    b.onclick = async () => {
      if (needName(x => { info.textContent = x; })) return;
      a.querySelectorAll("button").forEach(x => { x.disabled = true; });
      try {
        const r = await person(name, { propuestas: [id], ...extra, ...(named && name === "aprobar" ? { etiqueta: named.etiqueta } : {}) }), bad = (r.fallidas || []).map(f => f.error).join(" · ");
        await showProposal(slot, id); refreshPending();
        if (bad) slot.append(el("div", bad, "note err"));
      } catch (e) { info.textContent = e.message; a.querySelectorAll("button").forEach(x => { x.disabled = false; }); }
    };
    a.append(b);
  };
  const n = (p.datos.recortes || p.datos.archivos || [1]).length;
  if (p.estado === "pendiente") button(n > 1 ? `Aprobar (${n})` : "Aprobar", "ok", "aprobar", { aplicar: true });
  if (p.estado === "aprobada") button("Aplicar", "ok", "aplicar", {});
  if (p.estado === "pendiente" || p.estado === "aprobada") button("Rechazar", "no", "rechazar", {});
  if (p.estado === "aplicada") button("Deshacer", "no", "deshacer", {});
  if (p.estado === "rechazada" && canDeepen(p)) { const b = el("button", "Mirar más a detalle"); b.onclick = () => { if (!needName(x => { info.textContent = x; })) a.replaceWith(offerDetail([id], () => showProposal(slot, id))); }; a.append(b); }
  if (canName(p)) c.append(speciesPicker(p, $("folder").value, t => { named = t; const b = a.firstChild; b.textContent = (t ? "Asignar" : "Aprobar") + (n > 1 ? ` (${n})` : ""); if (t) b.focus(); }));
  c.append(a, info);
  const end = atEnd(), was = slot.querySelector("details.prop"), d = el("details", null, "prop"), sum = el("summary"), f = p.fiabilidad && Math.round(p.fiabilidad.valor * 100); d.open = !!was && was.open;
  sum.append(el("b", plain(p)), el("small", p.archivo ? base(p.archivo) : "")); if (f) sum.append(el("em", f + "%", f >= 85 ? "alta" : f >= 60 ? "media" : "baja")); sum.append(el("small", STATE[p.estado] || "En Decisiones"));
  d.append(sum, c); slot.replaceChildren(d); slot.dataset.id = id; if (end) toEnd();
}
const KIND = { xlsx: "Excel", csv: "Tabla CSV", docx: "Word", pdf: "PDF", html: "Página web", md: "Texto", png: "Imagen" };
function fileCard(name) {
  const c = el("div", null, "card file"), d = el("div"), a = el("a", "Descargar"), ext = name.split(".").pop().toLowerCase();
  d.append(el("b", base(name)), el("div", /(^|\/)identificacion_especies\.csv$/i.test(name) ? "Registros finales de especies · toda la campaña" : KIND[ext] || ext, "muted")); a.href = `/api/agent/archivo?carpeta=${encodeURIComponent($("folder").value)}&nombre=${encodeURIComponent(name)}`;
  a.setAttribute("download", base(name)); c.append(icon("doc"), d); if (!CANT.test(name)) { const v = el("button", "Ver en grande"); v.type = "button"; v.onclick = () => verDocumento($("folder").value, name); c.append(v); } c.append(a); return c;
}
/* En el chat el archivo se ve de una vez: la imagen o el documento, con su barra de desplazamiento. */
const CANT = /\.(xls|zip)$/i;
function filePreview(name) {
  const box = el("div", null, "seen"), folder = $("folder").value, card = fileCard(name);
  if (/\.(png|jpe?g)$/i.test(name)) { const w = el("div", null, "imgs"), i = el("img"); i.alt = base(name); i.src = urlDocumento(folder, name); i.onerror = () => w.remove(); w.append(i); box.append(card, w); return box; }
  const f = el("iframe"); f.title = base(name); f.loading = "lazy"; f.src = urlDocumento(folder, name, true); box.append(card, f); return box;
}
/* Con Claude (terminal o su app) la conversación no pasa por aquí: lo que cree el agente se ofrece encima del pie. */
let madeSeen = "";
function drawMade(list) {
  const box = $("made"), key = list.join("|"); box.hidden = !list.length || !!PROV[mode] || (mode === "suscripcion" && started) || key === madeSeen; if (box.hidden || box.dataset.key === key) return;
  const x = el("button", null, "ghost"); x.type = "button"; x.append(icon("x")); x.title = "Ocultar"; x.setAttribute("aria-label", "Ocultar"); x.onclick = () => { madeSeen = key; box.hidden = true; };
  const top = el("div", null, "madetop"); top.append(el("b", list.length === 1 ? "Archivo listo" : "Archivos listos"), x); box.dataset.key = key; box.replaceChildren(top, ...list.map(fileCard));
}
/* Decisiones: el aviso solo aparece si un agente trabajó en esta campaña desde que se abrió crAIX (aquí, en la app de Claude…). */
let waiting = { ids: [], simples: [] };
async function refreshPending() {
  if (!$("folder").value) return;
  const r = await fetch("/api/agent/pendientes?carpeta=" + encodeURIComponent($("folder").value)).catch(() => null);
  waiting = r && r.ok ? await r.json() : { ids: [], simples: [], total: 0 };
  drawMade(waiting.archivos || []);
  drawOthers(waiting.otras || []);
  await drawPending(); await drawBehavior();
}
/* El agente pudo dejar decisiones en otra campaña durante esta conversación: se dice cuál y se abre desde aquí. */
function drawOthers(list) {
  const box = $("others"), key = list.map(o => o.carpeta + o.total).join("|"); box.hidden = !list.length || !$("deck").hidden; if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.replaceChildren(...list.map(o => { const row = el("div"), go = el("button", "Ver", "ok"); go.type = "button"; go.onclick = () => openOther(o.carpeta); row.append(el("span", `${o.total === 1 ? "1 decisión" : o.total + " decisiones"} en «${base(o.carpeta)}»`), go); return row; }));
}
function openOther(folder) {
  $("folder").value = folder; header(folder);
  if (parent !== window) parent.postMessage({ craix: "abrir", carpeta: folder }, location.origin);
  return deck(true);
}
/* Lo pendiente está siempre al final del chat, también en el inicio y con Claude: se decide ahí mismo, sin abrir nada. */
let pendKey = "", bag = {}, split = new Set();       // bag: tarjetas agrupadas de la última consulta; split: las que se quieren decidir una por una
function thumb(p, folder) {
  const img = el("img"), ev = p.evidencia.recorte_1 || p.evidencia.recorte || Object.values(p.evidencia).pop(); img.alt = ""; img.loading = "lazy"; img.onerror = () => { img.style.visibility = "hidden"; };
  img.src = ev ? `/api/agent/evidencia?carpeta=${encodeURIComponent(folder)}&nombre=${encodeURIComponent(ev)}` : p.fotos.length ? `/api/review/file?data_folder=${encodeURIComponent(folder)}&id=${encodeURIComponent(p.fotos[0])}` : "/static/craix_ave.png"; return img;
}
const score = p => { const v = Math.round(p.fiabilidad.valor * 100), c = el("em", v + "%", v >= 85 ? "alta" : v >= 60 ? "media" : "baja"); c.title = "Fiabilidad según " + p.fiabilidad.fuente; return c; };
const whereIs = p => { if (p.tipo === "accion" && p.datos.accion === "programar_proceso") return p.datos.resumen.filter(r => r[0] === "Cámaras").map(r => `Cámaras: ${r[1]}`).join(""); if (p.tipo === "accion") return p.datos.resumen.map(([k, v]) => `${k}: ${v}`).slice(0, 3).join(" · ") + (p.datos.resumen.length > 3 ? ` · y ${p.datos.resumen.length - 3} más` : ""); const at = p.lugares || []; return at.length > 1 ? `${at.length} videos o fotos` : at.length ? [base(at[0].id), at[0].camara].join(" · ") : [p.archivo && base(p.archivo), p.camara].filter(Boolean).join(" · ") || p.justificacion; };
const inVideo = p => (p.datos.recortes || [1]).length + p.video_otros;
const wholeText = p => `Aplicar a los ${inVideo(p)} individuos del video`;
function decided() { if (parent !== window) parent.postMessage({ craix: "cambio" }, location.origin); log.querySelectorAll("[data-id]").forEach(s => showProposal(s, s.dataset.id)); pendKey = ""; nextStep(); return refreshPending(); }
async function drawPending() {
  const box = $("pend"), folder = $("folder").value; if (!waiting.total || !$("deck").hidden) { box.hidden = true; pendKey = ""; return; }
  const key = folder + "|" + waiting.ids.join(); if (key === pendKey) { box.hidden = false; return; }
  const r = await fetch("/api/agent/bandeja?carpeta=" + encodeURIComponent(folder)).catch(() => null), d = r && r.ok ? await r.json() : null; if (folder !== $("folder").value || !$("deck").hidden) return;
  const rows = d ? [...d.claras, ...d.dudosas] : [], was = box.hidden, end = atEnd(), n = rows.length || waiting.total, open = store.get("craix.decisiones.lista") !== "no";
  const top = el("div", null, "ptop"), face = el("span", null, "face"), list = el("div", null, "plist"), info = el("div", null, "err"), who = nameBox(), see = el("button", "Ver en grande y lo ya decidido", "link see"), all = el("button", n > 1 ? `Aprobar todas (${n})` : "Aprobar", "ok"), fold = el("button", null, "ghost");
  pendKey = d ? key : ""; box.hidden = false; info.setAttribute("role", "alert"); face.append(icon("inga")); see.type = all.type = fold.type = "button"; see.onclick = () => deck(true);
  fold.textContent = open ? "▾" : "▴"; fold.title = open ? "Ocultar la lista" : "Mostrar la lista"; fold.setAttribute("aria-label", fold.title); fold.setAttribute("aria-expanded", open); fold.onclick = () => { store.set("craix.decisiones.lista", open ? "no" : "si"); pendKey = ""; drawPending(); };
  const run = async (name, ids, extra, p) => {
    if (!who.take()) { info.textContent = "Escriba su nombre: queda en el registro."; who.box.hidden = false; who.box.focus(); return; }
    info.textContent = ""; box.querySelectorAll("button").forEach(x => { x.disabled = true; });
    try {
      const r = await person(name, { propuestas: ids, ...extra }), bad = [...new Set((r.fallidas || []).map(f => f.error))].join(" · "); await decided(); if (bad) say(bad);
      if (name === "rechazar" && p && canDeepen(p) && PROV[mode]) { const o = add(offerDetail(ids, () => { o.remove(); refreshPending(); })); toEnd(); }
    } catch (e) { info.textContent = e.message; box.querySelectorAll("button").forEach(x => { x.disabled = false; }); }
  };
  /* Con alerta se dice cuál es antes de aprobar, ahí mismo. */
  const care = (some, go) => {
    const why = [...new Set(some.filter(p => p.critica).flatMap(p => p.motivos_criticos))]; if (!why.length) return go();
    const c = el("div", null, "pcare"), yes = el("button", "Sí, aprobar", "ok"), no = el("button", "Volver"), acts = el("div", null, "acts"); yes.type = no.type = "button"; yes.onclick = go; no.onclick = () => c.remove(); acts.append(yes, no);
    box.querySelectorAll(".pcare").forEach(x => x.remove()); c.append(el("b", "Antes de aprobar"), el("span", why.slice(0, 4).join("; ") + "."), acts); top.after(c); yes.focus();
  };
  all.hidden = !d; all.onclick = () => care(rows, () => run("aprobar", rows.flatMap(p => p.ids), { aplicar: true, con_alertas: true }));
  bag = Object.fromEntries(rows.map(p => [p.id, p]));
  rows.forEach(p => {
    const x = el("div", null, "prow"), b = el("button", null, "open"), t = el("span"); b.type = "button"; b.title = "Ver en grande"; t.append(el("b", plain(p)), el("small", whereIs(p))); b.append(thumb(p, folder), t); if (p.fiabilidad) b.append(score(p));
    b.onclick = async () => { await deck(true); one(rows.map(o => o.id), rows.indexOf(p)); }; x.append(b);
    [["si", "ok", "Aprobar"], ["no", "x", "Rechazar"]].forEach(([v, ic, w]) => { const m = el("button", null, "mk " + v); m.type = "button"; m.append(icon(ic)); m.title = w; m.setAttribute("aria-label", w + ": " + plain(p)); m.onclick = () => v === "si" ? care([p], () => run("aprobar", p.ids, { aplicar: true, con_alertas: true })) : run("rechazar", p.ids, {}, p); x.append(m); });
    if (p.video_otros) { const w = el("button", wholeText(p), "link"); w.type = "button"; w.onclick = () => care([p], () => run("aprobar", p.ids, { aplicar: true, con_alertas: true, todo_el_video: true })); x.append(w); }
    list.append(x);
  });
  top.append(face, el("b", n === 1 ? "1 decisión lo espera" : `${n} decisiones lo esperan`), all, fold); list.append(see); list.hidden = !open; box.replaceChildren(top, who.box, info, list); who.box.hidden = true;
  if (was) nextStep(); if (end) toEnd();
}
/* El comportamiento que propuso una IA también se decide aquí: todo junto o video por video. Para corregir el texto se abre el video en Resumen. */
let behKey = "";
async function drawBehavior() {
  const box = $("behav"), folder = $("folder").value, w = waiting.comportamiento || { total: 0 }; if (!w.total || !$("deck").hidden) { box.hidden = true; behKey = ""; return; }
  const key = folder + "|" + w.clave; if (key === behKey) { box.hidden = false; return; }
  const r = await fetch("/api/comportamiento/por_confirmar?carpeta=" + encodeURIComponent(folder)).catch(() => null), rows = r && r.ok ? (await r.json()).datos : []; if (folder !== $("folder").value || !$("deck").hidden) return;
  if (!rows.length) { box.hidden = true; return; }
  const end = atEnd(), n = rows.length, saved = store.get("craix.comportamiento.lista"), open = saved ? saved !== "no" : !waiting.total;      // con otras decisiones a la vista empieza plegada
  const top = el("div", null, "ptop"), face = el("span", null, "face"), list = el("div", null, "plist"), info = el("div", null, "err"), who = nameBox(), all = el("button", n > 1 ? `Aprobar todos (${n})` : "Aprobar", "ok"), fold = el("button", null, "ghost");
  behKey = key; box.hidden = false; info.setAttribute("role", "alert"); face.append(icon("inga")); all.type = fold.type = "button";
  fold.textContent = open ? "▾" : "▴"; fold.title = open ? "Ocultar la lista" : "Mostrar la lista"; fold.setAttribute("aria-label", fold.title); fold.setAttribute("aria-expanded", open); fold.onclick = () => { store.set("craix.comportamiento.lista", open ? "no" : "si"); behKey = ""; drawBehavior(); };
  const run = async (some, yes) => {
    if (!who.take()) { info.textContent = "Escriba su nombre: queda en el registro."; who.box.hidden = false; who.box.focus(); return; }
    info.textContent = ""; box.querySelectorAll("button").forEach(x => { x.disabled = true; });
    try {
      const d = (await post("/api/comportamiento/decidir_varios", { carpeta: folder, persona: $("who").value, aprobar: yes, videos: Object.fromEntries(some.map(x => [x.id, x.version])) })).datos;
      if (parent !== window) parent.postMessage({ craix: "cambio" }, location.origin);
      behKey = ""; await refreshPending(); if (d.fallidas.length) say(d.fallidas.slice(0, 3).map(f => f.error).join(" "));
    } catch (e) { info.textContent = e.message; box.querySelectorAll("button").forEach(x => { x.disabled = false; }); }
  };
  const sure = (title, text, yes, go) => {
    const c = el("div", null, "pcare"), a = el("button", yes, "ok"), no = el("button", "Volver"), acts = el("div", null, "acts"); a.type = no.type = "button"; a.onclick = go; no.onclick = () => c.remove(); acts.append(a, no);
    box.querySelectorAll(".pcare").forEach(x => x.remove()); c.append(el("b", title), el("span", text), acts); top.after(c); a.focus();
  };
  const some = rows.filter(x => x.destacado).length;
  all.onclick = () => n === 1 ? run(rows, true) : sure(`¿Aprobar los ${n} análisis?`, "Quedan confirmados a su nombre." + (some ? ` Revise antes los primeros de la lista (${some}): tienen cría, presa o interacción, donde la IA más se equivoca.` : ""), "Sí, aprobar", () => run(rows, true));
  rows.forEach(x => {
    const p = el("div", null, "prow beh"), b = el(parent === window ? "div" : "button", null, "open"), t = el("span"), img = el("img"); img.alt = ""; img.loading = "lazy"; img.onerror = () => { img.style.visibility = "hidden"; };
    img.src = x.foto ? `/api/review/file?data_folder=${encodeURIComponent(folder)}&id=${encodeURIComponent(x.foto)}` : "/static/craix_ave.png";
    t.append(el("b", x.especie), el("small", x.conductas.join(" · ") || "Sin conductas marcadas."), el("small", x.se_ve, "said"), el("small", `${x.nombre} · ${x.camara}`)); if (x.reemplaza) t.append(el("small", "Usted ya había revisado este video: al aprobar, queda este análisis.", "said"));
    if (parent !== window) { b.type = "button"; b.title = "Ver el video en Resumen"; b.onclick = () => parent.postMessage({ craix: "comportamiento", id: x.id }, location.origin); }
    b.append(img, t); p.append(b);
    [["si", "ok", "Aprobar"], ["no", "x", "Rechazar"]].forEach(([v, ic, w]) => { const m = el("button", null, "mk " + v); m.type = "button"; m.append(icon(ic)); m.title = w; m.setAttribute("aria-label", w + ": " + x.nombre); m.onclick = () => run([x], v === "si"); p.append(m); });
    list.append(p);
  });
  if (n > 1) { const none = el("button", "Rechazar todos", "link see"); none.type = "button"; none.onclick = () => sure(`¿Rechazar los ${n} análisis?`, "Los videos quedan otra vez por analizar; no se borra ninguno.", "Sí, rechazar", () => run(rows, false)); list.append(none); }
  top.append(face, el("b", n === 1 ? "1 comportamiento" : `${n} comportamientos`), all, fold); list.hidden = !open; box.replaceChildren(top, who.box, info, list); who.box.hidden = true; if (end) toEnd();
}
/* Bandeja: las sugerencias se acumulan aquí. Se marca cada una (aprobar o rechazar) y se aplican juntas cuando la persona quiera. */
let marks = {}, tab = "pendientes";
async function tray() {
  single = "";
  mirror(null);
  const box = $("deck"), folder = $("folder").value, r = await fetch("/api/agent/bandeja?carpeta=" + encodeURIComponent(folder)).catch(() => null), d = r && await r.json().catch(() => ({}));
  if (box.hidden) return;
  if (!r || !r.ok) {                  // un error nunca se muestra como «no hay nada»
    const x = el("div", null, "hello"), again = el("button", "Reintentar", "ok"), back = el("button", "Volver"), acts = el("div", null, "dacts2"); again.onclick = tray; back.onclick = () => deck(false); acts.append(again, back);
    x.append(el("h2", "No se pudieron abrir las decisiones"), el("p", !r ? "crAIX no responde." : r.status === 404 ? "crAIX se actualizó mientras estaba abierto. Ciérrelo y ábralo de nuevo; las decisiones siguen guardadas." : typeof d.detail === "string" ? d.detail : "Error " + r.status), acts); box.replaceChildren(x); return;
  }
  const open = [...d.claras, ...d.dudosas]; bag = Object.fromEntries(open.map(p => [p.id, p])); split = new Set(); const top = el("div", null, "dtop"), close = el("button", null, "ghost"), tabs = el("div", null, "dtabs"), info = el("div", null, "err"), foot = el("div", null, "dfoot"), go = el("button", "", "ok"), who = nameBox();
  close.append(icon("x")); close.title = "Cerrar"; close.setAttribute("aria-label", "Cerrar"); close.onclick = () => deck(false); info.setAttribute("role", "alert");
  [["pendientes", `Por decidir (${open.length})`], ["decididas", `Decididas (${d.decididas.length})`]].forEach(([k, t]) => { const b = el("button", t, k === tab ? "on" : ""); b.setAttribute("aria-pressed", k === tab); b.onclick = () => { tab = k; tray(); }; tabs.append(b); });
  top.append(tabs, close); marks = Object.fromEntries(Object.entries(marks).filter(([id]) => open.some(p => p.id === id)));
  const count = v => Object.values(marks).filter(x => x === v).length;
  const paint = () => {
    box.querySelectorAll(".drow[data-id]").forEach(x => { x.dataset.mark = marks[x.dataset.id] || ""; x.querySelectorAll(".mk").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === marks[x.dataset.id])); });
    const y = count("si"), n = count("no"); foot.hidden = !(y + n); go.textContent = "Aplicar: " + [y && `${y} aprobar`, n && `${n} rechazar`].filter(Boolean).join(" · ");
    const care = open.filter(p => p.critica && marks[p.id] === "si"); info.textContent = care.length ? `Aprobará ${care.length} con alerta: ${[...new Set(care.flatMap(p => p.motivos_criticos))].slice(0, 3).join("; ")}.` : "";
  };
  const row = (p, ids) => {
    const x = el("div", null, "drow"), body = el("button", null, "open"), txt = el("span"); x.dataset.id = p.id;
    txt.append(el("b", plain(p)), el("small", whereIs(p))); body.append(thumb(p, folder), txt); body.title = "Ver en grande";
    if (p.fiabilidad) body.append(score(p));
    const links = videoLinks(p, folder, 3); x.append(body); setTimeout(() => x.append(links));
    if (!ids) { x.append(el("span", STATE[p.estado], "stamp " + p.estado)); if (p.estado === "aplicada") { const u = el("button", "Deshacer", "link"); u.onclick = async () => { u.disabled = true; try { await person("deshacer", { propuestas: [p.id] }); await tray(); } catch (e) { info.textContent = e.message; u.disabled = false; } }; x.append(u); } if (p.estado === "rechazada" && canDeepen(p)) { const u = el("button", "Mirar a detalle", "link"); u.onclick = () => x.after(offerDetail([p.id], tray)); x.append(u); } body.onclick = () => one([p.id], 0); return x; }
    body.onclick = () => one(ids, ids.indexOf(p.id));
    [["si", "ok", "Aprobar"], ["no", "x", "Rechazar"]].forEach(([v, ic, t]) => {
      const b = el("button", null, "mk " + v); b.dataset.v = v; b.append(icon(ic)); b.title = v === "si" && p.critica ? "Tiene una alerta: ábrala para aprobarla" : t; b.setAttribute("aria-label", t + ": " + plain(p));
      b.onclick = () => { if (v === "si" && p.critica) return body.onclick(); if (marks[p.id] === v) delete marks[p.id]; else marks[p.id] = v; paint(); }; x.append(b);
    });
    return x;
  };
  const group = (title, hint, rows, all, v, both) => {
    if (!rows.length) return []; const h = el("div", null, "dgroup"), l = el("div"); l.append(el("b", title), el("small", hint)); h.append(l);
    const many = (t, w) => { const b = el("button", t, "link"); b.onclick = () => { const on = rows.every(p => marks[p.id] === w); rows.forEach(p => { if (on) delete marks[p.id]; else marks[p.id] = w; }); paint(); }; h.append(b); };
    if (rows.length > 1) { if (both) many("Aprobar todas", "si"); many(all, v); }
    return [h, ...rows.map(p => row(p, open.map(o => o.id)))];
  };
  go.onclick = async () => {
    if (!who.take()) { info.textContent = "Escriba su nombre."; return; }
    const all = k => bag[k] && bag[k].ids || [k], yes = Object.keys(marks).filter(k => marks[k] === "si").flatMap(all), no = Object.keys(marks).filter(k => marks[k] === "no").flatMap(all); go.disabled = true; go.textContent = "Aplicando…";
    try {
      if (no.length) await person("rechazar", { propuestas: no });
      const res = yes.length ? await person("aprobar", { propuestas: yes, aplicar: true, con_alertas: true }) : {}; marks = {}; if (parent !== window) parent.postMessage({ craix: "cambio" }, location.origin); await tray();
      const bad = (res.fallidas || []).map(f => `${f.id}: ${f.error}`).join(" · "); if (bad) $("deck").querySelector(".err").textContent = bad;
      const again = no.filter(id => { const p = open.find(o => o.ids.includes(id)); return p && canDeepen(p); }); if (again.length) $("deck").querySelector(".dtop").after(offerDetail(again, tray));
    } catch (e) { await tray(); $("deck").querySelector(".err").textContent = e.message; }
  };
  const list = tab === "decididas" ? (d.decididas.length ? d.decididas.map(p => row(p)) : [el("div", "Aún no hay decisiones.", "muted")])
    : open.length ? [...group("INGA las ve claras", "Sugiere aprobarlas", d.claras, "Aprobar todas", "si"), ...group("Mírelas con calma", "Dudosas o con alerta: quizá haya que rechazarlas", d.dudosas, "Rechazar todas", "no", true)] : [empty(d.otras, d.rechazados, d.decididas.length)];
  foot.append(who.box, go); box.replaceChildren(top, info, ...list, foot); paint();
}
function empty(others = [], no = 0, some = 0) { const end = el("div", null, "hello"), ave = el("img", null, "big"), b = el("button", "Volver", "ok"), acts = el("div", null, "dacts2"); ave.src = "/static/inga.svg"; ave.alt = ""; b.onclick = () => deck(false); end.append(ave, el("h2", others.length ? "En esta campaña no hay nada por decidir" : "Todo decidido"));
  others.forEach(o => { const go = el("button", `Ver ${o.total} en «${base(o.carpeta)}»`, "ok"); go.onclick = () => openOther(o.carpeta); acts.append(go); });
  if (no || some) {
    const go = el("button", no ? `Revisar los rechazados (${no})` : "Repaso rápido desde la primera especie", "ok"); go.onclick = () => review_(!no);
    if (no) end.append(el("p", "Al terminar, crAIX vuelve a la primera especie para el repaso rápido.", "muted")); acts.append(go); b.className = "";
  }
  const beh = (waiting.comportamiento || {}).total; if (beh) { const go = el("button", `Ver comportamientos por confirmar (${beh})`, "ok"); go.onclick = () => { store.set("craix.comportamiento.lista", "si"); deck(false); }; acts.prepend(go); b.className = ""; }
  if (others.length) b.className = ""; acts.append(b); end.append(acts); return end; }
function nameBox() {
  const i = el("input"); i.placeholder = "Su nombre, para el registro"; i.autocomplete = "name"; i.className = "dwho"; i.hidden = !!$("who").value.trim();
  return { box: i, take() { if (!i.hidden) { $("who").value = i.value; store.set("craix.agente.quien", i.value); } const ok = !!$("who").value.trim(); if (!ok) i.focus(); return ok; } };
}
/* La persona decidió en la pantalla de crAIX y no aquí: esa sugerencia sale sola y se sigue con la próxima. Si lo decidido fue otra cosa, no se toca nada. */
let telling = Promise.resolve();      // dos correcciones seguidas: una tras otra, y con la tarjeta ya dibujada
const outside = () => (telling = telling.then(() => drawing).then(followed).catch(() => {}));
async function followed() {
  const folder = $("folder").value, was = single, ask = await fetch("/api/agent/bandeja?carpeta=" + encodeURIComponent(folder)).catch(() => null), d = ask && ask.ok ? await ask.json() : null;
  if (!d || folder !== $("folder").value) return; log.querySelectorAll("[data-id]").forEach(s => showProposal(s, s.dataset.id)); pendKey = ""; nextStep();
  if ($("deck").hidden) return refreshPending();
  refreshPending(); if (!was) return $("deck").querySelector(".dtabs") ? tray() : undefined;
  if (was !== single) return;                                                                  // mientras tanto se decidió aquí
  const rows = [...d.claras, ...d.dudosas], now = queue[at], old = bag[now], size = p => p ? p.ids.join() + "|" + (p.datos.recortes || p.datos.archivos || []).length : "";
  const count = p => p ? (p.datos.recortes || p.datos.archivos || [1]).length : 0, home = id => split.has(id) ? (rows.some(p => p.ids.includes(id)) ? id : null) : (rows.find(p => p.ids.some(x => x === id || ((bag[id] || {}).ids || []).includes(x))) || {}).id || null;
  const next = queue.slice(at).map(home), gone = next[0] === null, same = next[0] === now && (split.has(now) ? true : size(old) === size(rows.find(p => p.id === now)));
  queue = [...new Set([...queue.slice(0, at), ...next.filter(Boolean)])]; at = Math.min(at, queue.length); bag = Object.fromEntries(rows.map(p => [p.id, p]));
  if (same) { const n = $("deck").querySelector(".dtop b"); if (n) n.textContent = `${at + 1} de ${queue.length}`; return; }
  const n = count(rows.find(p => p.id === queue[at])), less = count(old) - n;
  await showDecision(gone ? "✓ Ya la decidió usted. Siguiente sugerencia." : less < 0 ? "Volvió lo que usted deshizo." : `✓ Usted ya decidió ${Math.max(1, less)}. ${n === 1 ? "Falta 1" : `Faltan ${n}`} de esta sugerencia.`, !gone);
}
async function one(ids, i) { queue = ids; at = i; done = 0; await showDecision(); }
/* Una decisión a la vez, con la foto grande. */
let queue = [], at = 0, done = 0;
async function deck(open) {
  if (!open) mirror(null);
  $("deck").hidden = !open; if (!open) { $("deck").replaceChildren(); log.querySelectorAll("[data-id]").forEach(s => showProposal(s, s.dataset.id)); nextStep(); return refreshPending(); }
  setup(false); $("deck").replaceChildren(el("div", "Buscando decisiones…", "load")); $("deck").hidden = false; await refreshPending(); $("pend").hidden = $("behav").hidden = $("others").hidden = true; marks = {}; await tray();
}
let single = "";                     // la tarjeta abierta en grande; vacío en la lista o mientras se pregunta otra cosa
let drawing = Promise.resolve();
const showDecision = (note, stay) => (drawing = drawDecision(note, stay));
/* `stay`: la misma sugerencia con menos recortes; la pantalla principal se queda donde la persona está corrigiendo. */
async function drawDecision(note, stay) {
  const box = $("deck"), top = el("div", null, "dtop"), close = el("button", null, "ghost"); close.append(icon("x")); close.title = "Volver a Decisiones"; close.setAttribute("aria-label", "Volver a Decisiones"); close.onclick = tray;
  const bar = el("div", null, "dbar"), fill = el("i"); fill.style.width = (queue.length ? 100 * at / queue.length : 100) + "%"; bar.append(fill);
  top.append(el("b", at < queue.length ? `${at + 1} de ${queue.length}` : ""), bar, close);
  single = ""; if (at >= queue.length) return tray();
  const id = queue[at], folder = $("folder").value; let p;
  const pack = !split.has(id) && bag[id] && bag[id].ids.length > 1 ? bag[id] : null;
  try { p = await loadCard(folder, id); if (pack && p.estado === "pendiente") p = pack; } catch (e) { box.replaceChildren(top, el("div", e.message, "note")); return; }
  if (p.estado !== "pendiente") { if (queue.length > 1) { at++; return drawDecision(); } box.replaceChildren(top, proposalCard(p, folder)); return; }
  const info = el("div", null, "err"), acts = el("div", null, "dacts"), who = el("input"), told = el("div", typeof note === "string" ? note : "", "dnote"); info.setAttribute("role", "alert"); told.setAttribute("role", "status"); told.hidden = !told.textContent;
  who.placeholder = "Su nombre, para el registro"; who.autocomplete = "name"; who.className = "dwho"; who.hidden = !!$("who").value.trim(); who.onchange = () => { $("who").value = who.value; store.set("craix.agente.quien", who.value); };
  let named = null;                    // la especie que eligió la persona
  const decide = (name, ids, extra) => async () => {
    if (!who.hidden) who.onchange(); if (!$("who").value.trim()) { info.textContent = "Escriba su nombre."; who.focus(); return; }
    box.querySelectorAll("button").forEach(x => { x.disabled = true; }); single = "";
    try {
      const r = await person(name, { propuestas: ids, ...extra, ...(named && name === "aprobar" ? { etiqueta: named.etiqueta } : {}) }), bad = (r.fallidas || []).map(f => `${f.id}: ${f.error}`).join(" · ");
      if (bad) { single = id; info.textContent = bad; box.querySelectorAll("button").forEach(x => { x.disabled = false; }); return; }
      if (parent !== window) parent.postMessage({ craix: "cambio" }, location.origin);
      nextStep(); refreshPending();
      done += ids.length; at++;
      if (name === "rechazar" && canDeepen(p)) return box.replaceChildren(top, offerDetail(ids, showDecision));
      await showDecision();
    } catch (e) { single = id; info.textContent = e.message; box.querySelectorAll("button").forEach(x => { x.disabled = false; }); }
  };
  const btn = (ic, t, cls, fn) => { const b = el("button", null, cls); if (ic) b.append(icon(ic)); b.append(t); b.onclick = fn; return b; };
  const mine = pack ? pack.ids : [id], k = (p.datos.recortes || p.datos.archivos || [1]).length, more = el("div", null, "dmore");
  acts.append(btn("x", "Rechazar", "no", decide("rechazar", mine, {})), btn("", "Después", "", () => { at++; showDecision(); }), btn("ok", k > 1 ? `Aprobar (${k})` : "Aprobar", "ok", decide("aprobar", mine, { aplicar: true, con_alertas: true })));
  const go = acts.lastChild, pick = canName(p) ? [speciesPicker(p, folder, t => { named = t; go.lastChild.textContent = (t ? "Asignar" : "Aprobar") + (k > 1 ? ` (${k})` : ""); if (t) go.focus(); })] : [];
  if (p.video_otros) more.append(btn("ok", wholeText(p), "", decide("aprobar", mine, { aplicar: true, con_alertas: true, todo_el_video: true })));
  if (pack) more.append(btn("", "Decidir una por una", "link", () => { pack.ids.forEach(x => split.add(x)); queue.splice(at, 1, ...pack.ids); showDecision(); }));
  box.replaceChildren(top, told, proposalCard(p, folder), ...pick, who, info, acts, more); single = id;
  box.scrollTop = 0; if (stay !== true) mirror(p);
}
/* La IA llegó cerca y la persona sabe cuál es: la elige aquí mismo, sin pedírselo a la IA. Al abrirlo salen las del mismo grupo. */
const canName = p => p.estado === "pendiente" && (p.tipo === "especie" || p.tipo === "especie_lote" || (p.tipo === "aceptar_especies" && Object.keys(p.datos.especies).length === 1));
function speciesPicker(p, folder, onPick) {
  const box = el("div", null, "pick"), i = el("input"), list = el("ul"); let rows = [], sel = 0, asked = 0, wait = 0, label = p.datos.etiqueta || "";
  i.type = "search"; i.placeholder = "¿Sabe cuál es? Busque la especie…"; i.setAttribute("aria-label", "Buscar la especie para asignarla"); i.autocomplete = "off"; list.hidden = true; box.append(i, list);
  const mark = n => { sel = n; [...list.querySelectorAll("button.sp")].forEach((b, k) => { b.classList.toggle("on", k === n); if (k === n) b.scrollIntoView({ block: "nearest" }); }); };
  const shut = () => { asked++; clearTimeout(wait); list.hidden = true; };
  const take = t => {
    shut(); const c = el("div", null, "picked"), x = el("button", null, "ghost"), n = el("span"); n.append(el("b", t.nombre_comun), el("i", t.nombre_cientifico)); if (!t.en_pais) n.append(el("small", "No se espera en el país"));
    x.type = "button"; x.append(icon("x")); x.title = "Quitar y dejar la propuesta de la IA"; x.setAttribute("aria-label", x.title); x.onclick = () => { box.replaceChildren(i, list); i.value = ""; onPick(null); i.focus(); };
    c.append(n, x); box.replaceChildren(c); onPick(t);
  };
  /* No está en el diccionario: se agrega sin salir de la tarjeta. El grupo lo pone crAIX. */
  const create = (common, sci) => {
    shut(); const f = el("form", null, "newsp"), a = el("input"), b = el("input"), err = el("div", null, "err"), acts = el("div", null, "acts"), ok = el("button", "Agregar y elegir", "ok"), no = el("button", "Cancelar");
    const row = (t, x) => { const l = el("label", t); l.append(x); return l; }; a.value = common; b.value = sci; b.placeholder = "p. ej. Amazilia tzacatl"; b.spellcheck = false; no.type = "button"; err.setAttribute("role", "alert");
    no.onclick = () => { box.replaceChildren(i, list); i.focus(); }; acts.append(ok, no); f.append(el("b", "Agregar al diccionario"), row("Nombre común", a), row("Nombre científico", b), el("small", "Revise la ortografía: el diccionario es de todas sus campañas."), err, acts);
    f.onsubmit = async e => {
      e.preventDefault(); if (needName(x => { err.textContent = x; })) return; ok.disabled = true;
      try { take(await person("agregar_especie", { nombre_comun: a.value, nombre_cientifico: b.value, etiqueta: label })); } catch (x) { err.textContent = x.message; ok.disabled = false; }
    };
    box.replaceChildren(f); (a.value ? (b.value ? ok : b) : a).focus();
  };
  const choose = t => t.nueva ? create(t.nombre_comun, t.nombre_cientifico) : take(t);
  const find = async () => {
    const n = ++asked, q = i.value.trim(); if (q.length === 1) return; let r;
    try { const a = await fetch(`/api/agent/especies?carpeta=${encodeURIComponent(folder)}&q=${encodeURIComponent(q)}&cerca=${encodeURIComponent(label)}`); r = await a.json(); if (!a.ok) throw new Error(r.detail); } catch (e) { r = null; }
    if (n !== asked || !box.isConnected) return; rows = r || [];
    list.replaceChildren(...(!q && rows.length ? [el("li", "Del mismo grupo que propuso la IA", "lbl")] : []), ...rows.map(t => {
      const li = el("li"), b = el("button", null, "sp"); b.type = "button"; b.append(el("b", t.nombre_comun), el("i", t.nombre_cientifico)); const tag = t.nueva ? "la propone la IA · falta en el diccionario" : t.ya_vista ? "ya está en esta campaña" : !t.en_pais ? "no se espera en el país" : t.nivel !== "especie" ? t.nivel : ""; if (tag) b.append(el("small", tag));
      b.onmousedown = e => e.preventDefault(); b.onclick = () => choose(t); li.append(b); return li; }));
    if (r) { const li = el("li", q && !rows.length ? "No está en el diccionario. " : "", "lbl"), b = el("button", q ? `Agregar «${q}»` : "¿No está? Agregarla", "link"); b.type = "button"; b.onmousedown = e => e.preventDefault(); b.onclick = () => create(q, ""); li.append(b); list.append(li); }
    if (!r) list.append(el("li", "No se pudo buscar. Intente de nuevo.", "lbl"));
    list.hidden = !list.childNodes.length; if (rows.length) mark(0);
  };
  i.onfocus = find; i.oninput = () => { clearTimeout(wait); wait = setTimeout(find, 160); }; i.onblur = () => setTimeout(shut, 150);
  i.onkeydown = e => {
    if (e.key === "Escape" && !list.hidden) { e.preventDefault(); e.stopPropagation(); shut(); }
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && rows.length && !list.hidden) { e.preventDefault(); mark((sel + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length); }
    else if (e.key === "Enter") { e.preventDefault(); if (!list.hidden && rows[sel]) choose(rows[sel]); }
  };
  return box;
}
/* La pantalla principal abre el archivo o recorte de la propuesta que se está decidiendo. */
function mirror(p) {
  if (parent === window) return;
  const d = p ? p.datos : {}, crops = !p ? [] : Array.isArray(d.recortes) ? d.recortes : d.recorte ? [d.recorte] : [], id = !p ? "" : crops[0] || p.archivo || (d.archivos || [])[0];
  parent.postMessage({ craix: "decision", id, fase: crops.length ? "especies" : "deteccion" }, location.origin);
}

/* ---------------------------------------------------------------- pantalla */
function setup(open, tab) { $("setup").hidden = !open; $("setupBtn").setAttribute("aria-expanded", open); document.body.classList.toggle("setting", open); if (open) showTab(tab); else $("setup").scrollTop = 0; }
function header(folder) { $("title").replaceChildren("INGA", ...(base(folder) ? [el("small", base(folder))] : [])); $("title").title = folder || ""; }
const SUGS = [["search", "Ver cómo va", "¿Cómo va la campaña y qué falta por revisar?"],
  ["play", "Procesar pendientes", "Inicia el procesamiento de las cámaras pendientes."],
  ["paw", "Revisar con INGA", ""],
  ["doc", "Sacar la tabla", "Genera la tabla de identificaciones y dime cuántos registros hay por especie."]];
/* Inicio: lo que falta para conectar (un paso a la vez, lo dibuja chatpaneles.js) y qué se puede pedir. */
function welcome() {
  const box = el("div", null, "hello"), ave = el("img", null, "big"), conn = el("div"), list = el("div", null, "sugs"); conn.id = "conn"; ave.src = "/static/inga.svg"; ave.alt = "";
  SUGS.forEach(([ic, t, text]) => { const b = el("button", null, "sug"); b.type = "button"; b.append(icon(ic), el("b", t)); b.onclick = () => { if (!text) return directForm({}); $("text").value = text; grow(); $("form").requestSubmit(); }; list.append(b); });
  const title = el("h2", "¿Qué quiere hacer?"), next = el("div"); const zone = el("div", null, "zone"); title.id = "helloTitle"; next.id = "nextHome"; zone.id = "zoneHome";
  const hi = el("p", null, "iam"), more = el("button", "¿Qué hace?", "link"); more.type = "button";
  hi.append(el("b", "Hola, soy INGA"), " Su auxiliar biólogo en crAIX. ");
  if (parent !== window) { more.onclick = () => parent.postMessage({ craix: "ayuda", id: "inga" }, location.origin); hi.append(more); }
  box.append(ave, hi, title, next, conn, zone, list);
  log.replaceChildren(box); if (window.drawConn) drawConn(); nextStep(); askZone();
}
async function fresh() {
  await api("nueva");
  if (source) { source.close(); source = null; }
  convId = convModel = ""; started = false; bubble = steps = null; spent = null; drawCost(); badge(); say(""); busy(false); welcome();
  if (nextFolder) { $("folder").value = nextFolder; nextFolder = ""; }
  header($("folder").value); refreshPending(); if (window.histLoad) histLoad();
}
let nextFolder = "";               // campaña que se abrió en crAIX mientras esta conversación era de otra
$("newBtn").onclick = () => { setup(false); if (mode === "suscripcion") return newTalk(); if (mode === "claude_app") return welcome(); return fresh().catch(e => say(e.message)); };
$("folder").onchange = async () => { $("allow").hidden = true; const f = $("folder").value; if (started) { nextFolder = f; await fresh().catch(e => say(e.message)); } header(f); refreshPending(); };
$("setupBtn").onclick = () => setup($("setup").hidden);
$("setupClose").onclick = () => setup(false);
$("who").onchange = () => store.set("craix.agente.quien", $("who").value);
$("allow").onclick = async () => { try { await person("autorizar"); $("allow").hidden = true; say(""); refreshPending(); } catch (e) { say(e.message); } };

/* ---------------------------------------------------------------- adjuntos */
let chips = [];
const isImg = n => /\.(jpe?g|png)$/i.test(n);
function drawChips() {
  $("chips").replaceChildren(...chips.map(a => {
    const c = el("div", null, "chip"), x = el("button", "✕"); x.type = "button"; x.setAttribute("aria-label", "Quitar " + a.nombre);
    x.onclick = () => { chips = chips.filter(y => y !== a); drawChips(); };
    if (a.vista) { const i = el("img"); i.src = a.vista; i.alt = ""; c.append(i); }
    const name = el("span", a.nombre); name.title = a.ruta || a.nombre; c.append(name);
    if (a.subiendo) c.append(el("small", "copiando…"));
    else if (isImg(a.nombre) && PROV[mode]) {
      const s = el("select"); s.setAttribute("aria-label", "Cómo usar " + a.nombre);
      [["imagen", "La IA la ve"], ["ruta", "Solo local (0 tokens)"]].forEach(([v, t]) => { const o = el("option", t); o.value = v; s.append(o); });
      s.value = a.modo; s.onchange = async () => { try { Object.assign(a, (await api("elegir", { carpeta: $("folder").value, ruta: a.ruta, modo: s.value }))[0]); } catch (e) { say(e.message); } drawChips(); }; c.append(s);
    } else c.append(el("small", mode === "suscripcion" ? (isImg(a.nombre) ? "Claude la ve" : "Claude puede leerlo") : "solo local"));
    c.append(x); return c;
  }));
}
async function upload(files) {
  for (const f of files) {
    const a = { nombre: f.name || `pegado_${Date.now()}.png`, subiendo: true, vista: f.type.startsWith("image/") ? URL.createObjectURL(f) : "" };
    chips.push(a); drawChips();
    try {
      const q = new URLSearchParams({ carpeta: $("folder").value, nombre: a.nombre, modo: isImg(a.nombre) ? "imagen" : "ruta" });
      const r = await fetch("/api/agent/chat/adjuntar?" + q, { method: "POST", body: f }), d = await r.json();
      if (!r.ok) throw new Error(d.detail || "No se pudo adjuntar");
      Object.assign(a, d.datos, { subiendo: false }); 
    } catch (e) { chips = chips.filter(y => y !== a); say(`${a.nombre}: ${e.message}`.replace("CARPETA_NO_AUTORIZADA: ", "")); }
    drawChips();
  }
}
/* «+»: lo que se puede agregar o pedir. Lo que tiene texto solo lo deja escrito: la persona lo completa y lo envía. */
const PLUS = [["paw", "Revisar con INGA", "Especies y detecciones dudosas", ""],
  ["pin", "Agregar ubicaciones de cámaras", "Escríbalas o suba un Excel", "Agregue estas ubicaciones de las cámaras: "],
  ["search", "Buscar una especie", "En todas sus campañas", "Muéstreme los registros de "],
  ["doc", "Hacer un informe", "PDF, Word, Excel o página web", "Haga un informe de la campaña en PDF con "]];
function plusMenu(open) {
  const m = $("plusMenu"), file = $("attach"), now = open && parent !== window && parent.craixViendo && parent.craixViendo();
  const item = ([ic, t, note, text]) => { const b = el("button"), s = el("span"); b.type = "button"; b.setAttribute("role", "menuitem"); s.append(el("b", t), el("small", note)); b.append(icon(ic), s);
    b.onclick = () => { plusMenu(false); if (!text) return directForm({}); const x = $("text"); x.value = x.value.trim() ? `${x.value.trim()} ${text}` : text; grow(); x.focus(); x.setSelectionRange(x.value.length, x.value.length); }; return b; };
  if (open) m.replaceChildren(file, ...(now ? [item(["eye", "El archivo que está viendo", now.split("/").pop(), `Sobre el archivo ${now}: `])] : []), el("hr"), ...PLUS.map(item));
  m.hidden = !open; $("plus").setAttribute("aria-expanded", String(open)); if (open) file.focus();
}
$("plus").onclick = () => plusMenu($("plusMenu").hidden);
document.addEventListener("pointerdown", e => { if (!$("plusMenu").hidden && !e.target.closest("#plusMenu, #plus")) plusMenu(false); });
window.addEventListener("blur", () => plusMenu(false));
$("plusMenu").onkeydown = e => {
  const all = [...$("plusMenu").querySelectorAll("button")], i = all.indexOf(document.activeElement), d = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (d) { e.preventDefault(); all[(i + d + all.length) % all.length].focus(); } else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); plusMenu(false); $("plus").focus(); } else if (e.key === "Tab") plusMenu(false);
};
$("form").onpointerdown = e => { if (e.target === $("form") || e.target.classList.contains("tools") || e.target.classList.contains("gap")) { e.preventDefault(); $("text").focus(); } };
$("attach").onclick = async () => {
  plusMenu(false); say("");
  try { for (const a of await api("elegir", { carpeta: $("folder").value, modo: "imagen" })) chips.push(a); drawChips(); }
  catch (e) { say(e.message.replace("CARPETA_NO_AUTORIZADA: ", "")); $("allow").hidden = !e.message.includes("CARPETA_NO_AUTORIZADA"); }
};
document.addEventListener("paste", e => { const f = [...(e.clipboardData ? e.clipboardData.files : [])]; if (f.length) { e.preventDefault(); upload(f); } });
let drags = 0;
const hasFiles = e => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
document.addEventListener("dragenter", e => { if (hasFiles(e)) { drags++; $("drop").hidden = false; } });
document.addEventListener("dragleave", e => { if (hasFiles(e) && --drags <= 0) { drags = 0; $("drop").hidden = true; } });
document.addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
document.addEventListener("drop", e => { if (hasFiles(e)) { e.preventDefault(); drags = 0; $("drop").hidden = true; upload([...e.dataTransfer.files]); } });

/* ---------------------------------------------------------------- enviar */
/* El paujil silba cuando la consulta sale y la IA empieza a pensar. Se apaga en Ajustes. */
const bird = new Audio("/static/audio/paujil.mp3"); bird.preload = "auto"; bird.volume = .6;
function sing() { if (store.get("craix.canto") === "no") return; bird.currentTime = 0; bird.play().catch(() => { /* el navegador no dejó sonar */ }); }
$("song").checked = store.get("craix.canto") !== "no";
$("song").onchange = e => { store.set("craix.canto", e.target.checked ? "si" : "no"); if (e.target.checked) sing(); else bird.pause(); };
/* Corregir un mensaje: se escribe ahí mismo y la conversación sigue desde ese punto. */
function edit(m, e, n) {
  if (log.querySelector(".me.editing")) return;
  const kept = [...m.childNodes], t = el("textarea"), acts = el("div", null, "acts"), ok = el("button", "Enviar", "ok"), no = el("button", "Cancelar");
  const later = []; for (let x = m.nextElementSibling; x; x = x.nextElementSibling) later.push(x);
  const shut = () => { m.classList.remove("editing"); m.replaceChildren(...kept); };
  ok.type = no.type = "button"; t.value = e.texto; t.setAttribute("aria-label", "Corregir el mensaje"); acts.append(no, ok);
  m.classList.add("editing"); m.replaceChildren(t);
  if (later.length) m.append(el("small", "Se borra la conversación que sigue. Lo ya registrado en la campaña se conserva."));
  m.append(acts);
  const fit = () => { t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight + 2, 240) + "px"; };
  t.oninput = fit; fit(); t.focus(); t.setSelectionRange(t.value.length, t.value.length); no.onclick = shut;
  t.onkeydown = k => { if (k.key === "Escape") { k.preventDefault(); shut(); } else if (k.key === "Enter" && !k.shiftKey && !k.isComposing) { k.preventDefault(); ok.click(); } };
  ok.onclick = async () => {
    const text = t.value.trim(); if (!text) return;
    ok.disabled = no.disabled = true; ok.textContent = "Enviando…";
    if (!$("stop").hidden) { $("stop").click(); for (let i = 0; i < 300 && !$("stop").hidden; i++) await new Promise(r => setTimeout(r, 200)); }
    if (!await send(text, n) && m.isConnected) { ok.disabled = no.disabled = false; ok.textContent = "Enviar"; }
  };
}
/* La dirección de una campaña escrita en el mensaje la abre antes de enviarlo. true: se cambió; false: no hacía falta; null: no enviar. */
async function goTo(text) {
  if (!/[a-z]:[\\/]/i.test(text)) return false;
  let r; const where = extra => api("carpeta", { texto: text, carpeta: $("folder").value, ...extra });
  try {
    r = await where();
    if (r.carpeta && !r.abierta) { if (!confirm(`¿Cambiar a la campaña «${r.nombre}»?\n${r.carpeta}\n\nCon «Cancelar» el mensaje se envía sin cambiar de campaña.`)) return false; r = await where({ abrir: true }); }
    if (r.aviso && PROV[mode]) { say(r.aviso); return null; }             // Claude Code sí puede leer otras carpetas del equipo
    if (!r.abierta) return false;
    if (chips.length && PROV[mode]) { say("Los adjuntos son de la otra campaña: quítelos y vuelva a enviar el mensaje."); return null; }
    if (mode === "suscripcion" && termAlive) { await api("terminal/cerrar"); termAlive = false; echoed(); dropAsk(); }
    nextFolder = ""; if (started) await fresh();                          // la anterior queda en el historial
  } catch (e) { say(e.message); return null; }
  $("folder").value = r.carpeta; $("allow").hidden = true; header(r.carpeta); setup(false);
  if (parent !== window) parent.postMessage({ craix: "abrir", carpeta: r.carpeta }, location.origin);
  refreshPending(); nextStep(); askZone(); pollDirect(); return true;
}
async function send(text, again) {
  if (here()) { const moved = await goTo(text); if (moved === null) return false; if (moved) again = undefined; }
  if (mode === "suscripcion") return !chips.length && await askAll(text) ? true : talk(text);
  if (!PROV[mode]) { say(mode === "claude_app" ? "Con esta opción se conversa en la app de Claude. Para escribir aquí, elija otra IA en Ajustes." : "Primero elija con qué IA quiere conversar."); if (!$("conn")) setup(true); return false; }
  if (again === undefined && !chips.length && await askAll(text)) return true;
  if (chips.some(a => a.subiendo)) { say("Espere a que termine de copiarse el adjunto."); return false; }
  say(""); busy(true);
  try {
    const r = await api("mensaje", { carpeta: $("folder").value, proveedor: PROV[mode], modelo: $("model").value || store.get("craix.chat.modelo." + PROV[mode]), texto: text,
      conversacion: started ? convId : "nueva", adjuntos: again === undefined ? chips.map(a => a.id) : [], editar: again });
    sing(); if (again === undefined) { chips = []; drawChips(); }
    if (!source || convId !== r.conversacion) listen(r.conversacion);
    if (window.histLoad) histLoad();
    return true;
  } catch (e) {
    busy(false);
    $("allow").hidden = !e.message.includes("CARPETA_NO_AUTORIZADA");
    if (!$("allow").hidden || /clave|Ollama|Inicie sesión/.test(e.message)) setup(true, $("allow").hidden ? "" : "dir");
    say(e.message.replace("CARPETA_NO_AUTORIZADA: ", ""));
    return false;
  }
}
$("form").onsubmit = async e => { e.preventDefault(); const t = $("text").value; if (!t.trim()) return;
  if (!$("stop").hidden) return say("La IA está trabajando. Su mensaje queda aquí: envíelo cuando termine o pulse «Detener».");
  if (await send(t)) { if ($("text").value === t) $("text").value = ""; grow(); } };
const grow = () => { const t = $("text"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight + 2, 180) + "px"; };
$("text").oninput = grow;
$("text").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("form").requestSubmit(); } };
$("stop").onclick = () => { $("stop").disabled = true; $("stop").textContent = "Deteniendo…"; if (mode === "suscripcion") { echoed(); setTimeout(() => { if ($("stop").disabled) busy(false); }, 3000); } api(mode === "suscripcion" ? "terminal/detener" : "detener").catch(e => say(e.message)); };
document.addEventListener("click", e => { if (e.target.nodeName === "IMG" && e.target.closest(".imgs, #log .files, #chips")) verImagen(e.target.src, e.target.lugares || [], $("folder").value); });
let stick = true;                     // al final: las imágenes que terminan de cargar no la dejan atrás
log.addEventListener("load", () => { if (stick) toEnd(); }, true);
log.onscroll = () => { stick = atEnd(); $("down").hidden = !started || atEnd() || !here(); };
$("down").onclick = toEnd;

/* ---------------------------------------------------------------- trabajos locales: su avance no consulta a la IA */
const STAGE = { espera: "Esperar lo que está en curso", ia_deteccion: "INGA revisa detecciones dudosas", aprobar_deteccion: "Aprobar detecciones", ia_especies: "INGA revisa especies", aprobar_especies: "Aprobar especies", deteccion: "Detección con MegaDetector", reanalisis: "Segunda pasada: animales omitidos", revision: "Revisión de detecciones", especies: "Identificación con SpeciesNet", revision_especies: "Verificación de especies", verificacion: "Verificación de especies", reporte: "Informe" };
const jobCards = new Map();          // trabajo -> su tarjeta: todas se siguen actualizando, aunque empiece otro
async function jobs() {
  if (document.hidden || !$("folder").value) return;
  const all = await op("get_job_status"), open = all.filter(x => !["terminado", "cancelado"].includes(x.estado)), working = x => ["en_cola", "en_curso"].includes(x.estado);
  const j = open.filter(working).pop() || open.filter(x => x.tipo === "plan" || !["pausado", "interrumpido"].includes(x.estado) || jobCards.has(x.id)).pop(), runs = j && working(j);              // uno puede esperar su revisión mientras otro procesa
  $("jobs").textContent = runs ? `${STAGE[j.etapa] || "Preparando"} · ${Math.round((j.progreso.fraccion || 0) * 100)} %` : "";
  $("jobStop").hidden = !runs || started; $("jobStop").onclick = () => jobDo("pause_processing", j.id, $("jobStop"));
  const sign = j ? j.id + j.estado + j.etapa : ""; if (jobs.sign !== undefined && jobs.sign !== sign) nextStep(); jobs.sign = sign;
  jobCards.forEach((c, id) => { if (!c.isConnected) jobCards.delete(id); });
  if (!here() || !started) return;
  if (j && !jobCards.has(j.id)) { const c = agentCard(); c.dataset.job = j.id; jobCards.set(j.id, c); add(c); }
  jobCards.forEach((c, id) => { const x = all.find(y => y.id === id); if (x) drawJob(c, x); });
}
function drawJob(jobCard, show) {
  const sign = JSON.stringify([show.estado, show.paso, show.mensaje, show.avisos, show.progreso.fraccion]); if (jobCard.sign === sign) return; jobCard.sign = sign;
  const list = el("ul", null, "steps"), acts = el("div", null, "acts"), end = atEnd(), over = show.estado === "terminado";
  (show.pasos || []).forEach((s, i) => {
    const li = stepRow(STAGE[s] || s.replaceAll("_", " ")), now = i === show.paso && !over, wait = now && show.estado.startsWith("esperando"), bad = now && ["error", "interrumpido"].includes(show.estado);
    mark(li, over || i < show.paso ? "done" : bad ? "fail" : now && show.estado === "en_curso" ? "run" : "", over || i < show.paso ? "Listo" : bad ? "Se detuvo" : wait ? (s === "espera" ? "En espera" : "Espera su revisión") : now ? (show.estado === "en_curso" ? `Procesando ${Math.round((show.progreso.fraccion || 0) * 100)} %` : ({ cancelado: "Cancelado", pausado: "En pausa", en_cola: "Por empezar" })[show.estado] || show.estado.replaceAll("_", " ")) : show.estado === "cancelado" ? "No se hizo" : "Pendiente");
    list.append(li);
  });
  const act = (t, cls, name) => { const b = el("button", t, cls); b.onclick = () => jobDo(name, show.id, b); acts.append(b); };
  if (["en_cola", "en_curso"].includes(show.estado)) act("Detener", "no", "pause_processing");
  if (show.estado === "esperando_revision") act(show.tipo === "plan" ? "Cancelar el plan" : "No seguir solo", "", "cancel_processing");
  if (["pausado", "interrumpido", "error"].includes(show.estado)) { act("Continuar", "ok", "resume_processing"); act("Descartar", "", "cancel_processing"); }
  jobCard.replaceChildren(jobCard.firstChild, el("b", show.tipo === "plan" ? "Su plan" : "Procesamiento"), list, el("div", ["error", "pausado"].includes(show.estado) || show.estado === "en_curso" && !(show.progreso || {}).fraccion ? show.mensaje : "", "muted"), ...(show.avisos || []).map(t => el("div", t, "note")), acts); if (end) toEnd();
}
async function jobDo(name, id, b) { b.disabled = true; b.textContent = name === "pause_processing" ? "Deteniendo…" : "…"; jobCards.forEach(c => { c.sign = ""; }); try { await op(name, { trabajo: id }); } catch (e) { say(e.message); } b.disabled = false; if (b.id) b.textContent = "Detener proceso"; jobs().catch(() => {}); }

/* La interfaz principal avisa qué campaña está en pantalla y si cambió el tema. */
window.addEventListener("message", e => {
  if (e.origin !== location.origin || !e.data) return;
  if (e.data.craix === "tema") document.documentElement.setAttribute("data-theme", e.data.tema === "dark" ? "dark" : "light");
  if (e.data.craix === "revisar") { deck(true); return; }
  if (e.data.craix === "ajustes") { setup(true); return; }
  if (e.data.craix === "escribir") {
    if (started && e.data.carpeta !== $("folder").value) { say("Esta conversación es de otra campaña. Pulse «Nueva conversación» y vuelva a pedir el análisis detallado."); return; }
    const t = $("text"), had = t.value.trim();
    if (!had.includes(e.data.texto)) t.value = (had ? had + "\n\n" : "") + e.data.texto;
    t.dispatchEvent(new Event("input", { bubbles: true })); t.focus(); return;
  }
  if (e.data.craix === "siguiente") { nextStep(); return; }
  if (e.data.craix === "decidido") { if (e.data.carpeta === $("folder").value) outside(); return; }
  if (e.data.craix !== "carpeta" || !e.data.carpeta || e.data.carpeta === $("folder").value) return;
  if (started) { say(`Esta conversación es de otra campaña (${base($("folder").value)}). Pulse «Nueva conversación» para usar la que tiene en pantalla.`); nextFolder = e.data.carpeta; return; }
  $("folder").value = e.data.carpeta; header(e.data.carpeta); refreshPending(); nextStep(); askZone(); pollDirect();
});
window.addEventListener("storage", e => { if (e.key === "craix.theme" && e.newValue) document.documentElement.setAttribute("data-theme", e.newValue); });
