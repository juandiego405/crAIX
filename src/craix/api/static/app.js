// crAIX - interfaz de la Etapa 1
const $ = (id) => document.getElementById(id);
const STATUS_LABELS = {
  sin_trabajo: ["Sin procesar", ""],
  en_cola: ["En cola", "load"],
  cargando_modelo: ["Cargando modelo", "load"],
  procesando: ["Procesando", "run"],
  terminado: ["Terminado", "done"],
  cancelado: ["Detenido", "cancel"],
  error: ["Error", "err"],
};

let cameras = [];
let logSeq = 0;
let pollTimer = null;
let lastRoi = null;
let lastJob = null;

// ---------------------------------------------------------------- utilidades
const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* sin almacenamiento */ } },
};
let flying = 0;                     // consultas sin terminar
async function api(path, opts = {}) { flying++; try { return await api_(path, opts); } finally { flying--; } }
async function api_(path, opts) {
  let res;
  try {
    res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } catch (e) {
    // sin respuesta: crAIX se cerró o se está reiniciando (por ejemplo, «restablecer_prueba» lo reinicia)
    if (!quitting) serverGone();
    throw new Error("crAIX está cerrado.");
  }
  const data = await res.json().catch(() => ({}));
  if (res.status === 409 && data.conflicto && opts.body) {          // otra ventana decidió lo mismo mientras esta lo mostraba
    if (await askConflict(data.conflicto)) return api(path, { ...opts, body: { ...opts.body, seen: data.conflicto.version } });
    setTimeout(() => window.dispatchEvent(new Event("craix:conflicto")));          // la lista se actualiza con lo que ya estaba
    throw new Error("Se conservó la decisión que ya estaba.");
  }
  if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
  if (DECIDES.test(path)) { clearTimeout(tellInga); tellInga = setTimeout(ingaSabe, 350); }
  return data;
}
// Lo que se decide en cualquier pantalla le llega al panel de INGA: si sugería algo sobre eso, lo quita y sigue con lo otro.
const DECIDES = /^\/api\/(species|review)\/(decision|approve-many|undo|redo|add-animals|remove-animal|restore-animal|discard-file|restore-file)$/;
let tellInga = 0;
// Espera a que esta pantalla termine de actualizarse: si no, su lista le ganaba a la sugerencia que sigue.
function ingaSabe() { if (flying) { tellInga = setTimeout(ingaSabe, 150); return; } const f = document.querySelector("#chatDock iframe"); if (f) f.contentWindow.postMessage({ craix: "decidido", carpeta: $("folderInput").value.trim() }, location.origin); }

// Cerrar sin elegir conserva lo que ya estaba.
function askConflict(c) {
  const esc = (t) => String(t ?? "").replace(/[&<>]/g, (k) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[k]));
  const d = $("conflictDlg");
  const when = (x) => [x.quien && `por <b>${esc(x.quien)}</b>`, x.cuando && esc(x.cuando.slice(0, 16))].filter(Boolean).join(" · ");
  $("conflictFile").textContent = c.archivo;
  $("conflictNow").innerHTML = c.cambios.map((x) => `<li>${x.campo ? `${esc(x.campo)}: ` : x.individuo && c.cambios.length > 1 ? `Individuo ${esc(x.individuo)}: ` : ""}<b>${esc(x.actual)}</b>${when(x) ? ` <small class="muted">${when(x)}</small>` : ""}</li>`).join("");
  $("conflictMine").textContent = c.suya;
  d.returnValue = "";
  d.showModal();
  $("conflictKeep").focus();
  return new Promise((ok) => d.addEventListener("close", () => ok(d.returnValue === "mia"), { once: true }));
}

// ---- crAIX cerrado mientras la página sigue abierta: se avisa y la página se recarga sola cuando vuelve
let goneTimer = null, quitting = false;
function serverGone() {
  if (goneTimer) return;
  let bar = $("serverGone");
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "serverGone";
    bar.className = "server-gone";
    bar.setAttribute("role", "alert");
    bar.innerHTML = `<span class="sg-spin" aria-hidden="true"></span><span><b>Esperando a crAIX…</b> Se está reiniciando (por ejemplo, al restablecer una carpeta de prueba). Esta página se actualizará sola; si en unos segundos no vuelve, ábralo con el acceso directo.</span>`;
    document.body.appendChild(bar);
  }
  bar.hidden = false;
  goneTimer = setInterval(async () => {
    try {
      const r = await fetch("/api/ping", { cache: "no-store" });
      if (r.ok) { clearInterval(goneTimer); location.reload(); }
    } catch (e) { /* sigue cerrado */ }
  }, 1500);
}

// ---- modo claro / oscuro (se recuerda; si nunca se eligió, sigue al sistema)
(function themeToggle() {
  const btn = $("themeBtn");
  const set = (t, save) => {
    document.documentElement.setAttribute("data-theme", t);
    btn.title = t === "dark" ? "Cambiar a modo claro" : "Cambiar a modo oscuro";
    if (save) { try { localStorage.setItem("craix.theme", t); } catch (e) { /* */ } }
    window.dispatchEvent(new CustomEvent("craix:theme", { detail: t }));
  };
  set(document.documentElement.getAttribute("data-theme") || "light", false);
  btn.addEventListener("click", () => set(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark", true));
})();

// ---- idioma de la pantalla (idioma.js): al elegir otro se recarga la página
(function language() {
  const sel = $("langSel"), L = window.craixIdioma;
  sel.append(...Object.entries(L.nombres).map(([k, n]) => new Option(n, k, false, k === L.codigo)));
  $("langCode").textContent = L.codigo.toUpperCase();
  sel.addEventListener("change", async () => { if (!(await L.cambiar(sel.value))) { sel.value = L.codigo; toast("No se pudo cambiar el idioma.", true); } });
})();

function toast(msg, isErr = false) {
  const t = $("toast");
  // los nombres de la pantalla van en negrita, no entre comillas
  t.replaceChildren(...T(msg).split(/«([^»]+)»/).map((x, k) => (k % 2 ? Object.assign(document.createElement("b"), { textContent: x }) : x)));
  t.className = "toast" + (isErr ? " err" : "");
  t.hidden = false;
  clearTimeout(t._h);
  t._h = setTimeout(() => (t.hidden = true), 4500);
}

function spin(btn) {
  btn.classList.remove("spin");
  void btn.offsetWidth;  // reinicia la animacion
  btn.classList.add("spin");
}

function fmtTime(s) {
  if (s === null || s === undefined) return "—";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h} h ${m} min` : m ? `${m} min ${sec} s` : `${sec} s`;
}

const isRunning = (st) => ["en_cola", "cargando_modelo", "procesando"].includes(st);

// ---------------------------------------------------------------- inicio
// ---------------------------------------------------------------- equipo y modelo
// MegaDetector se carga solo al abrir crAIX; aqui se muestra si ya esta listo.
window.craixSensibilidad = () => showEnv();     // el agente cambió la sensibilidad
async function showEnv() {
  let info;
  try { info = await api("/api/info"); }
  catch (e) { $("env").innerHTML = `<span class="warn">Sin conexión con el servidor local</span>`; setTimeout(showEnv, 3000); return; }
  if (!info.model_found) {
    $("env").innerHTML = `<span class="warn">Falta el modelo</span>`;
    $("env").title = `No se encontró MegaDetector en ${info.model_path}`;
    return;
  }
  const dev = info.gpu ? `GPU <b>${info.gpu}</b>` : "<b>CPU</b> (sin GPU: será más lento)";
  const st = info.model_state || "";
  const model = info.model_loaded && st !== "cargando"
    ? `<span class="ok">● MegaDetector listo</span>`
    : st.startsWith("error") ? `<span class="warn">MegaDetector no cargó</span>`
    : `<span class="loading"><span class="spinner"></span>Cargando MegaDetector…</span>`;
  $("env").innerHTML = `${dev}<br>${model} · umbral ${String(info.confidence_threshold).replace(".", ",")} · ${info.etiqueta || `v${info.version}`}`;
  $("env").title = "Ver el estado del sistema";
  mdSetValue(info.confidence_threshold);
  if (st === "cargando" || (!info.model_loaded && !st.startsWith("error") && st !== "sin_cargar")) setTimeout(showEnv, 1500);
  else if (st === "sin_cargar" && !info.model_loaded) setTimeout(showEnv, 3000);
}

// ---------------------------------------------------------------- estado del sistema
let sysReport = null;
async function runDiagnosis() {
  const row = (cls, mark, name, text) => {
    const li = document.createElement("li"); li.className = cls;
    [["i", mark], ["span", name], ["span", text]].forEach(([t, v]) => { const x = document.createElement(t); x.textContent = v; li.append(x); });
    return li;
  };
  $("sysRun").disabled = $("sysSave").disabled = true;
  $("sysInfo").textContent = "Revisando cada parte de crAIX en este equipo…"; $("sysList").replaceChildren();
  try {
    const r = sysReport = await api("/api/diagnostico", { method: "POST" });
    const bad = r.pruebas.filter((p) => p.estado === "error").length;
    $("sysInfo").textContent = `crAIX ${r.etiqueta} · ${bad ? `${bad} ${bad === 1 ? "parte no funciona" : "partes no funcionan"}` : "el procesamiento funciona en este equipo"}`;
    $("sysList").append(...r.pruebas.map((p) => row(p.estado, { ok: "✓", aviso: "!", error: "✕" }[p.estado], p.nombre, p.detalle)));
    if (r.internet !== null) $("sysList").append(row("", r.internet ? "✓" : "○", "Internet", (r.internet ? "conectado" : "sin conexión") + " (solo lo usan el chat con IA y las capas de mapa externas)"));
    $("sysSave").disabled = false;
  } catch (e) { $("sysInfo").textContent = "No se pudo revisar: " + e.message; }
  $("sysRun").disabled = false;
}
function openDiagnosis() { $("sysDialog").showModal(); loadOrg(); runDiagnosis(); }

// ---------------------------------------------------------------- logo de la organización
function showOrg(o) {
  const head = document.querySelector(".company-logo"), name = o.nombre || "Logo de la organización";
  for (const i of [head, $("orgPrev")]) { i.src = o.src; i.classList.toggle("plate", o.fondo); }
  head.alt = name;
  $("orgOwn").hidden = $("orgReset").hidden = !o.propio; $("orgUp").textContent = o.propio ? "Cambiar logo" : "Subir logo";
  $("orgName").value = o.propio ? o.nombre : ""; $("orgTidy").checked = o.limpio;
}
async function saveOrg(body, msg) {
  $("orgUp").disabled = true;
  try { showOrg(await api("/api/organizacion", { method: "POST", body })); if (msg) toast(msg); } catch (e) { toast(e.message, true); loadOrg(); }
  $("orgUp").disabled = false;
}
async function loadOrg() { try { showOrg(await api("/api/organizacion")); } catch (e) { /* el resto de la ventana sigue igual */ } }
// El navegador la dibuja y la pasa a PNG: así también sirve un SVG, y nunca se guarda el archivo original.
async function orgPng(file) {
  const url = URL.createObjectURL(file), img = new Image();
  try {
    img.src = url; await img.decode();
    const w = img.naturalWidth || 960, h = img.naturalHeight || 240, svg = /svg/i.test(file.type) || /\.svg$/i.test(file.name);
    const k = svg ? Math.min(1920 / w, 960 / h) : Math.min(1, 1920 / w, 960 / h), c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k));
    const g = c.getContext("2d"); g.imageSmoothingQuality = "high"; g.drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL("image/png").split(",")[1];
  } finally { URL.revokeObjectURL(url); }
}
$("orgLogo").addEventListener("click", openDiagnosis);
$("orgUp").addEventListener("click", () => $("orgFile").click());
$("orgFile").addEventListener("change", async () => {
  const f = $("orgFile").files[0]; $("orgFile").value = "";
  if (!f) return;
  let imagen; try { imagen = await orgPng(f); } catch (e) { toast("Ese archivo no es una imagen que se pueda usar. Suba un PNG, JPG, WEBP o SVG.", true); return; }
  await saveOrg({ imagen, nombre: "" }, "Logo cambiado.");
});
$("orgReset").addEventListener("click", () => { if (confirm("¿Quitar este logo y volver al original de crAIX?")) saveOrg({ quitar: true }, "Volvió el logo original."); });
for (const id of ["orgName", "orgTidy"]) $(id).addEventListener("change", () => saveOrg({ nombre: $("orgName").value, limpio: $("orgTidy").checked }));
$("env").addEventListener("click", openDiagnosis);
$("env").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openDiagnosis(); } });
$("sysRun").addEventListener("click", runDiagnosis);
$("sysClose").addEventListener("click", () => $("sysDialog").close());
$("sysSave").addEventListener("click", () => {
  const r = sysReport, a = document.createElement("a"), pk = r.compilacion.paquetes || {};
  const text = [`crAIX ${r.etiqueta}`, new Date().toLocaleString("es-CO"), `Internet: ${r.internet ? "sí" : "no"}`, "",
    ...r.pruebas.map((p) => `[${p.estado.toUpperCase()}] ${p.nombre}${p.detalle ? ": " + p.detalle : ""}`), "", ...Object.entries(pk).map(([k, v]) => `${k} ${v}`)].join("\r\n");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" })); a.download = "estado_crAIX.txt"; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
});

function renderPerformance(p) {
  $("perfBox").hidden = !(p && p.archivos);
  if ($("perfBox").hidden) return;
  const n = (v) => String(v).replace(".", ","), m = p.partes_ms, gap = m["Entre cuadros de la vista"], late = m["Del modelo al navegador"] || m["Del modelo a la vista lista"];
  const stops = (p.pausas || {}).mas_de_1000_ms || 0, share = Math.max(0, ...Object.values(p.reparto_pct || {}));
  $("perfBox").innerHTML = `<b>Rendimiento.</b> ${p.velocidad ? `Los videos se analizan a <b>${n(p.velocidad)}×</b> su duración · ` : ""}`
    + `${n(p.cuadros_por_segundo)} cuadros analizados/s`
    + (gap ? ` · vista en vivo ${n(p.vista_por_segundo)}/s, retraso ${n(Math.round(late.p95))} ms, `
      + (stops ? `<b>${stops} ${stops === 1 ? "congelamiento" : "congelamientos"}</b> de más de 1 s (el mayor, ${n((gap.maximo / 1000).toFixed(1))} s)` : "sin congelamientos") : "")
    + ` · memoria máxima ${n(p.ram_gb)} GB${p.vram_gb ? ` y ${n(p.vram_gb)} GB de la GPU` : ""}`
    + (p.ram_libre_minima_gb !== null && p.ram_libre_minima_gb < 1 ? ` · <b>al equipo le quedaron solo ${n(p.ram_libre_minima_gb)} GB libres</b>: cierre otros programas` : "")
    + (p.limita ? `. Lo que marca el ritmo: ${p.limita}${p.limita.startsWith("nada") ? "" : `, ${share} % del tiempo`}.` : ".");
}

// ---------------------------------------------------------------- abierto / cerrado
// La pestaña avisa cada 20 s que sigue abierta: sin ventana de consola, crAIX se cierra solo cuando no
// queda ninguna pestaña y no esta trabajando. Si el servidor ya no responde, se muestra un aviso claro.
let heartbeatFails = 0;
async function heartbeat() {
  try {
    const r = await fetch("/api/heartbeat", { cache: "no-store" });
    if (!r.ok) throw new Error();
    heartbeatFails = 0;
    $("closedCover").hidden = true;
  } catch (e) {
    // Cerrado con «Salir»: portada de cierre. Si no, se reinició o se cerró por fuera: aviso que se recarga solo.
    if (++heartbeatFails >= 2) { if (quitting) $("closedCover").hidden = false; else serverGone(); }
  }
}
setInterval(heartbeat, 20000);

async function quitApp() {
  if (!confirm("¿Cerrar crAIX?\n\nSe libera la GPU y la memoria. Lo que ya revisó queda guardado.")) return;
  try {
    quitting = true;
    await api("/api/shutdown", { method: "POST" });
    heartbeatFails = 2;
    $("closedCover").hidden = false;
  } catch (e) { quitting = false; toast(e.message, true); }
}

async function init() {
  try {
    // 1) Retomar al instante: ultima carpeta y la pestaña donde se quedo la persona.
    const st = await api("/api/state");
    if (st.last_data_folder) {
      $("folderInput").value = st.last_data_folder;
      scan(true);
    }
    const lastView = store.get("craix.view");
    if (["viewReview", "viewSpecies", "viewSummary"].includes(lastView)) showView(lastView, true);

    // 2) Datos del equipo (puede tardar la primera vez mientras carga PyTorch).
    showEnv();

    if (st.running) startPolling();
    else {
      const job = await api("/api/jobs/current");
      if (job.status !== "sin_trabajo") {
        renderJob(job);   // sin repetir el ultimo cuadro: la portada dice si la etapa termino («¿Continuamos?»)
        showProcessHero();
      }
    }
  } catch (e) {
    $("env").innerHTML = `<span class="warn">Sin conexión con el servidor local</span>`;
  }
}

// ---------------------------------------------------------------- carpeta y camaras
async function browse() {
  $("browseBtn").disabled = true;
  try {
    const r = await api("/api/browse", { method: "POST" });
    if (r.data_folder) {
      $("folderInput").value = r.data_folder;
      await scan();
    }
  } catch (e) {
    if (!goneTimer) toast(`${e.message || "No se pudo abrir el selector."} Puede pegar la ruta en el campo.`, true);
  } finally {
    $("browseBtn").disabled = false;
  }
}

// Otro computador edita la misma carpeta (OneDrive, servidor, NAS): se dice antes de que la persona intente decidir algo.
async function checkUse() {
  const folder = $("folderInput").value.trim(), el = $("usePill");
  let pc = null;
  if (folder) try { pc = (await api(`/api/in-use?data_folder=${encodeURIComponent(folder)}`)).equipo; } catch (e) { /* se vuelve a mirar en un minuto */ }
  if (folder !== $("folderInput").value.trim()) return;
  el.hidden = !pc;
  el.textContent = pc ? `${pc} la está editando: aquí solo puede mirar` : "";
}
setInterval(checkUse, 60000);

async function scan(silent = false) {
  const folder = $("folderInput").value.trim();
  if (!folder) return;
  try {
    const r = await api("/api/scan", { method: "POST", body: { data_folder: folder } });
    cameras = r.cameras; unread = r.ilegibles || []; if ((r.avisos || []).some((n) => !noticesTold.has(noticeKey(folder, n)))) toast("Hay avisos de esta campaña: véalos en Procesar.");
    notices = r.avisos || []; notices.forEach((n) => noticesTold.add(noticeKey(folder, n)));
    renderCameras();
    refreshSteps();
    loadCampaign(folder);
    checkUse();
  } catch (e) {
    cameras = []; unread = []; notices = [];
    renderCameras();
    campaign = null; renderCampaign();
    if (!silent) toast(e.message, true);
  }
}

// ------------------------------------------------------------ campaña de la carpeta madre
// Nace al elegir la carpeta: su nombre predeterminado es el de la carpeta (se puede editar sin renombrarla en
// disco) y acompaña al usuario en todas las etapas, hasta Analítica.
let campaign = null;
async function loadCampaign(folder) {
  try {
    campaign = await api("/api/eco/campaign", { method: "POST", body: { data_folder: folder } });
  } catch (e) { campaign = null; }
  renderCampaign();
}
function renderCampaign() {
  const c = campaign;
  $("campRow").hidden = $("campPill").hidden = !c;
  if (!c) return;
  $("campName").textContent = c.nombre;
  $("campMeta").textContent = `${c.camaras} cámara${c.camaras === 1 ? "" : "s"} detectada${c.camaras === 1 ? "" : "s"}`;
  $("campPillName").textContent = c.nombre;
  $("campPill").title = `Campaña «${c.nombre}» · carpeta ${c.nombre_carpeta} · clic para cambiar el nombre`;
  window.dispatchEvent(new CustomEvent("craix:campaign", { detail: c }));
}
function openCampaignDialog() {
  if (!campaign) return;
  $("campInput").value = campaign.nombre;
  $("campErr").hidden = true;
  $("campDlgNote").textContent = `El nombre se guarda en crAIX; la carpeta en disco sigue llamándose «${campaign.nombre_carpeta}».`;
  $("campDlg").showModal();
  $("campInput").select();
}
$("campEdit").addEventListener("click", openCampaignDialog);
$("campPill").addEventListener("click", openCampaignDialog);
$("campClose").addEventListener("click", () => $("campDlg").close());
$("campCancel").addEventListener("click", () => $("campDlg").close());
$("campForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("campInput").value.trim();
  if (!name) return;
  try {
    await api("/api/eco/entity", { method: "POST", body: { data_folder: $("folderInput").value.trim(), tipo: "proyecto",
      valores: { nombre: name }, autor: ($("reviewerInput") && $("reviewerInput").value.trim()) || "" } });
    campaign = { ...campaign, nombre: name };
    renderCampaign();
    $("campDlg").close();
    toast("Nombre de la campaña guardado.");
  } catch (err) { $("campErr").textContent = err.message; $("campErr").hidden = false; }
});
window.addEventListener("craix:campaign", (e) => { const n = $("smEcoName"); if (n) n.textContent = e.detail.nombre; });
/* Archivo abierto en la etapa actual: INGA lo ofrece en su menú «+». */
window.craixViendo = () => (currentView === "viewReview" ? rv.selected : currentView === "viewSpecies" ? window.speciesView.now() : currentView === "viewSummary" ? window.summaryView.now() : "") || "";
window.craixCampaign = { get: () => campaign, reload: () => loadCampaign($("folderInput").value.trim()), edit: openCampaignDialog };

// Lo que se ve marcado es lo que se procesa, lo haya elegido la persona o el agente. Al terminar no se vuelve a marcar el resto.
let camOff = { folder: "", names: new Set() };
function camUnpicked() {
  const folder = $("folderInput").value.trim();
  if (camOff.folder !== folder) camOff = { folder, names: new Set() };
  return camOff.names;
}
function mirrorCameras(job) {
  const running = isRunning(job.status), boxes = [...$("cameraList").querySelectorAll("input")];
  const same = (job.data_folder || "").replace(/[\\/]+$/, "").toLowerCase() === $("folderInput").value.trim().replace(/[\\/]+$/, "").toLowerCase();
  const names = running && same && job.cameras && job.cameras.length ? new Set(job.cameras.map((c) => c.name)) : null;
  if (names) {
    const off = camUnpicked();
    boxes.forEach((i) => { i.checked = names.has(i.value); if (i.checked) off.delete(i.value); else if (!i.dataset.none) off.add(i.value); });
  }
  boxes.forEach((i) => { i.disabled = running || !!i.dataset.none; if (!running && i.dataset.none) i.checked = false; });
  $("cameraList").classList.toggle("locked", running);
}

function renderCameras() {
  const list = $("cameraList");
  if (!cameras.length) {
    list.className = "camera-list empty";
    list.textContent = "No se encontraron subcarpetas de cámaras.";
    $("scanSummary").textContent = "";
    updateStartButton();
    return;
  }
  list.className = "camera-list";
  list.innerHTML = "";
  const off = camUnpicked();
  let pv = 0, pi = 0;
  for (const c of cameras) {
    const pending = c.pending_videos + c.pending_images;
    pv += c.pending_videos; pi += c.pending_images;
    const row = document.createElement("label");
    row.className = "cam-item" + (pending ? "" : " none");
    const done = c.processed_videos + c.processed_images;
    row.innerHTML = `
      <input type="checkbox" value="${c.name}" ${pending ? (off.has(c.name) ? "" : "checked") : 'disabled data-none="1"'}>
      <span class="name">${c.name}</span>
      <span class="counts">${pending ? `${c.pending_videos} vid · ${c.pending_images} img` : "sin pendientes"}${done ? ` · ${done} listos` : ""}</span>`;
    list.appendChild(row);
  }
  list.querySelectorAll("input").forEach((i) => i.addEventListener("change", () => { if (i.checked) off.delete(i.value); else off.add(i.value); updateStartButton(); }));
  if (lastJob && isRunning(lastJob.status)) mirrorCameras(lastJob);
  renderNotices();
  renderUnread();
  $("scanSummary").textContent = `${cameras.length} cámaras · ${pv} videos y ${pi} imágenes pendientes`;
  updateStartButton();
}

// Lo que crAIX resolvió solo con los registros y conviene saber (otro programa los cambió, se cortó la luz).
let notices = [];
const noticesTold = new Set(), noticeKey = (folder, n) => [folder.toLowerCase(), n.fecha, n.texto, n.archivo].join("|");
function renderNotices() {
  const box = $("noticeBox");
  box.hidden = !notices.length;
  if (!notices.length) return;
  box.innerHTML = `<b>Avisos de esta campaña</b><ul></ul><button type="button" class="btn ghost small">Entendido</button>`;
  notices.slice().reverse().forEach((n) => {
    const li = document.createElement("li");
    li.textContent = `${n.fecha.replace("T", " ").slice(0, 16)} · ${n.texto}${n.archivo ? ` Copia en ${n.archivo}.` : ""}`;
    box.querySelector("ul").appendChild(li);
  });
  box.querySelector("button").onclick = async () => {
    try { notices = (await api("/api/avisos/cerrar", { method: "POST", body: { data_folder: $("folderInput").value.trim(), vistos: notices } })).avisos; renderNotices(); }
    catch (e) { toast(e.message, true); }
  };
}

// Archivos dañados o cortados: no son «sin animales» ni pendientes. Se dicen aquí y se pueden volver a intentar.
let unread = [];
function renderUnread() {
  const box = $("unreadBox"), n = unread.length;
  box.hidden = !n;
  if (!n) return;
  const esc = (t) => String(t ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  box.innerHTML = `<details><summary><b>${n} ${n === 1 ? "archivo no se pudo leer" : "archivos no se pudieron leer"}</b></summary>
    <p>No se ${n === 1 ? "cuenta" : "cuentan"} como «sin animales». Cópielos otra vez de la tarjeta, si la tiene, y reintente.</p>
    <ul>${unread.map((u) => `<li><b>${esc(u.archivo)}</b>: ${esc(u.motivo)}</li>`).join("")}</ul></details>
    <button type="button" class="btn ghost small" id="unreadRetry">Reintentar</button>`;
  $("unreadRetry").onclick = async () => {
    try { await api("/api/ilegibles/reintentar", { method: "POST", body: { data_folder: $("folderInput").value.trim() } }); await scan(); toast("Quedaron pendientes: pulse «Iniciar detección»."); }
    catch (e) { toast(e.message, true); }
  };
}

function selectedCameras() {
  return [...$("cameraList").querySelectorAll("input:checked")].map((i) => i.value);
}

function updateStartButton() {
  const running = lastJob && isRunning(lastJob.status);
  const enabled = [...$("cameraList").querySelectorAll("input:not(:disabled)")];
  const selected = selectedCameras().length;

  // "Todas" solo aparece marcada si hay camaras con pendientes y todas estan seleccionadas.
  const all = $("checkAll");
  all.disabled = enabled.length === 0 || running;
  all.checked = enabled.length > 0 && selected === enabled.length;
  all.indeterminate = selected > 0 && selected < enabled.length;

  const btn = $("startBtn");
  btn.disabled = running || selected === 0;
  if (running) btn.textContent = "Procesando…";
  else if (!cameras.length) btn.textContent = "Seleccione una carpeta";
  else if (enabled.length === 0) btn.textContent = "Sin archivos pendientes";
  else if (selected === 0) btn.textContent = "Seleccione al menos una cámara";
  else btn.textContent = "Iniciar detección";
}

// ---------------------------------------------------------------- trabajo
async function start() {
  const body = {
    data_folder: $("folderInput").value.trim(),
    cameras: selectedCameras(),
    show_preview: $("previewToggle").checked,
  };
  try {
    logSeq = 0;
    $("logBox").innerHTML = "";
    lastRoi = null;
    $("doneBox").hidden = true;
    $("detailBtn").classList.remove("attention");
    const job = await api("/api/jobs", { method: "POST", body });
    renderJob(job);
    startPolling();
  } catch (e) {
    toast(e.message, true);
  }
}

let stopping = false;                 // el freno llega al terminar el cuadro actual o la carga del modelo
function showStopping() {
  for (const id of ["jobStop", "cancelBtn"]) { $(id).disabled = stopping; $(id).lastChild.textContent = stopping ? "Deteniendo…" : "Detener"; }
}

async function cancel() {
  if (!confirm("¿Detener el proceso? Podrá continuarlo después.")) return;
  stopping = true; showStopping();
  await api("/api/jobs/current/cancel", { method: "POST" }).catch((e) => { stopping = false; showStopping(); toast(e.message, true); });
}

function startPolling() {
  stopPolling();
  pollTimer = setInterval(poll, 600);
  connectStream();
  poll();
}

function stopPolling() {
  clearInterval(pollTimer);
  pollTimer = null;
}

// Sin cuadro que mostrar (antes de procesar o al terminar el flujo): la portada con el paujil, nunca una imagen rota.
function hideProcessHeroes() { document.querySelector("#viewProcess .progress").hidden = false; $("viewerEmpty").hidden = true; $("viewerDone").hidden = true; }
function showProcessHero() {
  const live = $("liveFrame");
  live.hidden = true;
  const st = stepState && stepState.process;
  const running = lastJob && isRunning(lastJob.status);
  // Terminada la tanda (las cámaras procesadas no tienen pendientes) ya se muestra «Detección terminada», aunque
  // queden cámaras sin tocar: la portada lo indica en su nota. Antes exigía el lote completo y no aparecía.
  const done = !!(st && (st.done || st.tanda_terminada) && !running);
  const box = $("viewerDone");
  document.querySelector("#viewProcess .progress").hidden = $("kFiles").textContent === "0/0";      // «0 %» junto a «Detección terminada» confunde
  $("viewerEmpty").hidden = done;
  box.hidden = !done;
  const badge = $("statusBadge");
  if (!lastJob || lastJob.status === "sin_trabajo") {
    badge.textContent = done ? "Al día" : "Sin procesar";
    badge.className = "badge" + (done ? " done" : "");
  }
  if (done) {
    // Etapa terminada: «¿Continuamos?» en vez de repetir la bienvenida.
    const rv2 = stepState.review || {};
    const left = st.untouched || 0;
    const key = [st.processed, st.with_animals, rv2.pending, left].join("|");
    // animación «Proceso finalizado»: solo justo después de un procesamiento que terminó (ver poll()).
    if (procAnimPending && !$("viewProcess").hidden) {
      if (window.craixCelebrate) window.craixCelebrate("proceso", procAnimPending, "viewProcess");
      procAnimPending = null;
    }
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    box.innerHTML = heroHTML({
      inner: true, done: "Detección terminada",
      title: "¿Continuamos con la revisión?",
      lead: rv2.pending
        ? `MegaDetector ya separó los archivos. Quedan <b>${fmtN(rv2.pending)}</b> por confirmar en «Revisar».`
        : "MegaDetector ya separó los archivos y la revisión está al día.",
      stats: [[fmtN(st.processed), "archivos procesados"], [fmtN(st.with_animals), "con animales"],
              [fmtN(st.cameras), st.cameras === 1 ? "cámara" : "cámaras"]],
      button: heroGo("Continuar a Revisar", "viewReview"),
      note: left ? `Hay ${left} cámara${left === 1 ? "" : "s"} sin procesar: márcala${left === 1 ? "" : "s"} a la izquierda si quiere incluirla${left === 1 ? "" : "s"}.` : "",
    });
  } else {
    const tip = $("viewerEmpty").querySelector(".hero-tip");
    if (tip && !tip.textContent.trim()) tip.innerHTML = `<b>¿Sabías que…?</b> ${tipText()}`;
  }
}

// Vista en vivo: flujo continuo (MJPEG). El servidor manda cada frame apenas el modelo lo analiza
// y el navegador lo pinta solo, sin pedirlo cuadro por cuadro.
function connectStream() {
  if (!$("previewToggle").checked || $("viewProcess").hidden) return;
  const live = $("liveFrame");
  live.onload = () => { live.hidden = false; hideProcessHeroes(); };
  live.onerror = showProcessHero;
  live.src = `/api/jobs/current/stream?t=${Date.now()}`;
  live.hidden = false;
  hideProcessHeroes();
}

let pollCount = 0;
// «Proceso finalizado» se celebra al terminar cada procesamiento que esta página vio correr (una vez por
// procesamiento): ni al dar clic en «Procesar», ni al volver a la pestaña, ni al recargar la página.
const seenRunning = new Set();
let procAnimPending = null;
async function poll() {
  try {
    const job = await api(`/api/jobs/current?log_since=${logSeq}`);
    if (isRunning(job.status) && job.job_id) seenRunning.add(job.job_id);
    else if (job.status === "terminado" && seenRunning.delete(job.job_id)) { procAnimPending = job.job_id; if (window.craixCelebrate) window.craixCelebrate.forget(); if (window.craixSigue) window.craixSigue("viewProcess", "viewReview", 3500); }
    renderJob(job);
    // Mientras procesa, la revision se mantiene al dia (cada ~3 s) sin interrumpir lo que se esta viendo.
    if (isRunning(job.status) && ++pollCount % 5 === 0) loadReview(true, { soft: true });
    if (!isRunning(job.status)) {
      stopPolling();
      loadReview(true, { soft: true });
      scan(true);
      refreshSteps();
      // Al terminar, el ultimo cuadro da paso a la portada «Detección terminada · ¿Continuamos?».
      setTimeout(() => { $("liveFrame").removeAttribute("src"); showProcessHero(); }, 1500);
    }
  } catch (e) { /* servidor ocupado: se reintenta */ }
}

function renderJob(job) {
  lastJob = job;
  renderPerformance(job.performance);
  const [label, cls] = STATUS_LABELS[job.status] || [job.status, ""];
  const badge = $("statusBadge");
  badge.textContent = isRunning(job.status) && job.title ? job.title : label;
  badge.title = job.title ? "Segunda pasada por los mismos archivos: busca animales que la primera no vio" : "";
  badge.className = "badge " + cls;
  $("currentFile").textContent = job.current_file
    ? `${job.current_camera} / ${job.current_file}`
    : job.message || "";
  $("deviceLabel").textContent = (job.device || "")
    + (isRunning(job.status) && job.inference_fps ? ` · ${String(job.inference_fps).replace(".", ",")} cuadros/s` : "");
  const lc = $("liveCount");
  const showCount = isRunning(job.status) && job.current_kind === "video" && (job.current_max_count || 0) > 0;
  lc.hidden = !showCount;
  if (showCount) lc.textContent = `🐾 ${job.current_count} en cuadro · máx. ${job.current_max_count}`;
  $("fileBar").style.width = `${Math.round((job.current_file_progress || 0) * 100)}%`;

  const t = job.totals || {};
  const total = (t.videos_total || 0) + (t.images_total || 0);
  const done = (t.videos_done || 0) + (t.images_done || 0);
  const pct = Math.round((job.progress || 0) * 100);
  $("totalBar").style.width = pct + "%";
  $("totalBar").parentElement.classList.toggle("filled", pct >= 55);
  $("totalPct").textContent = `${pct}%`;
  $("kFiles").textContent = `${done}/${total}`;
  $("kAnimals").textContent = (t.videos_animals || 0) + (t.images_animals || 0);
  $("kRois").textContent = t.rois || 0;
  $("kPeople").textContent = t.people || 0;
  $("kErrors").textContent = t.errors || 0;
  $("kErrorsCard").classList.toggle("alert", (t.errors || 0) > 0);
  $("elapsed").textContent = fmtTime(job.elapsed_s);
  $("eta").textContent = fmtTime(job.eta_s);

  // tabla por camara
  if (job.cameras && job.cameras.length) {
    $("camTable").innerHTML = job.cameras.map((c) => `
      <tr class="${c.name === job.current_camera && isRunning(job.status) ? "active" : ""}">
        <td><b>${c.name}</b></td>
        <td>${c.videos_done}/${c.videos_total}</td>
        <td>${c.images_done}/${c.images_total}</td>
        <td>${c.videos_animals + c.images_animals}</td>
        <td>${c.rois}</td>
        <td><span class="st ${c.status}">${c.status}</span></td>
      </tr>`).join("");
  }

  // logs
  if (job.logs && job.logs.length) {
    const box = $("logBox");
    const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 30;
    for (const l of job.logs) {
      const div = document.createElement("div");
      div.className = l.level;
      div.innerHTML = `<span class="t">${l.t}</span>`;
      div.appendChild(document.createTextNode(l.msg));
      box.appendChild(div);
      logSeq = Math.max(logSeq, l.seq);
    }
    while (box.childElementCount > 600) box.firstChild.remove();
    if (atBottom) box.scrollTop = box.scrollHeight;
  }

  // ultimo ROI
  if (job.last_roi && job.last_roi !== lastRoi) {
    lastRoi = job.last_roi;
    $("roiImg").src = `/api/roi?path=${encodeURIComponent(job.last_roi)}`;
    $("roiImg").hidden = false;
    $("roiEmpty").hidden = true;
    $("roiName").textContent = job.last_roi.split(/[\\/]/).pop();
  }

  // indicador visible desde cualquier pestaña
  const runningNow = isRunning(job.status);
  if (!runningNow && stopping) { stopping = false; showStopping(); }
  $("jobPill").hidden = $("jobStop").hidden = !runningNow;
  if (runningNow) {
    $("jobPillText").textContent = job.status === "cargando_modelo" ? "Cargando modelo…"
      : `${job.title || "Procesando"} ${done}/${total}${job.current_camera ? ` · ${job.current_camera}` : ""}`;
  }

  // botones
  const running = isRunning(job.status);
  $("cancelBtn").hidden = !running;
  $("browseBtn").disabled = running;
  $("scanBtn").disabled = running;
  mirrorCameras(job);
  updateStartButton();

  // cierre
  $("openFolderBtn2").hidden = !["terminado", "cancelado"].includes(job.status);
  if (["terminado", "cancelado", "error"].includes(job.status)) {
    if ($("doneBox").hidden) refreshSteps();
    if ($("doneBox").hidden) $("detailBtn").classList.add("attention");  // aviso: hay resumen nuevo
    const box = $("doneBox");
    box.hidden = false;
    box.className = "done-box" + (job.status === "cancelado" ? " cancel" : job.status === "error" ? " err" : "");
    $("doneTitle").textContent = job.status === "terminado" ? "Etapa 1 finalizada"
      : job.status === "cancelado" ? "Procesamiento detenido" : "Ocurrió un error";
    $("doneText").textContent = job.status === "error"
      ? job.message
      : `${done} archivos procesados en ${fmtTime(job.elapsed_s)} · ${(t.videos_animals || 0) + (t.images_animals || 0)} con animales · ${t.rois || 0} recortes listos para la Etapa 2.`
        + (t.errors ? ` · ${t.errors} ${t.errors === 1 ? "archivo no se pudo leer" : "archivos no se pudieron leer"} (lista en «Cámaras»).` : "");
    $("openCsvBtn").hidden = !(job.outputs && job.outputs.summary_csv);
  }
}

async function openPath(path) {
  try { await api("/api/open", { method: "POST", body: { path } }); }
  catch (e) { toast(e.message, true); }
}

// ---------------------------------------------------------------- eventos
$("browseBtn").addEventListener("click", browse);
$("scanBtn").addEventListener("click", async () => {
  spin($("scanBtn"));
  await scan();
  if (cameras.length) toast("Carpeta actualizada");
});
$("folderInput").addEventListener("keydown", (e) => { if (e.key === "Enter") scan(); });
$("folderInput").addEventListener("change", () => scan());
$("checkAll").addEventListener("change", (e) => {
  const off = camUnpicked();
  $("cameraList").querySelectorAll("input:not(:disabled)").forEach((i) => { i.checked = e.target.checked; if (i.checked) off.delete(i.value); else off.add(i.value); });
  updateStartButton();
});
$("startBtn").addEventListener("click", start);
$("cancelBtn").addEventListener("click", cancel);
$("jobStop").addEventListener("click", cancel);
$("openFolderBtn").addEventListener("click", () => lastJob && openPath(lastJob.data_folder));
$("openFolderBtn2").addEventListener("click", () => lastJob && openPath(lastJob.data_folder));
$("detailBtn").addEventListener("click", () => {
  $("detailBtn").classList.remove("attention");
  $("detailDialog").showModal();
  const box = $("logBox");
  box.scrollTop = box.scrollHeight;
});
$("detailClose").addEventListener("click", () => $("detailDialog").close());
$("jobPill").addEventListener("click", () => showView("viewProcess"));
$("detailDialog").addEventListener("click", (e) => { if (e.target === $("detailDialog")) $("detailDialog").close(); });
$("openCsvBtn").addEventListener("click", () => openTable("etapa1"));
$("previewToggle").addEventListener("change", (e) => {
  if (!e.target.checked) {
    $("liveFrame").src = "";
    showProcessHero();
  } else if (lastJob && isRunning(lastJob.status)) {
    connectStream();
  }
});



// =============================================================== pestañas
let currentView = "viewProcess";
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => showView(tab.dataset.view)));
$("quitBtn").addEventListener("click", quitApp);

// ---------------------------------------------------------------- sensibilidad de MegaDetector (ventana emergente)
const fmt2 = (v) => Number(v).toFixed(2).replace(".", ",");
let mdSaved = 0.5;
function mdSetValue(v) {
  if (v === undefined || v === null) return;
  mdSaved = Number(v);
  $("mdChipVal").textContent = fmt2(v);
  if (!$("mdConfigDlg").open) { $("mdTh").value = v; $("mdThVal").textContent = fmt2(v); }
}
$("mdCfgBtn").addEventListener("click", () => {
  const busy = !!(lastJob && isRunning(lastJob.status));
  $("mdTh").value = mdSaved; $("mdThVal").textContent = fmt2(mdSaved);
  $("mdBusy").hidden = !busy; $("mdSave").disabled = busy;
  $("mdConfigDlg").showModal();
});
$("mdTh").addEventListener("input", () => { $("mdThVal").textContent = fmt2($("mdTh").value); });
$("mdReset").addEventListener("click", () => { $("mdTh").value = 0.5; $("mdThVal").textContent = fmt2(0.5); });
$("mdCfgClose").addEventListener("click", () => $("mdConfigDlg").close());
$("mdSave").addEventListener("click", async () => {
  try {
    const r = await api("/api/settings/detector", { method: "POST", body: { confidence_threshold: parseFloat($("mdTh").value) } });
    $("mdConfigDlg").close();
    mdSetValue(r.confidence_threshold);
    toast(`Sensibilidad de MegaDetector: umbral ${fmt2(r.confidence_threshold)}`);
    showEnv();
  } catch (e) { toast(e.message, true); }
});
$("heroBrowse").addEventListener("click", () => $("browseBtn").click());

// ---------------------------------------------------------------- pasos: 1 Procesar · 2 Revisar · 3 Especies · 4 Resumen
// Cada pestaña lleva un circulo con su numero; cuando el paso esta completo para la carpeta, se vuelve ✓ verde.
const STEP_IDS = { process: "stepProcess", review: "stepReview", species: "stepSpecies", summary: "stepSummary" };
const STEP_TIPS = {
  process: ["Procesar: todos los videos y fotos ya pasaron por MegaDetector", "archivos sin procesar"],
  review: ["Revisar: todos los archivos revisados", "archivos por revisar"],
  species: ["Identificar especies: todos los recortes identificados y verificados", "recortes por identificar o verificar"],
  summary: ["Resumen: todas las especies quedaron verificadas", "pendiente de verificar especies"],
};
let stepTimer = null, stepSeq = 0;
function refreshSteps() {
  clearTimeout(stepTimer);
  stepTimer = setTimeout(async () => {
    const folder = $("folderInput").value.trim();
    if (!folder) return;
    const seq = ++stepSeq;
    let st;
    try { st = await api("/api/progress", { method: "POST", body: { data_folder: folder } }); } catch (e) { return; }
    if (seq !== stepSeq) return;
    stepState = st;
    // Carpeta sin nada procesado (por ejemplo, recién restablecida): las animaciones de cierre vuelven a mostrarse.
    if (st.process && !st.process.processed && window.craixCelebrate && window.craixCelebrate.forget) window.craixCelebrate.forget();
    Object.entries(STEP_IDS).forEach(([k, id]) => {
      const el = $(id), s = st[k] || {};
      el.classList.toggle("done", !!s.done);
      el.classList.toggle("started", !s.done && !!s.started);      // avance parcial: no es lote completo
      const tab = el.closest(".tab");
      const locked = !s.unlocked;
      tab.classList.toggle("locked", locked);
      tab.setAttribute("aria-disabled", locked ? "true" : "false");
      const rest = (st.process || {}).pending || 0;
      tab.title = locked ? `${LOCK_TIPS[k]}` : s.done ? `${STEP_TIPS[k][0]}` : s.pending ? `${s.pending} ${STEP_TIPS[k][1]}`
        : rest ? `Al día con lo procesado · quedan ${rest} archivos sin procesar` : "";
    });
    // «Continuar» aparece al terminar cada etapa
    $("nextFromProcess").hidden = !((st.process.done || st.process.tanda_terminada) && st.review.unlocked);
    $("nextFromProcessDlg").hidden = $("nextFromProcess").hidden;
    $("nextFromReview").hidden = !st.species.unlocked;
    $("nextFromSpecies").hidden = !st.summary.unlocked;
    // si la pestaña abierta quedo bloqueada (por ejemplo, se reabrio algo), vuelve a la ultima habilitada
    const key = VIEW_STEP[currentView];
    if (key && !st[key].unlocked) showView(lastUnlockedView(), true);
    // Las portadas de «etapa terminada» dependen de este estado.
    if ($("liveFrame").hidden && !(lastJob && isRunning(lastJob.status))) showProcessHero();
    if (!rv.selected && rv.items.length) renderReviewHero();
  }, 250);
}
let stepState = null;
const VIEW_STEP = { viewProcess: "process", viewReview: "review", viewSpecies: "species", viewSummary: "summary" };
const LOCK_TIPS = {
  process: "",
  review: "Se habilita cuando haya archivos procesados.",
  species: "Se habilita al terminar la revisión; después queda abierta.",
  summary: "Se habilita cuando haya especies verificadas; después queda abierta.",
};
function lastUnlockedView() {
  const order = ["viewProcess", "viewReview", "viewSpecies", "viewSummary"];
  let last = "viewProcess";
  order.forEach((v) => { if (stepState && stepState[VIEW_STEP[v]].unlocked) last = v; });
  return last;
}
window.refreshSteps = refreshSteps;

// =============================================================== portadas (paujil desvanecido + dato curioso)
const uiIcon = (n) => `<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
// Camara, fecha y hora del archivo en una linea de texto en la cabecera del visor (Revisar, Especies, Resumen).
const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const MC_ICONS = {
  cam: '<svg viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></g></svg>',
  date: '<svg viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><rect x="4" y="5.5" width="16" height="14.5" rx="2"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/></g></svg>',
  time: '<svg viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></g></svg>',
};
function metaChips(camera, ts) {
  const e = (x) => String(x).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const out = [];
  if (camera) out.push(`<span class="mc cam" title="Cámara">${MC_ICONS.cam}${e(camera)}</span>`);
  if (ts) {
    const d = new Date(String(ts).replace(" ", "T"));
    if (!isNaN(d)) {
      out.push(`<span class="mc date" title="Fecha de captura">${MC_ICONS.date}${d.getDate()} ${MESES[d.getMonth()]} ${d.getFullYear()}</span>`);
      out.push(`<span class="mc time" title="Hora de captura">${MC_ICONS.time}${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}</span>`);
    } else out.push(`<span class="mc date">${e(ts)}</span>`);
  }
  return out.join("");
}
window.metaChips = metaChips;

// Los ~100 datos curiosos estan en tips.js (bolsa barajada: no se repiten hasta mostrarlos todos).
const tipText = () => (window.nextTip ? window.nextTip() : "");
const ICON_CHECK = `<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M5 12.5l4.2 4.2L19 7" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const fmtN = (n) => Number(n || 0).toLocaleString("es-CO");

// Portada con el paujil desvanecido. `done`: etapa terminada («¿Continuamos?»), con cifras y botones.
// Los botones llevan data-go="<vista>" (cambia de etapa) o data-act="<accion>" (la atiende cada pantalla).
function heroHTML({ title, lead, steps, button, note, done, stats, inner }) {
  const body = `<img src="/static/craix_ave.png" alt="" class="hero-bird">
    <div class="hero-txt">
      ${done ? `<span class="hero-done">${ICON_CHECK}${typeof done === "string" ? done : "Etapa completa"}</span>` : ""}
      <h2>${title}</h2>
      <p class="hero-lead">${lead}</p>
      ${stats && stats.length ? `<div class="hero-stats">${stats.map(([n, l]) => `<div><b>${n}</b><span>${l}</span></div>`).join("")}</div>` : ""}
      ${steps && steps.length ? `<ol class="hero-steps">${steps.map((st, i) => `<li><span>${i + 1}</span><div><b>${st[0]}</b></div></li>`).join("")}</ol>` : ""}
      ${button ? `<div class="hero-actions">${button}</div>` : ""}
      <p class="hero-tip"><b>¿Sabías que…?</b> ${tipText()}</p>
      ${note ? `<p class="hero-note">${note}</p>` : ""}
    </div>`;
  return inner ? body : `<div class="viewer-empty hero-empty${done ? " is-done" : ""}">${body}</div>`;
}
const heroGo = (label, view) => `<button type="button" class="btn approve hero-btn" data-go="${view}">${label}</button>`;
const heroAct = (label, act, primary = false) =>
  `<button type="button" class="btn ${primary ? "approve hero-btn" : "outline hero-btn2"}" data-act="${act}">${label}</button>`;
window.heroGo = heroGo; window.heroAct = heroAct; window.fmtN = fmtN;
document.addEventListener("click", (e) => {
  // Solo los botones que llevan a una pantalla (viewProcess, viewReview…). Analítica usa data-go para sus
  // propias páginas y las maneja ecology.js; si llegaran aquí, ocultarían todas las vistas (pantalla en blanco).
  const b = e.target.closest("[data-go]");
  if (b && /^view[A-Z]/.test(b.dataset.go) && $(b.dataset.go)) { e.preventDefault(); showView(b.dataset.go); }
});
window.heroHTML = heroHTML;

// ---- recuadros de MegaDetector sobre el video o la foto de Revisar (overlay.js)
const rvOv = { id: null, tracks: null, focus: null, stop: null, mediaTime: null };
function startReviewOverlay(item, media) {
  if (rvOv.stop) { rvOv.stop(); rvOv.stop = null; }
  Object.assign(rvOv, { id: item.id, tracks: null, focus: null, mediaTime: null });
  if (!media || item.category !== "con_animales") return;
  if (media.tagName === "VIDEO") rvOv.stop = window.CraixBoxes.loop(media, (mt) => { rvOv.mediaTime = mt; drawReviewOverlay(); });
  else media.addEventListener("load", drawReviewOverlay, { once: true });
  const folder = reviewFolder();
  api(`/api/review/tracks?data_folder=${encodeURIComponent(folder)}&id=${encodeURIComponent(item.id)}`)
    .then((t) => { if (rvOv.id === item.id) { rvOv.tracks = t; drawReviewOverlay(); } })
    .catch(() => {});
}
function drawReviewOverlay() {
  const box = $("rvMedia");
  const cv = box.querySelector("canvas.rv-ov"), media = box.querySelector("video, img");
  if (!cv) return;
  const CB = window.CraixBoxes;
  const t = rvOv.tracks;
  const adding = crop.active && crop.mode === "agregar";
  if (!media || !t || rvOv.id !== rv.selected || (crop.active && !adding)) { CB.paint(cv, box, null, []); return; }
  const isVideo = media.tagName === "VIDEO";
  const fps = t.fps || 20;
  const fr = isVideo ? CB.frameOf(media, fps, rvOv.mediaTime) : 0;
  const many = t.animals.length > 1;
  const entries = t.animals.map((a) => {
    const sel = !adding && rvOv.focus === a.id, dim = adding || (rvOv.focus !== null && !sel);
    return { b: isVideo ? CB.at(a, fr, fps, t.max_gap_frames) : a.bbox, col: CB.color(a.id), sel, dim,
      small: dim, text: many || sel || adding ? `a${a.id}` : "Animal" };
  });
  CB.paint(cv, box, media, entries, { boxes: $("rvShowBoxes").checked, labels: $("rvShowLabels").checked });
}
new ResizeObserver(() => drawReviewOverlay()).observe($("rvMedia"));
["rvShowBoxes", "rvShowLabels"].forEach((id) => {
  const k = id === "rvShowBoxes" ? "boxes" : "labels";
  $(id).checked = window.CraixBoxes.pref.get(k);
  $(id).addEventListener("change", (e) => { window.CraixBoxes.pref.set(k, e.target.checked); drawReviewOverlay(); e.target.blur(); });
});

// Revisar sin archivo seleccionado: bienvenida, «nada en este filtro» o «revisión completa, ¿continuamos?».
function renderReviewHero(force = false) {
  const media = $("rvMedia");
  const all = rv.items, pend = all.filter((i) => i.status === "pendiente").length;
  const running = lastJob && isRunning(lastJob.status);
  let variant = "welcome";
  if (all.length && !pend) variant = "done";
  else if (all.length && pend && !rv.filtered.length) variant = "filter";
  const ap = all.filter((i) => i.status === "aprobado").length, co = all.filter((i) => i.status === "corregido").length;
  const key = [variant, all.length, pend, ap, co, rv.cat, running ? 1 : 0].join("|");
  if (variant === "done" && window.craixCelebrate) window.craixCelebrate("revision", "", "viewReview");
  if (!force && media.dataset.key === key && media.querySelector(".hero-empty")) return;
  media.dataset.key = key;
  if (variant === "done") {
    const withA = all.filter((i) => i.category === "con_animales").length;
    media.innerHTML = heroHTML({
      done: "Revisión completa",
      title: "¿Continuamos con la identificación de especies?",
      lead: `Usted confirmó los <b>${fmtN(all.length)}</b> archivos que separó MegaDetector.`
        + (running ? " El procesamiento sigue: si llegan archivos nuevos aparecerán en la lista." : ""),
      stats: [[fmtN(withA), "con animales"], [fmtN(ap), ap === 1 ? "aprobado" : "aprobados"], [fmtN(co), co === 1 ? "corregido" : "corregidos"]],
      // el boton siempre esta: la revision completa es justo lo que habilita la etapa siguiente
      button: heroGo("Continuar a Identificar especies", "viewSpecies") + heroAct("Ver trazabilidad", "rv-log"),
    });
  } else if (variant === "filter") {
    const scope = rv.cat === "sin_animales" ? "«Sin animales»" : rv.cat === "con_animales" ? "«Con animales»" : "este filtro";
    media.innerHTML = heroHTML({
      done: "Al día en " + scope.replace(/[«»]/g, ""),
      title: "Nada pendiente aquí",
      lead: `Quedan <b>${fmtN(pend)}</b> archivo${pend === 1 ? "" : "s"} por revisar con otros filtros.`,
      button: heroAct(`Ver los ${fmtN(pend)} pendientes`, "rv-pend", true),
    });
  } else {
    media.innerHTML = heroHTML({
      title: "Revisión humana",
      lead: "Confirme lo que separó MegaDetector antes de identificar las especies.",
      steps: [["Elija un archivo de la lista", "O recórralos con las flechas del teclado."],
              ["Aprueba o corrige", "<b>A</b> aprueba; <b>M</b> lo pasa a con o sin animales."],
              ["Confirma el conteo", "Cuántos individuos se ven a la vez en el video."]],
    });
  }
}
$("rvMedia").addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  if (b.dataset.act === "rv-log") traceView.abrir({ fase: "deteccion" });
  if (b.dataset.act === "rv-pend") {
    $("statusFilter").value = "pendiente"; $("cameraFilter").value = "";
    setReviewCat("todos");
  }
});

function showView(view, force = false) {
  const key = VIEW_STEP[view];
  if (!force && stepState && key && !stepState[key].unlocked) {
    toast(`${LOCK_TIPS[key]}`, true);
    return;
  }
  // Al pasar de Procesar a Revisar se abre directo en «Con animales», que es lo que hay que confirmar.
  if (view === "viewReview" && currentView === "viewProcess") setReviewCat("con_animales", false);
  if (view !== currentView) window.scrollTo(0, 0);        // en ventanas pequeñas la página se desplaza: cada pestaña empieza arriba
  currentView = view;
  store.set("craix.view", view);
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === view));
  $("viewProcess").hidden = view !== "viewProcess";
  $("viewReview").hidden = view !== "viewReview";
  $("viewSpecies").hidden = view !== "viewSpecies";
  $("viewSummary").hidden = view !== "viewSummary";
  $("viewEco").hidden = view !== "viewEco";
  $("viewTrace").hidden = view !== "viewTrace";
  if (view !== "viewSummary" && window.summaryView) window.summaryView.pause();
  $("stagePill").textContent = { viewProcess: "Etapa 1 · Detección y separación", viewReview: "Etapa 2 · Revisión humana",
    viewSpecies: "Etapa 3 · Identificación de especies", viewSummary: "Etapa 4 · Resumen", viewEco: "Analítica", viewTrace: "Trazabilidad" }[view] || "";
  if (view === "viewTrace") {
    $("liveFrame").removeAttribute("src");
    pauseReviewVideo();
    window.traceView.open();
  } else if (view === "viewEco") {
    $("liveFrame").removeAttribute("src");
    pauseReviewVideo();
    if (window.ecoView) window.ecoView.open();
  } else if (view === "viewSummary") {
    $("liveFrame").removeAttribute("src");
    pauseReviewVideo();
    if (window.summaryView) window.summaryView.open();
  } else if (view === "viewSpecies") {
    $("liveFrame").removeAttribute("src");
    pauseReviewVideo();
    if (window.speciesView) window.speciesView.open();
  } else if (view === "viewReview") {
    $("liveFrame").removeAttribute("src");          // corta el flujo en vivo mientras se revisa
    loadReview();
  } else {
    pauseReviewVideo();
    if (lastJob && isRunning(lastJob.status)) connectStream();
    else if (!$("liveFrame").getAttribute("src")) showProcessHero();
  }
}

// Al volver a la ventana (por ejemplo, despues de copiar videos nuevos) se actualiza solo.
let lastAutoRefresh = 0;
function autoRefresh() {
  if (document.hidden || Date.now() - lastAutoRefresh < 2000) return;
  lastAutoRefresh = Date.now();
  if (lastJob && isRunning(lastJob.status)) return;
  refreshSteps();
  if (currentView === "viewProcess") scan(true);
  else if (currentView === "viewSpecies") { if (window.speciesView) window.speciesView.refresh(); }
  else if (currentView === "viewSummary") { if (window.summaryView) window.summaryView.refresh(); }
  else loadReview(true);
}
window.addEventListener("focus", autoRefresh);
window.addEventListener("craix:conflicto", () => {
  if (currentView === "viewSpecies") window.speciesView.refresh();
  else if (currentView === "viewSummary") { window.summaryView.refresh(); window.craixComp.load(); }
  else if (currentView === "viewReview") loadReview(true);
  else if (window.ecoView) window.ecoView.changed();
});
document.addEventListener("visibilitychange", autoRefresh);

// =============================================================== revision humana
const rv = { items: [], filtered: [], selected: null, cat: "con_animales", busy: false, logPath: null, rate: 1 };
const RATES = [1, 1.5, 2, 3, 4];
try { rv.rate = parseFloat(localStorage.getItem("craix.rate")) || 1; } catch (e) { /* sin almacenamiento */ }
if (!RATES.includes(rv.rate)) rv.rate = 1;

function setRate(rate) {
  rv.rate = rate;
  try { localStorage.setItem("craix.rate", String(rate)); } catch (e) { /* sin almacenamiento */ }
  const v = $("rvMedia").querySelector("video");
  if (v) { v.defaultPlaybackRate = rate; v.playbackRate = rate; }
  document.querySelectorAll("#speedCtl button").forEach((b) => b.classList.toggle("on", parseFloat(b.dataset.r) === rate));
}

function bumpRate(dir) {
  const i = RATES.indexOf(rv.rate);
  setRate(RATES[Math.max(0, Math.min(RATES.length - 1, i + dir))]);
  toast(`Velocidad ${String(rv.rate).replace(".", ",")}×`);
}
const CAT_LABEL = { con_animales: "Con animales", sin_animales: "Sin animales" };
const STATUS_LABEL = { pendiente: "pendiente", aprobado: "aprobado", corregido: "corregido" };

$("reviewerInput").value = (() => { try { return localStorage.getItem("craix.reviewer") || ""; } catch (e) { return ""; } })();
$("reviewerInput").addEventListener("input", (e) => {
  e.target.classList.remove("need");
  try { localStorage.setItem("craix.reviewer", e.target.value.trim()); } catch (err) { /* sin almacenamiento */ }
});

function reviewFolder() { return $("folderInput").value.trim(); }

async function loadReview(keepSelection = true, { soft = false, preferId = null, scroll = "nearest" } = {}) {
  const folder = reviewFolder();
  const parts = folder.split(/[\\/]/).filter(Boolean);
  $("rvFolder").textContent = folder ? (parts.length > 2 ? "…\\" + parts.slice(-2).join("\\") : folder) : "—";
  $("rvFolder").title = folder;
  if (!folder) return;
  try {
    const data = await api("/api/review/items", { method: "POST", body: { data_folder: folder } });
    rv.items = data.items;
    rv.busy = data.busy;
    // ¿Esta carga cerró la revisión? (había pendientes y ya no queda ninguno). Entonces se deja de mostrar el
    // último archivo y aparece la portada «Revisión completa», precedida por la animación «Proceso revisado».
    const pendNow = rv.items.filter((i) => i.status === "pendiente").length;
    if (pendNow && window.craixCelebrate) window.craixCelebrate.pending("revision");
    const justDone = rv.pendFolder === folder && rv.pendPrev > 0 && pendNow === 0 && rv.items.length > 0;
    rv.pendPrev = pendNow; rv.pendFolder = folder;
    if (justDone) { rv.selected = null; store.set(`craix.sel:${folder}`, ""); }
    rv.logPath = data.review_log;
    $("openLogBtn").hidden = !rv.logPath;
    renderReviewSummary(data.summary);
    fillCameraFilter();
    refreshSteps();
    refreshUndo();
    if (soft && currentView !== "viewReview") return;  // solo se actualizo el contador
    // Si llegaron archivos nuevos (por ejemplo, de camaras procesadas despues) y los filtros actuales no
    // los muestran, se ajustan los filtros para no dar la impresion de que todo esta revisado.
    if (!soft) revealNewPending();
    // Al volver a abrir crAIX se retoma el ultimo archivo revisado en esta carpeta.
    const resume = preferId || rv.selected || store.get(`craix.sel:${folder}`);
    applyReviewFilters(keepSelection && !justDone ? resume : null, soft, scroll);
    if (justDone && rv.selected) selectItem(null);
    if (justDone && window.craixSigue) window.craixSigue("viewReview", "viewSpecies", 4000);
    if (window.craixRepaso) window.craixRepaso.check("deteccion", rv.items);
  } catch (e) {
    if (soft) return;
    rv.items = [];
    applyReviewFilters(null);
    toast(e.message, true);
  }
}

function revealNewPending() {
  if ($("statusFilter").value !== "pendiente") return;
  const pend = rv.items.filter((i) => i.status === "pendiente");
  if (!pend.length) return;
  const cam = $("cameraFilter").value;
  const visible = pend.filter((i) => (rv.cat === "todos" || i.category === rv.cat) && (!cam || i.camera === cam));
  if (visible.length) return;
  const withA = pend.filter((i) => i.category === "con_animales").length;
  const withoutA = pend.filter((i) => i.category === "sin_animales").length;
  $("cameraFilter").value = "";
  // Terminados los «con animales», sigue con los «sin animales» (no con «Todos»).
  const next = withA ? "con_animales" : withoutA ? "sin_animales" : "todos";
  const finishedWith = rv.cat === "con_animales" && next === "sin_animales";
  setReviewCat(next, false);
  const n = next === "con_animales" ? withA : next === "sin_animales" ? withoutA : pend.length;
  const cams = [...new Set(pend.map((i) => i.camera))];
  toast(finishedWith
    ? `Listos los «con animales». Siguen ${n} archivo${n === 1 ? "" : "s"} «sin animales».`
    : `Hay ${n} archivo${n === 1 ? "" : "s"} por revisar en «${CAT_LABEL[next] || "Todos"}» (${cams.join(", ")}).`);
}

function renderReviewSummary(sm) {
  const done = sm.aprobado + sm.corregido;
  // Cuando ya no queda nada pendiente: aviso con accesos directos a la carpeta y a la trazabilidad.
  $("rvComplete").hidden = !(sm.total > 0 && sm.pendiente === 0);
  $("rvCompleteText").textContent = ` ${sm.total} archivos · ${sm.aprobado} aprobados · ${sm.corregido} corregidos`;
  $("bulkBtn").hidden = sm.total > 0 && sm.pendiente === 0;
  $("rvDone").textContent = done;
  $("rvTotal").textContent = sm.total;
  $("rvBreak").textContent = sm.total ? `· ${sm.aprobado} aprobados · ${sm.corregido} corregidos` : "";
  $("rvBar").style.width = sm.total ? `${(done / sm.total) * 100}%` : "0";
  const badge = $("reviewCount");
  badge.hidden = !sm.pendiente;
  badge.textContent = sm.pendiente;
}

function fillCameraFilter() {
  const sel = $("cameraFilter");
  const current = sel.value;
  const cams = [...new Set(rv.items.map((i) => i.camera))];
  sel.innerHTML = `<option value="">Cámaras</option>` + cams.map((c) => `<option>${c}</option>`).join("");
  if (cams.includes(current)) sel.value = current;
}

function applyReviewFilters(preferId = null, soft = false, scroll = "nearest") {
  const status = $("statusFilter").value;
  const cam = $("cameraFilter").value;
  rv.filtered = rv.items.filter((i) =>
    (rv.cat === "todos" || i.category === rv.cat) &&
    (status === "todos" || i.status === status) &&
    (!cam || i.camera === cam));
  const before = new Set(rv.shownIds || []);
  $("rvListHead").textContent = `${{ todos: "Archivos", con_animales: "Archivos con animales", sin_animales: "Archivos sin animales" }[rv.cat] || "Archivos"} · ${rv.filtered.length}`;
  renderReviewList();
  rv.shownIds = rv.filtered.map((i) => i.id);
  const keep = rv.filtered.find((i) => i.id === preferId);
  if (soft) {
    // Refresco automatico: resalta lo nuevo y NO recarga el video que se esta revisando.
    $("rvList").querySelectorAll("li[data-id]").forEach((li) => {
      if (before.size && !before.has(decodeURIComponent(li.dataset.id))) li.classList.add("new");
    });
    if (keep || (rv.selected && rv.items.some((i) => i.id === rv.selected))) return;
  }
  selectItem(keep ? keep.id : (rv.filtered[0] && rv.filtered[0].id), keep ? scroll : "nearest");
}

function pendingInView() {
  const cam = $("cameraFilter").value;
  return rv.items.filter((i) => i.status === "pendiente" &&
    (rv.cat === "todos" || i.category === rv.cat) && (!cam || i.camera === cam));
}

function updateBulkButton() {
  const n = pendingInView().length;
  const btn = $("bulkBtn");
  btn.disabled = n === 0;
  const scope = [rv.cat !== "todos" ? CAT_LABEL[rv.cat].toLowerCase() : "", $("cameraFilter").value].filter(Boolean).join(" · ");
  $("bulkText").textContent = n ? `Aprobar ${n} pendiente${n === 1 ? "" : "s"}${scope ? ` (${scope})` : ""}` : "No hay pendientes";
}

function renderReviewList() {
  updateBulkButton();
  setTimeout(updateNav, 0);
  const list = $("rvList");
  if (!rv.filtered.length) {
    list.innerHTML = `<li class="rv-empty">${rv.items.length ? "No hay archivos con estos filtros." : "No hay archivos procesados en esta carpeta."}</li>`;
    return;
  }
  list.innerHTML = rv.filtered.map((i) => `
    <li data-id="${encodeURIComponent(i.id)}" class="${rv.selected === i.id ? "sel" : ""}">
      <span class="k">${i.kind === "video" ? "▶" : "▣"}</span>
      <span class="n">${i.name}<small>${i.camera}${i.persona ? ' · <b class="rv-person">persona</b>' : ""}</small></span>
      <span class="dot-st ${i.status}" title="${STATUS_LABEL[i.status]}"></span>
    </li>`).join("");
  list.querySelectorAll("li[data-id]").forEach((li) =>
    li.addEventListener("click", () => selectItem(decodeURIComponent(li.dataset.id), "none")));
}

$("rvDownload").addEventListener("click", () => {
  const item = rv.items.find((i) => i.id === rv.selected);
  if (!item) return;
  const marks = item.category === "con_animales";       // sin animales: el original
  window.CraixBoxes.download(reviewFolder(), item.id, marks && $("rvShowBoxes").checked, marks && $("rvShowLabels").checked, toast);
});

function fileUrl(id) {
  return `/api/review/file?data_folder=${encodeURIComponent(reviewFolder())}&id=${encodeURIComponent(id)}`;
}

function pauseReviewVideo() {
  const v = $("rvMedia").querySelector("video");
  if (v) v.pause();
}

// Mantiene la fila dentro de la lista con "margin" filas de holgura arriba y abajo (desplazamiento suave).
function keepInView(li, margin) {
  const list = $("rvList");
  const lr = list.getBoundingClientRect();
  const r = li.getBoundingClientRect();
  const m = Math.min(margin * r.height, (lr.height - r.height) / 2);
  let dy = 0;
  if (r.top < lr.top + m) dy = r.top - lr.top - m;
  else if (r.bottom > lr.bottom - m) dy = r.bottom - lr.bottom + m;
  dy /= list.currentCSSZoom || 1;
  if (dy) list.scrollBy({ top: dy, behavior: Math.abs(dy) > lr.height ? "auto" : "smooth" });
}

function selectItem(id, scroll = "nearest") {
  if (crop.active) exitCropMode();
  if (id) store.set(`craix.sel:${reviewFolder()}`, id);   // para retomar aqui la proxima vez
  const item = rv.items.find((i) => i.id === id);
  rv.selected = item ? item.id : null;
  $("rvList").querySelectorAll("li[data-id]").forEach((li) =>
    li.classList.toggle("sel", decodeURIComponent(li.dataset.id) === rv.selected));
  // Al hacer clic la lista no se mueve; con ↑/↓ (o tras aprobar/mover) acompaña al archivo seleccionado.
  const selLi = $("rvList").querySelector("li.sel");
  if (selLi && scroll !== "none") keepInView(selLi, scroll === "follow" ? 2 : 0);

  const media = $("rvMedia");
  $("approveBtn").disabled = $("moveBtn").disabled = !item;
  if (!item) {
    renderReviewHero(true);
    $("rvPath").textContent = ""; $("rvMore").innerHTML = ""; $("rvGoFrame").hidden = true; $("rvCropSize").textContent = "";
    $("rvName").textContent = "Ningún archivo seleccionado";
    $("rvCamera").innerHTML = ""; $("rvCategory").textContent = "—"; $("rvCategory").className = "chip";
    $("rvStatus").hidden = true; $("rvMeta").innerHTML = ""; $("rvHint").textContent = ""; $("rvLast").textContent = "";
    $("rvRoi").hidden = true; $("rvRoiEmpty").hidden = false;
    $("countRow").hidden = true; $("rvStrip").hidden = true;
    updateNav();
    return;
  }

  $("rvName").textContent = item.name;
  $("rvCamera").innerHTML = metaChips(item.camera, item.timestamp);
  $("rvCategory").textContent = `Modelo: ${item.persona ? "Solo personas" : CAT_LABEL[item.category]}`;
  $("rvCategory").className = `chip ${item.category}`;
  const st = $("rvStatus");
  st.hidden = false; st.textContent = STATUS_LABEL[item.status]; st.className = `st ${item.status === "pendiente" ? "pendiente" : item.status}`;

  media.innerHTML = (item.kind === "video"
    ? `<video src="${fileUrl(item.id)}" controls autoplay muted playsinline></video>`
    : `<img src="${fileUrl(item.id)}" alt="">`) + `<canvas class="rv-ov"></canvas>`;
  const vid = media.querySelector("video");
  startReviewOverlay(item, media.querySelector("video, img"));
  if (vid) {
    vid.defaultPlaybackRate = rv.rate;   // cada video nuevo arranca con la velocidad elegida
    vid.playbackRate = rv.rate;
    vid.addEventListener("loadedmetadata", () => { vid.playbackRate = rv.rate; });
    vid.addEventListener("timeupdate", updateHint);
  }
  $("speedCtl").hidden = item.kind !== "video";
  $("rvOvToggles").hidden = item.category !== "con_animales";
  $("rvDownload").hidden = false;

  const kv = (k, v) => `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
  const meta = [];
  meta.push(kv("Confianza MegaDetector", item.confidence !== null && item.confidence !== undefined
    ? `${(item.confidence * 100).toFixed(1).replace(".", ",")} %` : "—"));
  const hasFrame = item.frame_number !== null && item.frame_number !== undefined && item.kind === "video";
  meta.push(kv(item.roi_source === "revision_humana" ? "Cuadro elegido" : "Mejor cuadro",
    hasFrame ? `<a href="#" class="go-frame" title="Ir a este cuadro">#${item.frame_number}</a>` : "—"));
  meta.push(kv("Captura", item.timestamp ? item.timestamp.replace("T", " ") : "—"));
  meta.push(kv("Conteo automático", item.category === "con_animales" && item.count_model
    ? `${item.count_model} ${item.count_model === 1 ? "simultáneo" : "simultáneos"}` : "—"));
  $("rvMeta").innerHTML = meta.join("");
  $("rvMeta").querySelectorAll(".go-frame").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); goBestFrame(); }));
  $("rvPath").textContent = item.id;
  $("rvMore").innerHTML = [
    `Tipo: <b>${item.kind === "video" ? "video" : "foto"}</b>`,
    item.roi_source === "revision_humana" ? "Recorte elegido por <b>una persona</b>" : "Recorte elegido por <b>MegaDetector</b>",
    (item.animals || []).length ? `Recortes: <b>${item.animals.length}</b>` : "",
  ].filter(Boolean).map((x) => `<span>${x}</span>`).join("");
  $("rvGoFrame").hidden = !hasFrame;
  $("rvCropSize").textContent = hasFrame ? `${item.roi_source === "revision_humana" ? "Cuadro elegido" : "Mejor cuadro"} · #${item.frame_number}` : "";

  renderAnimals(item);
  if (item.roi) {
    $("rvRoi").src = fileUrl(item.roi);
    $("rvRoi").hidden = false; $("rvRoiEmpty").hidden = true;
  } else {
    $("rvRoi").hidden = true; $("rvRoiEmpty").hidden = false;
    $("rvRoiEmpty").textContent = item.category === "con_animales" ? "Sin recorte" : "No aplica (sin animales)";
  }

  updateNav();
  $("reopenBtn").hidden = item.status === "pendiente";
  $("moveBtn").innerHTML = item.category === "con_animales"
    ? `${uiIcon("swap")}Pasar a sin animales <kbd>M</kbd>` : `${uiIcon("swap")}Pasar a con animales <kbd>M</kbd>`;
  $("rvLast").textContent = item.status === "pendiente"
    ? (item.last_decision === "reabierto" ? `Reabierto por ${item.reviewer} el ${item.reviewed_at}. Pendiente de revisar.` : "Sin revisar.")
    : `Última decisión: ${item.status} por ${item.reviewer} el ${item.reviewed_at}${item.comment ? ` · «${item.comment}»` : ""}. `
      + "Puede cambiarla con Aprobar, Mover o Reabrir.";
  $("commentInput").value = "";
  updateHint();
}

// cuadro n (1, 2, ...) -> segundo; el visor cuenta los cuadros desde 1 (overlay.frameOf)
function seekFrame(v, frame, fps) { v.pause(); v.currentTime = Math.max(0, (frame - 1) / (fps || 20) + 0.001); }
function goBestFrame() {
  const item = rv.items.find((i) => i.id === rv.selected);
  const v = $("rvMedia").querySelector("video");
  if (!item || !v || !item.frame_number) return;
  seekFrame(v, item.frame_number, item.fps);
}
// «Ir a este cuadro» del recorte que se está viendo: a1, a2... cada uno tiene su propio cuadro
function goSelectedFrame() {
  const item = rv.items.find((i) => i.id === rv.selected);
  const v = $("rvMedia").querySelector("video");
  if (!item || !v) return;
  const a = (item.animals || []).find((x) => x.id === rv.selAnimal);
  if (a && a.frame_number) {
    seekFrame(v, a.frame_number, item.fps);
    rvOv.focus = a.id;
    $("rvStrip").querySelectorAll("button").forEach((x) => x.classList.toggle("focus", +x.dataset.id === a.id));
    drawReviewOverlay();
  } else goBestFrame();
}
$("rvGoFrame").addEventListener("click", goSelectedFrame);
$("rvFull").addEventListener("click", () => {
  const m = $("rvMedia").querySelector("video, img");
  if (m && m.requestFullscreen) m.requestFullscreen().catch(() => {});
});

function updateHint() {
  const item = rv.items.find((i) => i.id === rv.selected);
  if (!item) return;
  const v = $("rvMedia").querySelector("video");
  let hint;
  if (item.category === "con_animales") {
    hint = "¿Hay animales? Confirme <b>cuántos individuos</b> se ven a la vez y pulse <b>Aprobar</b>. Si no hay ninguno, <b>Pasar a sin animales</b>: sus recortes salen de la Etapa 2.";
  } else if (item.kind === "video") {
    const t = v ? v.currentTime.toFixed(1) : "0.0";
    hint = `Si ve un animal, pause el video donde mejor se vea (segundo ${t}) y pulse <b>Pasar a con animales</b>: dibujará el recuadro del recorte para la Etapa 2.`;
  } else {
    hint = "Si ve un animal, pulse <b>Pasar a con animales</b> y dibuje el recuadro del recorte para la Etapa 2.";
  }
  $("rvHint").innerHTML = hint;
}

async function decide(action, extra = null) {
  const item = rv.items.find((i) => i.id === rv.selected);
  if (!item) return;
  // Sin animales -> con animales: primero se elige el recorte que recibira la Etapa 2.
  if (action === "mover" && item.category === "sin_animales" && !extra) {
    if (!$("reviewerInput").value.trim()) {
      $("reviewerInput").classList.add("need");
      $("reviewerInput").focus();
      toast("Escriba su nombre de revisor para registrar la decisión.", true);
      return;
    }
    enterCropMode();
    return;
  }
  const reviewer = $("reviewerInput").value.trim();
  if (!reviewer) {
    $("reviewerInput").classList.add("need");
    $("reviewerInput").focus();
    toast("Escriba su nombre de revisor para registrar la decisión.", true);
    return;
  }

  rv.removals = [];   // una decision nueva cierra la pila de individuos quitados
  const idx = rv.filtered.findIndex((i) => i.id === item.id);
  const neighbor = rv.filtered[idx + 1] || rv.filtered[idx - 1];   // el siguiente; si era el ultimo, el anterior
  const nextId = neighbor ? neighbor.id : null;
  const v = $("rvMedia").querySelector("video");
  const body = {
    data_folder: reviewFolder(), id: item.id, action, reviewer,
    comment: $("commentInput").value.trim(),
    video_second: v ? (extra && extra.second !== undefined ? extra.second : v.currentTime) : null,
    bbox: extra ? extra.bbox : null,
    crop_jpeg: extra ? extra.crop_jpeg : null,
    count: countForDecision(item, action, extra), seen: item.version,
    crops: extra && extra.crops ? extra.crops : null,
  };
  $("approveBtn").disabled = $("moveBtn").disabled = true;
  pauseReviewVideo();
  try {
    const res = await api("/api/review/decision", { method: "POST", body });
    exitCropMode();
    toast(action === "reabrir" ? `${item.name} quedó pendiente otra vez`
      : action === "aprobar" ? `${item.name} aprobado`
      : `${item.name} pasó a ${item.category === "con_animales" ? "sin animales" : "con animales"} · Z para deshacer`);
    // Se recarga la lista apuntando directo al siguiente archivo: la lista sigue desde ahi, no vuelve al inicio.
    await loadReview(true, { preferId: nextId || res.id, scroll: "follow" });
  } catch (e) {
    toast(e.message, true);
    $("approveBtn").disabled = $("moveBtn").disabled = false;
  }
}

// =============================================================== conteo de individuos
// El campo muestra el conteo vigente (el de la persona si ya lo corrigio, si no el de crAIX). Solo se
// envia cuando el archivo queda "con animales": al aprobar uno con animales o al pasar uno a con animales.
function countForDecision(item, action, extra) {
  const n = parseInt($("countInput").value, 10);
  const valid = Number.isFinite(n) && n >= 1 ? n : null;
  if (action === "aprobar" && item.category === "con_animales") return valid;
  if (action === "mover" && item.category === "sin_animales" && extra)
    return valid || (extra.crops ? extra.crops.length : 1);
  return null;
}

function setCount(n, item) {
  const inp = $("countInput");
  inp.value = Math.max(1, Math.min(500, n || 1));
  const model = item ? item.count_model : null;
  inp.classList.toggle("changed", !!model && parseInt(inp.value, 10) !== model);
  if (item) updateCountGap(item);
}

function renderAnimals(item) {
  const row = $("countRow");
  const animals = item.animals || [];
  row.hidden = item.category !== "con_animales";
  setCount(item.count_final || item.count_model || Math.max(1, animals.length), item);
  $("countModel").textContent = item.count_model
    ? `Conteo automático: ${item.count_model}${item.count_final && item.count_final !== item.count_model ? ` · revisado: ${item.count_final}` : ""}`
    : (item.roi_source === "revision_humana" ? "Conteo puesto por una persona" : "");

  const strip = $("rvStrip");
  const removed = item.removed_animals || [];
  $("rvRoiTitle").textContent = animals.length > 1 ? `Recortes de referencia (${animals.length})` : "Recorte de referencia";
  strip.hidden = animals.length < 2 && !removed.length;
  // ✕ quita un individuo que el modelo contó de más (el mismo animal seguido dos veces); los quitados quedan
  // al final, tenues, con ↺ para restaurarlos. Nunca se quita el último: para eso está «Pasar a sin animales».
  const canRemove = animals.length > 1 && item.category === "con_animales";
  // el recorte grande es el «mejor» del archivo: queda seleccionado el individuo al que pertenece
  const first = Math.max(0, animals.findIndex((a) => a.roi === item.roi));
  strip.innerHTML = (animals.length < 2 && !removed.length) ? "" : animals.map((a, i) => `
    <button data-i="${i}" data-id="${a.id}" class="${i === first ? "sel" : ""}" style="--c:${window.CraixBoxes.color(a.id)}" title="Animal ${a.id}${a.frame_number ? ` · cuadro ${a.frame_number}` : ""}${a.confidence ? ` · ${(a.confidence * 100).toFixed(0)}%` : ""}">
      <img src="${fileUrl(a.roi)}" alt="" loading="lazy"><span>a${a.id}</span>
      ${canRemove ? `<i class="rm" data-rm="${a.id}" role="button" title="Quitar a${a.id}: el modelo lo contó de más (Ctrl+Z deshace)">✕</i>` : ""}</button>`).join("")
    + removed.map((a) => `<span class="gone" title="a${a.id} quitado${a.by ? ` por ${String(a.by).replace(/[&<>"]/g, "")}` : ""}">
      <img src="${fileUrl(a.roi)}" alt="" loading="lazy"><span>a${a.id}</span>
      <i class="rs" data-rs="${a.id}" role="button" title="Restaurar a${a.id}">↺</i></span>`).join("");
  strip.querySelectorAll("[data-rm]").forEach((x) => x.addEventListener("click", (e) => {
    e.stopPropagation();
    const a = animals.find((y) => y.id === +x.dataset.rm);
    if (a) removeReviewAnimal(item, a);
  }));
  strip.querySelectorAll("[data-rs]").forEach((x) => x.addEventListener("click", (e) => {
    e.stopPropagation();
    restoreReviewAnimal(item, +x.dataset.rs);
  }));
  rv.selAnimal = animals.length ? animals[first].id : null;
  showCropFrame(item, animals[first]);
  updateCountGap(item);
  strip.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    const a = animals[+b.dataset.i];
    rv.selAnimal = a.id;
    showCropFrame(item, a);
    strip.querySelectorAll("button").forEach((x) => x.classList.toggle("sel", x === b));
    $("rvRoi").src = fileUrl(a.roi); $("rvRoi").hidden = false; $("rvRoiEmpty").hidden = true;
    // Señala en el video a cual animal corresponde el recorte: se detiene en el cuadro del recorte con su
    // recuadro resaltado (los demas quedan tenues). Otro clic en el mismo recorte quita el resaltado.
    rvOv.focus = rvOv.focus === a.id ? null : a.id;
    strip.querySelectorAll("button").forEach((x) => x.classList.toggle("focus", rvOv.focus !== null && x === b));
    const v = $("rvMedia").querySelector("video");
    if (v && item.fps && a.frame_number) { v.pause(); v.currentTime = Math.max(0, (a.frame_number - 1) / item.fps + 0.001); }
    drawReviewOverlay();
    b.blur();
  }));
}

// Pie del recorte: de qué individuo y de qué cuadro es, y el botón para ir a ese cuadro
function showCropFrame(item, a) {
  const isVid = item.kind === "video";
  const fr = a && a.frame_number ? a.frame_number : item.frame_number;
  const many = (item.animals || []).length > 1;
  $("rvGoFrame").hidden = !(isVid && fr);
  $("rvCropSize").textContent = !(isVid && fr) ? ""
    : many && a ? `a${a.id} · cuadro #${fr}` : `${item.roi_source === "revision_humana" ? "Cuadro elegido" : "Mejor cuadro"} · #${fr}`;
}

// ---- individuos de menos: el modelo vio menos de los que hay. La persona los señala con un recuadro.
function updateCountGap(item) {
  const gap = $("countGap"), add = $("countAdd");
  if (!item || item.category !== "con_animales" || crop.active) { gap.hidden = true; add.hidden = true; return; }
  const marked = (item.animals || []).length, n = parseInt($("countInput").value, 10) || 0;
  add.hidden = false;
  const missing = n > marked;
  add.classList.toggle("pend", missing);
  gap.hidden = !missing;
  if (missing) gap.innerHTML = `Su conteo (<b>${n}</b>) es mayor que los individuos señalados (<b>${marked}</b>). ${n - marked === 1 ? "Pause donde se vea el que falta y señálelo" : "Pause donde se vean los que faltan y señálelos"} para que cada uno tenga su recorte en la Etapa 2.`;
}
$("countAdd").addEventListener("click", (e) => {
  e.currentTarget.blur();
  if (!$("reviewerInput").value.trim()) {
    $("reviewerInput").classList.add("need"); $("reviewerInput").focus();
    toast("Escriba su nombre de revisor para registrar el cambio.", true); return;
  }
  enterCropMode("agregar");
});
async function addAnimals(crops, second) {
  const item = rv.items.find((i) => i.id === rv.selected);
  if (!item) return;
  const n = parseInt($("countInput").value, 10);
  const res = await api("/api/review/add-animals", { method: "POST", body: {
    data_folder: reviewFolder(), id: item.id, action: "agregar", reviewer: $("reviewerInput").value.trim(),
    comment: $("commentInput").value.trim(), video_second: second, crops, count: Number.isFinite(n) ? n : null, seen: item.animals_version } });
  exitCropMode();
  toast(`${res.added.map((x) => `a${x}`).join(", ")} ${res.added.length === 1 ? "señalado" : "señalados"} · conteo ${res.count}. Revise y pulse Aprobar.`);
  await refreshReviewAnimals(item.id);
}

// ---- quitar / restaurar individuos repetidos desde Revisar (mismo registro que en Identificar especies)
rv.removals = [];          // pila para Ctrl+Z: se vacia cuando se toma otra decision en Revisar
async function refreshReviewAnimals(itemId) {
  const data = await api("/api/review/items", { method: "POST", body: { data_folder: reviewFolder() } }).catch(() => null);
  if (!data) return;
  rv.items = data.items;
  const it = rv.items.find((i) => i.id === itemId);
  if (it && rv.selected === itemId) {
    renderAnimals(it);
    const media = $("rvMedia").querySelector("video, img");
    if (media) {      // nuevas trayectorias sin reiniciar el video
      api(`/api/review/tracks?data_folder=${encodeURIComponent(reviewFolder())}&id=${encodeURIComponent(it.id)}`)
        .then((t) => { if (rvOv.id === it.id) { rvOv.tracks = t; rvOv.focus = null; drawReviewOverlay(); } }).catch(() => {});
    }
  }
  refreshUndo();
}
async function removeReviewAnimal(item, a) {
  const reviewer = $("reviewerInput").value.trim();
  if (!reviewer) { $("reviewerInput").classList.add("need"); $("reviewerInput").focus(); toast("Escriba su nombre de revisor para registrar el cambio.", true); return; }
  try {
    await api("/api/species/remove-animal", { method: "POST",
      body: { data_folder: reviewFolder(), id: a.roi, reviewer, reason: "repetido (quitado en Revisar)", seen: a.version ? { [a.roi]: a.version } : null } });
    rv.removals.push({ itemId: item.id, animal: a.id });
    toast(`a${a.id} quitado · Ctrl+Z lo restaura`);
    await refreshReviewAnimals(item.id);
  } catch (e) { toast(e.message, true); }
}
async function restoreReviewAnimal(item, animalId) {
  try {
    await api("/api/species/restore-animal", { method: "POST",
      body: { data_folder: reviewFolder(), video_id: item.id, animal: animalId, reviewer: $("reviewerInput").value.trim() } });
    rv.removals = rv.removals.filter((r) => !(r.itemId === item.id && r.animal === animalId));
    toast(`a${animalId} restaurado`);
    await refreshReviewAnimals(item.id);
  } catch (e) { toast(e.message, true); }
}

$("countMinus").addEventListener("click", (e) => {
  crop.countTouched = crop.active;
  setCount(parseInt($("countInput").value, 10) - 1, rv.items.find((i) => i.id === rv.selected)); e.currentTarget.blur();
});
$("countPlus").addEventListener("click", (e) => {
  crop.countTouched = crop.active;
  setCount(parseInt($("countInput").value, 10) + 1, rv.items.find((i) => i.id === rv.selected)); e.currentTarget.blur();
});
$("countInput").addEventListener("input", () => {
  crop.countTouched = crop.active;
  const item = rv.items.find((i) => i.id === rv.selected);
  const n = parseInt($("countInput").value, 10);
  $("countInput").classList.toggle("changed", !!(item && item.count_model) && n !== item.count_model);
  if (item) updateCountGap(item);
});

// Posicion en la lista filtrada y botones Anterior / Siguiente (se desactivan en los extremos).
function updateNav() {
  const idx = rv.filtered.findIndex((i) => i.id === rv.selected);
  const n = rv.filtered.length;
  $("rvPos").textContent = idx >= 0 ? `Archivo ${idx + 1} de ${n}` : (n ? `— de ${n}` : "");
  $("prevBtn").disabled = idx <= 0;
  $("nextBtn").disabled = idx < 0 || idx >= n - 1;
}

function step(delta) {
  const idx = rv.filtered.findIndex((i) => i.id === rv.selected);
  const next = rv.filtered[Math.max(0, Math.min(rv.filtered.length - 1, idx + delta))];
  if (next && next.id !== rv.selected) selectItem(next.id, "follow");
}

document.querySelectorAll("#speedCtl button").forEach((b) =>
  b.addEventListener("click", () => { setRate(parseFloat(b.dataset.r)); b.blur(); }));
setRate(rv.rate);
$("approveBtn").addEventListener("click", () => decide("aprobar"));
$("moveBtn").addEventListener("click", () => decide("mover"));
$("prevBtn").addEventListener("click", (e) => { step(-1); e.currentTarget.blur(); });
$("nextBtn").addEventListener("click", (e) => { step(1); e.currentTarget.blur(); });
$("statusFilter").addEventListener("change", () => applyReviewFilters(rv.selected));
$("cameraFilter").addEventListener("change", () => applyReviewFilters(rv.selected));
function setReviewCat(v, apply = true) {
  rv.cat = v;
  $("catFilter").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x.dataset.v === v));
  if (apply) applyReviewFilters(rv.selected);
}
$("catFilter").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => setReviewCat(b.dataset.v)));
$("rvRefresh").addEventListener("click", async () => { spin($("rvRefresh")); await loadReview(true); toast("Lista actualizada"); });
$("rvBrowse").addEventListener("click", async () => {
  await browse();
  loadReview(false);
});
$("openLogBtn").addEventListener("click", () => traceView.abrir({ fase: "deteccion" }));
$("rvOpen").addEventListener("click", (e) => { if (reviewFolder()) openPath(reviewFolder()); e.currentTarget.blur(); });
$("rvCompleteOpen").addEventListener("click", () => reviewFolder() && openPath(reviewFolder()));
$("rvCompleteLog").addEventListener("click", () => traceView.abrir({ fase: "deteccion" }));
$("nextFromReview").addEventListener("click", () => showView("viewSpecies"));
$("nextFromProcess").addEventListener("click", () => showView("viewReview"));
$("nextFromProcessDlg").addEventListener("click", () => { $("detailDialog").close(); showView("viewReview"); });

// =============================================================== tablas: vista previa y descarga
// Trazabilidad, resumen de la Etapa 1, identificacion y diccionario se ven aqui; Excel o CSV solo si se pide.
const tbl = { kind: null, columns: [], rows: [] };
async function openTable(kind, title) {
  const folder = $("folderInput").value.trim();
  tbl.kind = kind;
  $("tblTitle").textContent = title || "Cargando…";
  $("tblInfo").textContent = "";
  $("tblFilter").value = "";
  $("tblBody").innerHTML = `<tr><td class="muted">Cargando…</td></tr>`;
  $("tblHead").innerHTML = "";
  if (!$("tableDlg").open) $("tableDlg").showModal();
  try {
    const r = await api(`/api/table?kind=${kind}&data_folder=${encodeURIComponent(folder)}`);
    tbl.columns = r.columns; tbl.rows = r.rows;
    $("tblTitle").textContent = r.title;
    $("tblInfo").textContent = `${r.total} ${r.total === 1 ? "fila" : "filas"}${r.file ? " · " + r.file : ""}`
      + (r.rows.length < r.total ? ` · se muestran las ${r.rows.length} más recientes` : "");
    renderTable();
  } catch (e) {
    $("tblBody").innerHTML = `<tr><td class="muted">${e.message}</td></tr>`;
  }
}
function renderTable() {
  const q = $("tblFilter").value.trim().toLowerCase();
  const rows = q ? tbl.rows.filter((r) => r.join(" ").toLowerCase().includes(q)) : tbl.rows;
  const esc = (t) => String(t ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  $("tblHead").innerHTML = `<tr>${tbl.columns.map((c) => `<th>${esc(c.replace(/_/g, " "))}</th>`).join("")}</tr>`;
  $("tblBody").innerHTML = rows.length
    ? rows.slice(0, 1500).map((r) => `<tr>${tbl.columns.map((_, i) => `<td title="${esc(r[i])}">${esc(r[i])}</td>`).join("")}</tr>`).join("")
    : `<tr><td colspan="${Math.max(tbl.columns.length, 1)}" class="muted">${tbl.rows.length ? "Ninguna fila coincide." : "La tabla todavía está vacía."}</td></tr>`;
}
function downloadTable(kind, format) {
  const folder = $("folderInput").value.trim();
  const a = document.createElement("a");
  a.href = `/api/table/download?kind=${kind}&format=${format}&data_folder=${encodeURIComponent(folder)}`;
  a.download = "";
  document.body.appendChild(a); a.click(); a.remove();
  toast(`Descargando ${format === "csv" ? "CSV" : "Excel"}… (queda en su carpeta Descargas)`);
}
window.openTable = openTable;

// Visor natural: cada foto, video o recorte toma su propia proporcion (sin bandas negras alrededor).
function setAspect(e) {
  const el = e.target;
  if (!el || !el.closest || !el.closest(".viewer")) return;
  const w = el.videoWidth || el.naturalWidth, h = el.videoHeight || el.naturalHeight;
  if (w && h) el.style.setProperty("--ar", (w / h).toFixed(4));
}
document.addEventListener("loadedmetadata", setAspect, true);
document.addEventListener("load", setAspect, true);
window.downloadTable = downloadTable;
$("tblFilter").addEventListener("input", renderTable);
$("tblXlsx").addEventListener("click", () => downloadTable(tbl.kind, "xlsx"));
$("tblCsv").addEventListener("click", () => downloadTable(tbl.kind, "csv"));
$("tblClose").addEventListener("click", () => $("tableDlg").close());

document.addEventListener("keydown", (e) => {
  if (currentView !== "viewReview") return;
  if (document.querySelector("dialog[open]")) return;   // con una ventana abierta, los atajos no actuan
  const tag = (e.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "select" || tag === "textarea") return;
  const k = e.key.toLowerCase();
  if (crop.active) {
    if (k === "enter") { e.preventDefault(); saveCrop(false); }
    else if (k === "f") { e.preventDefault(); saveCrop(true); }
    else if (k === "escape") { e.preventDefault(); exitCropMode(); }
    else if (k === "backspace" || k === "delete") { e.preventDefault(); removeRect(crop.rects.length - 1); }
    else if (k === " " || k.startsWith("arrow")) e.preventDefault();
    return;
  }
  if (k === "a") { e.preventDefault(); decide("aprobar"); }
  else if (k === "m") { e.preventDefault(); decide("mover"); }
  else if ((e.ctrlKey || e.metaKey) && (k === "y" || (k === "z" && e.shiftKey))) { e.preventDefault(); redoLast(); }
  else if (k === "z") { e.preventDefault(); undoLast(); }
  else if (k === "r") {
    const it = rv.items.find((i) => i.id === rv.selected);
    if (it && it.status !== "pendiente") { e.preventDefault(); decide("reabrir"); }
  }
  else if (k === "arrowdown" || k === "j" || (k === "arrowright" && e.target.tagName !== "VIDEO")) { e.preventDefault(); step(1); }
  else if (k === "arrowup" || k === "k" || (k === "arrowleft" && e.target.tagName !== "VIDEO")) { e.preventDefault(); step(-1); }
  else if (k === "+" || k === "=" ) { e.preventDefault(); bumpRate(1); }
  else if (k === "-" || k === "_") { e.preventDefault(); bumpRate(-1); }
  else if (k === " ") {
    const v = $("rvMedia").querySelector("video");
    if (v) { e.preventDefault(); v.paused ? v.play() : v.pause(); }
  }
});



// =============================================================== recorte manual para la Etapa 2
const crop = { active: false, el: null, overlay: null, sel: null, box: null, rect: null, start: null, second: null,
  rects: [], countTouched: false };

function reviewMediaEl() { return $("rvMedia").querySelector("video, img"); }

// Zona real de la imagen dentro del visor (object-fit: contain deja bandas a los lados).
function contentBox(el) {
  const W = el.clientWidth, H = el.clientHeight;
  const nw = el.videoWidth || el.naturalWidth, nh = el.videoHeight || el.naturalHeight;
  const sc = Math.min(W / nw, H / nh);
  const w = nw * sc, h = nh * sc;
  return { left: el.offsetLeft + (W - w) / 2, top: el.offsetTop + (H - h) / 2, w, h, sc, nw, nh };
}

function placeOverlay() {
  const b = crop.box = contentBox(crop.el);
  Object.assign(crop.overlay.style, { left: `${b.left}px`, top: `${b.top}px`, width: `${b.w}px`, height: `${b.h}px` });
  drawSelection();
}

// mode «mover»: sin animales -> con animales (el recorte de cada animal).
// mode «agregar»: archivo con animales al que le faltan individuos (el modelo vio menos de los que hay).
function enterCropMode(mode = "mover") {
  const el = reviewMediaEl();
  if (!el) return;
  const isVideo = el.tagName === "VIDEO";
  if (isVideo) {
    el.pause();
    if (el.readyState < 2 || !el.videoWidth) { toast("Espere a que cargue el video.", true); return; }
    el.controls = false;
  } else if (!el.naturalWidth) { toast("Espere a que cargue la imagen.", true); return; }

  const cur = rv.items.find((i) => i.id === rv.selected);
  const adding = mode === "agregar";
  Object.assign(crop, { active: true, el, rect: null, start: null, second: isVideo ? el.currentTime : null,
    rects: [], countTouched: false, mode, base: adding ? ((cur && cur.animals) || []).length : 0,
    startCount: adding ? parseInt($("countInput").value, 10) || 1 : 1 });
  // Al pasar a "con animales" la persona tambien indica cuantos individuos ve.
  $("countRow").hidden = false;
  updateCountGap(null);
  if (adding) {
    $("countModel").textContent = `Señalados: ${crop.base}. Dibuje los que faltan.`;
  } else {
    setCount(1, null);
    $("countModel").textContent = "¿cuántos individuos ve?";
  }
  $("cropTitle").textContent = adding ? "Dibuje un recuadro por cada individuo que falta" : "Dibuje un recuadro por cada animal";
  $("cropSave").innerHTML = adding ? "Guardar individuos <kbd>Enter</kbd>" : "Guardar y pasar a con animales <kbd>Enter</kbd>";
  $("cropFull").hidden = adding;
  const ov = document.createElement("div");
  ov.className = "crop-overlay empty";
  const sel = document.createElement("div");
  sel.className = "crop-sel";
  sel.hidden = true;
  ov.appendChild(sel);
  $("rvMedia").appendChild(ov);
  crop.overlay = ov; crop.sel = sel;
  placeOverlay();
  drawReviewOverlay();          // mientras se dibuja a mano no se muestran los recuadros del modelo

  ov.addEventListener("pointerdown", (e) => {
    ov.setPointerCapture(e.pointerId);
    crop.start = pointIn(e);
    crop.rect = null;
  });
  ov.addEventListener("pointermove", (e) => {
    if (!crop.start) return;
    const p = pointIn(e), s0 = crop.start;
    crop.rect = { x: Math.min(s0.x, p.x), y: Math.min(s0.y, p.y), w: Math.abs(p.x - s0.x), h: Math.abs(p.y - s0.y) };
    drawSelection();
  });
  ov.addEventListener("pointerup", () => {
    if (!crop.start) return;   // no se estaba dibujando (p. ej. clic en la x de un recuadro)
    crop.start = null;
    // Cada recuadro terminado queda como un animal; se puede dibujar el siguiente.
    if (crop.rect && crop.rect.w >= 12 && crop.rect.h >= 12) crop.rects.push(crop.rect);
    crop.rect = null;
    autoCount();
    drawSelection();
  });

  $("rvButtons").hidden = true;
  $("cropBar").hidden = false;
  document.querySelector(".rv-viewer").classList.add("cropping");
  document.querySelector(".rv-viewer").classList.toggle("adding", adding);   // se ven tenues los ya señalados
  // Si el visor cambia de tamaño (ventana, paneles), el recuadro se reacomoda sobre la imagen.
  crop.resizeObs = new ResizeObserver(() => { if (crop.active) placeOverlay(); });
  crop.resizeObs.observe(el);
  requestAnimationFrame(() => { if (crop.active) placeOverlay(); });
  $("rvRoi").hidden = true;
  $("rvRoiEmpty").hidden = false;
  $("rvRoiEmpty").textContent = "Arrastre sobre cada animal para ver su recorte";
  const how = adding
    ? `Los recuadros tenues son los ya señalados (a1${crop.base > 1 ? `…a${crop.base}` : ""}). Dibuje <b>un recuadro por cada individuo que falta</b>; si en este cuadro no se ve, pulse Cancelar y pause donde aparezca. <kbd>Retroceso</kbd> quita el último.`
    : "Dibuje <b>un recuadro por cada animal</b>. Con la × de un recuadro lo quita; <kbd>Retroceso</kbd> quita el último.";
  $("rvHint").innerHTML = isVideo ? `Cuadro del segundo <b>${crop.second.toFixed(2)}</b>. ${how}` : how;
}

// Punto del puntero en pixeles reales de la imagen (no de la pantalla).
function pointIn(e) {
  const r = crop.overlay.getBoundingClientRect(), b = crop.box, sc = b.sc * (crop.overlay.currentCSSZoom || 1);
  const x = Math.max(0, Math.min(r.width, e.clientX - r.left)) / sc;
  const y = Math.max(0, Math.min(r.height, e.clientY - r.top)) / sc;
  return { x: Math.min(x, b.nw), y: Math.min(y, b.nh) };
}

function drawSelection() {
  const { sel, rect, box, overlay, rects } = crop;
  if (!sel) return;
  overlay.classList.toggle("empty", !rect && !rects.length);
  // recuadros ya marcados (uno por animal), con su numero y una x para quitarlo
  overlay.querySelectorAll(".crop-box").forEach((n) => n.remove());
  rects.forEach((r, i) => {
    const d = document.createElement("div");
    d.className = "crop-box";
    Object.assign(d.style, { left: `${r.x * box.sc}px`, top: `${r.y * box.sc}px`,
      width: `${r.w * box.sc}px`, height: `${r.h * box.sc}px` });
    d.innerHTML = `<span>${crop.mode === "agregar" ? `a${crop.base + i + 1}` : i + 1}</span><button type="button" title="Quitar este recuadro">×</button>`;
    const btn = d.querySelector("button");
    btn.addEventListener("pointerdown", (e) => { e.stopPropagation(); e.preventDefault(); });
    btn.addEventListener("pointerup", (e) => e.stopPropagation());
    btn.addEventListener("click", (e) => { e.stopPropagation(); removeRect(i); });
    overlay.appendChild(d);
  });
  // recuadro que se esta dibujando
  sel.hidden = !rect;
  sel.classList.toggle("dim", !rects.length);
  if (rect) {
    Object.assign(sel.style, { left: `${rect.x * box.sc}px`, top: `${rect.y * box.sc}px`,
      width: `${rect.w * box.sc}px`, height: `${rect.h * box.sc}px` });
    sel.dataset.size = `${Math.round(rect.w)} × ${Math.round(rect.h)} px`;
  }
  renderCropPreviews();
}

// Panel derecho: miniatura de cada recuadro (lo que se guardara) y el que se esta dibujando en grande.
function renderCropPreviews() {
  const { rect, rects } = crop;
  const strip = $("rvStrip");
  strip.hidden = rects.length < 2;
  strip.innerHTML = "";
  if (rects.length >= 2) {
    rects.forEach((r, i) => {
      const b = document.createElement("button");
      b.type = "button"; b.title = `Animal ${i + 1}`;
      const c = document.createElement("canvas");
      const k = Math.min(64 / r.w, 48 / r.h);
      c.width = Math.max(1, Math.round(r.w * k)); c.height = Math.max(1, Math.round(r.h * k));
      c.getContext("2d").drawImage(crop.el, r.x, r.y, r.w, r.h, 0, 0, c.width, c.height);
      b.appendChild(c);
      b.insertAdjacentHTML("beforeend", `<span>${i + 1}</span>`);
      strip.appendChild(b);
    });
  }
  $("rvRoiTitle").textContent = rects.length > 1 ? `Recortes para la Etapa 2 (${rects.length})` : "Recorte para la Etapa 2";
  const show = rect || rects[rects.length - 1];
  const cv = $("rvCropPreview");
  if (!show) { cv.hidden = true; $("rvRoiEmpty").hidden = false; $("rvCropSize").textContent = ""; return; }
  const maxW = 236, maxH = 110, k = Math.min(maxW / show.w, maxH / show.h);
  cv.width = Math.max(1, Math.round(show.w * k)); cv.height = Math.max(1, Math.round(show.h * k));
  cv.getContext("2d").drawImage(crop.el, show.x, show.y, show.w, show.h, 0, 0, cv.width, cv.height);
  cv.hidden = false;
  $("rvRoiEmpty").hidden = true;
  $("rvCropSize").textContent = rect
    ? `Dibujando: ${Math.round(rect.w)} × ${Math.round(rect.h)} px`
    : `${rects.length} ${rects.length === 1 ? "recuadro" : "recuadros"} · último: ${Math.round(show.w)} × ${Math.round(show.h)} px`;
}

function removeRect(i) {
  if (!crop.active) return;
  crop.rects.splice(i, 1);
  autoCount();
  drawSelection();
}

// El conteo sigue al numero de recuadros, salvo que la persona lo haya escrito a mano
// (p. ej. una manada de 10 de la que solo marca 3 recortes).
function autoCount() {
  if (!crop.active || crop.countTouched) return;
  if (crop.mode === "agregar") setCount(Math.max(crop.startCount, crop.base + crop.rects.length), null);
  else setCount(Math.max(1, crop.rects.length), null);
}

function exitCropMode() {
  if (!crop.active) return;
  if (crop.overlay) crop.overlay.remove();
  if (crop.resizeObs) { crop.resizeObs.disconnect(); crop.resizeObs = null; }
  if (crop.el && crop.el.tagName === "VIDEO") crop.el.controls = true;
  Object.assign(crop, { active: false, el: null, overlay: null, sel: null, rect: null, start: null, rects: [], mode: "mover" });
  $("cropBar").hidden = true;
  $("cropFull").hidden = false;
  $("rvButtons").hidden = false;
  $("rvCropPreview").hidden = true;
  $("rvCropSize").textContent = "";
  document.querySelector(".rv-viewer").classList.remove("cropping", "adding");
  const item = rv.items.find((i) => i.id === rv.selected);
  if (item) {
    $("rvRoiEmpty").textContent = item.category === "con_animales" ? "Sin recorte" : "No aplica (sin animales)";
    $("rvRoiEmpty").hidden = !!item.roi;
    $("rvRoi").hidden = !item.roi;
    renderAnimals(item);
  }
  updateHint();
  drawReviewOverlay();
}

async function saveCrop(full) {
  if (!crop.active) return;
  const b = crop.box;
  if (full && crop.mode === "agregar") return;        // un individuo que falta siempre lleva su propio recuadro
  const marks = full ? [{ x: 0, y: 0, w: b.nw, h: b.nh }] : crop.rects.slice();
  if (!marks.length) { toast(crop.mode === "agregar" ? "Dibuje un recuadro sobre cada individuo que falta." : "Dibuje un recuadro alrededor de cada animal o use «Cuadro completo» (F).", true); return; }
  // Cada recorte se toma del mismo cuadro que se esta viendo, a resolucion original.
  const crops = marks.map((r) => {
    const c = document.createElement("canvas");
    c.width = Math.round(r.w); c.height = Math.round(r.h);
    c.getContext("2d").drawImage(crop.el, r.x, r.y, r.w, r.h, 0, 0, c.width, c.height);
    return { bbox: [r.x / b.nw, r.y / b.nh, r.w / b.nw, r.h / b.nh],
             crop_jpeg: c.toDataURL("image/jpeg", 0.95).split(",")[1] };
  });
  $("cropSave").disabled = $("cropFull").disabled = true;
  try {
    if (crop.mode === "agregar") await addAnimals(crops, crop.second);
    else await decide("mover", { crops, bbox: crops[0].bbox, crop_jpeg: crops[0].crop_jpeg, second: crop.second });
  } catch (e) {
    toast(e.message, true);
  } finally {
    $("cropSave").disabled = $("cropFull").disabled = false;
  }
}

$("cropSave").addEventListener("click", () => saveCrop(false));
$("cropFull").addEventListener("click", () => saveCrop(true));
$("cropCancel").addEventListener("click", exitCropMode);
window.addEventListener("resize", () => { if (crop.active) placeOverlay(); });  // respaldo del ResizeObserver



// =============================================================== aprobacion en bloque
function openBulkDialog() {
  const items = pendingInView();
  if (!items.length) return;
  const reviewer = $("reviewerInput").value.trim();
  if (!reviewer) {
    $("reviewerInput").classList.add("need");
    $("reviewerInput").focus();
    toast("Escriba su nombre de revisor para registrar la decisión.", true);
    return;
  }
  pauseReviewVideo();
  const byCam = {};
  for (const i of items) {
    const c = (byCam[i.camera] = byCam[i.camera] || { con_animales: 0, sin_animales: 0 });
    c[i.category] += 1;
  }
  const videos = items.filter((i) => i.kind === "video").length;
  $("bulkLead").innerHTML = `Se aprobarán <b>${items.length}</b> archivos pendientes (${videos} videos, ${items.length - videos} imágenes) a nombre de <b>${reviewer}</b>:`;
  $("bulkList").innerHTML = Object.entries(byCam).map(([cam, c]) =>
    `<li><b>${cam}</b>: ${[c.con_animales ? `${c.con_animales} con animales` : "", c.sin_animales ? `${c.sin_animales} sin animales` : ""].filter(Boolean).join(" · ")}</li>`).join("");
  $("bulkDialog").showModal();
  $("bulkConfirm").focus();
}

async function confirmBulk() {
  const items = pendingInView();
  $("bulkConfirm").disabled = true;
  try {
    const res = await api("/api/review/approve-many", { method: "POST", body: {
      data_folder: reviewFolder(), ids: items.map((i) => i.id), reviewer: $("reviewerInput").value.trim(),
      comment: $("commentInput").value.trim() } });
    $("bulkDialog").close();
    toast(`${res.approved} archivos aprobados${res.skipped ? ` (${res.skipped} ya tenían decisión y no se cambiaron)` : ""}`);
    await loadReview(true);
  } catch (e) {
    toast(e.message, true);
  } finally {
    $("bulkConfirm").disabled = false;
  }
}

$("bulkBtn").addEventListener("click", openBulkDialog);
$("bulkConfirm").addEventListener("click", confirmBulk);
$("bulkCancel").addEventListener("click", () => $("bulkDialog").close());
$("bulkClose").addEventListener("click", () => $("bulkDialog").close());
$("reopenBtn").addEventListener("click", () => decide("reabrir"));



// =============================================================== deshacer
let undoBusy = false;
async function refreshUndo() {
  const btn = $("undoBtn");
  const reviewer = $("reviewerInput").value.trim();
  const lastRm = rv.removals && rv.removals[rv.removals.length - 1];
  if (lastRm) {
    btn.disabled = undoBusy;
    $("undoText").textContent = `Deshacer: quitar a${lastRm.animal}`;
    btn.title = `Restaura el individuo a${lastRm.animal} (Ctrl+Z)`;
    refreshRedo();
    return;
  }
  if (!reviewFolder() || !reviewer) { btn.disabled = true; $("undoText").textContent = "Deshacer"; return; }
  try {
    const r = await api("/api/review/undo-info", { method: "POST", body: { data_folder: reviewFolder(), reviewer } });
    btn.disabled = !r.undo || undoBusy;
    $("undoText").textContent = r.undo ? `Deshacer: ${r.undo.label}` : "Nada para deshacer";
    btn.title = r.undo ? `Revierte: ${r.undo.label} (Ctrl+Z)` : "Aún no tiene decisiones en esta carpeta";
  } catch (e) { btn.disabled = true; }
  refreshRedo();
}

async function undoLast() {
  if (undoBusy || $("undoBtn").disabled) return;
  const reviewer = $("reviewerInput").value.trim();
  if (!reviewer) { toast("Escriba su nombre de revisor para deshacer sus decisiones.", true); return; }
  if (crop.active) exitCropMode();
  const lastRm = rv.removals && rv.removals.pop();
  if (lastRm) {                       // lo ultimo fue quitar un individuo: se restaura
    const it = rv.items.find((i) => i.id === lastRm.itemId);
    if (it) {
      if (rv.selected !== it.id) selectItem(it.id);
      await restoreReviewAnimal(it, lastRm.animal);
    }
    refreshUndo();
    return;
  }
  undoBusy = true;
  $("undoBtn").disabled = true;
  pauseReviewVideo();
  try {
    const res = await api("/api/review/undo", { method: "POST", body: { data_folder: reviewFolder(), reviewer } });
    toast(`Deshecho: ${res.label}`);
    await loadReview(true, { preferId: res.id, scroll: "follow" });   // vuelve al archivo restaurado
  } catch (e) {
    toast(e.message, true);
  } finally {
    undoBusy = false;
    refreshUndo();
  }
}

$("undoBtn").addEventListener("click", (e) => { undoLast(); e.currentTarget.blur(); });

async function refreshRedo() {
  const btn = $("redoBtn");
  const reviewer = $("reviewerInput").value.trim();
  if (!reviewFolder() || !reviewer) { btn.disabled = true; return; }
  try {
    const r = await api("/api/review/redo-info", { method: "POST", body: { data_folder: reviewFolder(), reviewer } });
    btn.disabled = !r.redo || undoBusy;
    btn.title = r.redo ? `Rehacer: ${r.redo.label} (Ctrl+Y)` : "Nada para rehacer";
  } catch (e) { btn.disabled = true; }
}

async function redoLast() {
  if (undoBusy || $("redoBtn").disabled) return;
  const reviewer = $("reviewerInput").value.trim();
  if (!reviewer) return;
  if (crop.active) exitCropMode();
  undoBusy = true;
  $("redoBtn").disabled = true;
  pauseReviewVideo();
  try {
    const res = await api("/api/review/redo", { method: "POST", body: { data_folder: reviewFolder(), reviewer } });
    toast(`Rehecho (${res.redone})`);
    await loadReview(true, { preferId: res.id, scroll: "follow" });
  } catch (e) {
    toast(e.message, true);
  } finally {
    undoBusy = false;
    refreshUndo();
  }
}
$("redoBtn").addEventListener("click", (e) => { redoLast(); e.currentTarget.blur(); });
$("reviewerInput").addEventListener("change", refreshUndo);

document.addEventListener("DOMContentLoaded", init);  // con todas las pestañas ya cargadas: si no, la que se retoma podía quedar vacía
