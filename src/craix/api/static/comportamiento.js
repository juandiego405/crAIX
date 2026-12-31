// crAIX - «Analizar comportamiento» (Resumen): elegir con qué mirar los videos, seguir el avance y confirmar lo que sugiere la IA
(() => {
  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const folder = () => $("folderInput").value.trim();
  const TRY = 10;
  const C = { opts: null, videos: {}, names: {}, key: [], run: null, running: false, engine: null, pick: "", few: false, model: {}, timer: null, folder: "", file: null, edit: null, seen: "" };
  const get = async (path) => (await api(`/api/comportamiento/${path}?carpeta=${encodeURIComponent(folder())}`)).datos;
  const post = async (path, body = {}) => (await api(`/api/comportamiento/${path}`, { method: "POST", body: { carpeta: folder(), ...body } })).datos;
  const n = (v) => Number(v || 0).toLocaleString("es-CO");
  const mins = (s) => (s < 60 ? "menos de 1 min" : s < 5400 ? `${Math.round(s / 60)} min` : `${String(Math.round(s / 360) / 10).replace(".", ",")} h`);
  const kilo = (t) => (t >= 1e6 ? `${String(Math.round(t / 1e5) / 10).replace(".", ",")} millones de` : t >= 1000 ? `${n(Math.round(t / 1000) * 1000)}` : n(t));
  const usd = (v) => `US$ ${v < 0.1 ? "menos de 0,10" : v.toFixed(2).replace(".", ",")}`.replace("US$ menos de 0,10", "menos de US$ 0,10");

  // ------------------------------------------------------------ datos
  async function load() {
    if (!folder()) return;
    const ask = folder();
    if (C.folder !== ask) Object.assign(C, { folder: ask, videos: {}, opts: null, run: null, edit: null });
    try {
      const [r, p] = await Promise.all([get("resultados"), get("avance")]);
      if (ask !== folder()) return;
      C.videos = r.videos; C.names = r.nombres; C.key = r.importantes; C.running = p.corriendo; C.run = p.corrida; C.engine = p.motor;
    } catch (e) { return; }                                   // la carpeta aún no tiene nada: el resto del Resumen sigue igual
    line(); card(); if (C.running || C.engine.bajando) watch();
  }
  const waiting = () => Object.keys(C.videos).filter((k) => C.videos[k].estado === "sugerido");
  const important = (id) => ((C.videos[id] || {}).conductas || []).some((k) => C.key.includes(k));

  function line() {
    const done = Object.keys(C.videos).length, w = waiting().length, r = C.run;
    $("smCompLine").textContent = C.running && r ? `${r.titulo || "Analizando"}: ${r.hechos} de ${r.total}`
      : C.engine && C.engine.bajando ? `Descargando ${Math.round(C.engine.avance * 100)} %`
      : w ? `${w} por confirmar` : done ? `${done} videos analizados` : "Qué hace cada animal en los videos";
    const o = $("smStateFilter").querySelector('[value="comportamiento"]'); o.hidden = o.disabled = !w;
    if (!w && $("smStateFilter").value === "comportamiento") { $("smStateFilter").value = "todos"; $("smStateFilter").dispatchEvent(new Event("change")); }
  }

  // Solo se consulta mientras algo corre.
  function watch() {
    if (C.timer) return;
    C.timer = setInterval(async () => {
      const ask = folder();
      let p; try { p = await get("avance"); } catch (e) { return; }
      if (ask !== folder()) return;
      const was = C.running || (C.engine && C.engine.bajando), before = C.run ? C.run.hechos : 0;
      C.run = p.corrida; C.running = p.corriendo; C.engine = p.motor;
      const on = C.running || C.engine.bajando;
      if (C.run && C.run.hechos !== before) { const r = await get("resultados").catch(() => null); if (r) C.videos = r.videos; card(); }
      line();
      if (!on) { clearInterval(C.timer); C.timer = null; }
      if ($("compDlg").open) { if (was && !on) await options(); else dialog(); }
      else if (was && !on && C.run && C.run.estado !== "en_curso" && C.seen !== C.run.id) { C.seen = C.run.id; toast(ended(C.run), C.run.estado === "error"); }
    }, 1500);
  }
  const ended = (r) => (r.estado === "terminado" ? `Listo: ${r.hechos} ${r.hechos === 1 ? "video analizado" : "videos analizados"}${r.importantes ? `, ${r.importantes} con algo destacado` : ""}. ` : "") + (r.mensaje || "");

  // ------------------------------------------------------------ elegir con qué
  async function options() {
    try { C.opts = await get("opciones"); } catch (e) { $("compBody").innerHTML = `<p class="camp-err">${esc(e.message)}</p>`; return; }
    const ready = C.opts.opciones.filter((o) => o.listo).map((o) => o.id);
    if (!C.pick) C.pick = store.get("craix.comp.con") || (ready.includes("local") ? "local" : ready[0] || "local");
    dialog();
  }
  async function open() {
    if (!folder()) return;
    $("compBody").innerHTML = `<p class="muted">Contando los videos…</p>`; $("compDlg").showModal();
    await load(); await options();
  }
  const count = () => (C.few ? Math.min(TRY, C.opts.pendientes.length) : C.opts.pendientes.length);
  const modelOf = (o) => (o.modelos || []).find((m) => m.id === C.model[o.id]) || (o.modelos || []).find((m) => m.preferido) || (o.modelos || [])[0];
  function seconds(o) {
    if (o.id === "local") return o.video ? o.abrir_s + o.video.s * count() : null;
    const m = modelOf(o); return m ? m.video.s * count() : null;
  }
  const NAME = { local: "En este equipo", claude: "Claude", chatgpt: "ChatGPT" };

  function option(o) {
    const s = seconds(o), m = modelOf(o), rows = [];
    if (o.id === "local") {
      const other = C.opts.opciones.find((x) => x.id !== "local" && x.listo) || C.opts.opciones[1], c = seconds(other);
      rows.push("Gratis. Las imágenes no salen de aquí.");
      if (s === null) rows.push("Sin tarjeta gráfica tarda mucho más. Pruebe con 10 para saber cuánto.");
      else {
        const more = c === null ? 0 : s - c;
        rows.push(`<b>≈ ${mins(s)}</b>${more >= 60 ? ` · unos ${mins(more)} más que con ${NAME[other.id]}` : ""}`);
      }
      if (o.listo && o.memoria < o.memoria_minima) rows.push(`<em>Hay poca memoria libre (${n(o.memoria)} GB; necesita ${o.memoria_minima}). Cierre otros programas antes de empezar.</em>`);
      if (!o.listo) rows.push(o.motor.bajando ? `<span class="cp-bar"><i style="width:${o.motor.avance * 100}%"></i></span>${esc(o.motor.paso)} ${Math.round(o.motor.avance * 100)} % <button type="button" class="linkish" data-do="cancel">Detener</button>`
        : `${o.motor.error ? `<em>${esc(o.motor.error)}</em><br>` : ""}<button type="button" class="btn soft small" data-do="download">${o.motor.avance > 0.01 ? "Continuar la descarga" : `Descargar (${n(o.motor.gb)} GB, una sola vez)`}</button>`);
    } else if (!o.listo) {
      rows.push(o.id === "claude" ? "Más rápido. Se paga por uso con una clave de Claude." : "Más rápido. Usa su suscripción de ChatGPT.");
      rows.push(`<button type="button" class="btn soft small" data-do="connect">Conectar ${NAME[o.id]}</button>`);
    } else {
      rows.push("Las imágenes de los videos se envían a " + NAME[o.id] + ".");
      rows.push(`<b>≈ ${mins(s)}</b> · ${kilo(m.video.tokens * count())} tokens · ${o.id === "claude" ? `<b>${usd(m.usd * count())}</b>` : "de su suscripción"}`);
      if (o.id === "claude" && o.limite_usd && m.usd * count() > o.limite_usd) rows.push(`<em>Se detendrá al llegar a su límite de US$ ${n(o.limite_usd)}.</em>`);
      if (o.modelos.length > 1) rows.push(`<label class="cp-model">Modelo <select data-model="${o.id}">${o.modelos.map((x) => `<option value="${esc(x.id)}"${x === m ? " selected" : ""}>${esc(x.nombre)}</option>`).join("")}</select></label>`);
    }
    return `<div class="cp-opt${C.pick === o.id ? " on" : ""}" data-o="${o.id}"><label><input type="radio" name="compWith" value="${o.id}"${C.pick === o.id ? " checked" : ""}><b>${NAME[o.id]}</b></label>
      ${rows.map((r) => `<p>${r}</p>`).join("")}</div>`;
  }

  function dialog() {
    const body = $("compBody"), o = C.opts, r = C.run;
    if (!o) return;
    if (C.engine) o.opciones[0].motor = C.engine;
    if (C.running && r) {
      const pc = r.total ? (r.hechos + r.omitidos) / r.total * 100 : 0;
      body.innerHTML = `<p><b>${esc(r.titulo || "Analizando")}</b> · ${r.hechos} de ${r.total}${r.faltan_s !== null ? ` · faltan ${mins(r.faltan_s)}` : ""}</p>
        <span class="cp-bar"><i style="width:${pc}%"></i></span>
        <p class="muted">${NAME[r.opcion]}${r.tokens ? ` · ${n(r.tokens)} tokens` : ""}${r.usd ? ` · US$ ${r.usd.toFixed(2).replace(".", ",")}` : ""}. Puede cerrar esta ventana y seguir trabajando.</p>
        <div class="bulk-actions"><button type="button" class="btn ghost" data-do="stop">Detener</button></div>`;
      return;
    }
    const w = waiting().length, left = o.pendientes.length, chosen = o.opciones.find((x) => x.id === C.pick) || o.opciones[0];
    const end = r && r.estado !== "en_curso" ? `<div class="cp-end ${r.estado}">${esc(ended(r))}</div>` : "";
    const see = w ? `<button type="button" class="btn ${left ? "ghost" : "primary"}" data-do="see">Ver lo encontrado (${w})</button>` : "";
    const notes = [o.sin_confirmar ? `${n(o.sin_confirmar)} ${o.sin_confirmar === 1 ? "video espera" : "videos esperan"} que usted confirme la especie en «Identificar especies».` : "", o.fotos ? "Las fotos no se analizan." : ""].filter(Boolean).join(" ");
    if (!left) {
      body.innerHTML = `${end}<p>${o.analizados ? "Todos los videos con especie confirmada ya están analizados." : "Todavía no hay videos con la especie confirmada por una persona."}</p>
        <p class="muted">${notes}</p><div class="bulk-actions">${see}${o.analizados ? `<a class="btn ghost" href="${csv()}">Descargar tabla</a>` : ""}</div>`;
      return;
    }
    body.innerHTML = `${end}<p><b>${n(left)} ${left === 1 ? "video" : "videos"}</b> con especie confirmada por analizar. <span class="muted">${notes}</span></p>
      <div class="cp-opts" role="radiogroup" aria-label="Con qué analizar">${o.opciones.map(option).join("")}</div>
      ${left > TRY ? `<label class="cp-few"><input type="checkbox" data-few${C.few ? " checked" : ""}> Probar primero con ${TRY} videos</label>` : ""}
      <p class="muted">Lo que diga la IA es una sugerencia: usted la confirma o la corrige.</p>
      <div class="bulk-actions">${see}<button type="button" class="btn primary" data-do="start"${chosen.listo ? "" : " disabled"}>Analizar ${n(count())} ${count() === 1 ? "video" : "videos"}</button></div>`;
  }
  const csv = () => `/api/comportamiento/tabla.csv?carpeta=${encodeURIComponent(folder())}`;

  const DO = {
    async start() { store.set("craix.comp.con", C.pick); const o = C.opts.opciones.find((x) => x.id === C.pick);
      C.run = await post("iniciar", { opcion: C.pick, modelo: C.pick === "local" ? "" : modelOf(o).id, ids: C.few ? C.opts.pendientes.slice(0, TRY) : null });
      C.running = true; C.few = false; line(); dialog(); watch(); },
    async stop() { await post("detener"); $("compBody").querySelector("[data-do=stop]").textContent = "Deteniendo…"; },
    async download() { C.engine = await post("descargar"); dialog(); line(); watch(); },
    async cancel() { await post("descargar/detener"); },
    connect() { $("compDlg").close(); window.craixAgente.ajustes(); },
    see() { $("compDlg").close(); $("smCameraFilter").value = ""; line(); $("smStateFilter").value = "comportamiento"; window.summaryView.go(null); },
  };
  $("compBody").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-do]"), o = e.target.closest(".cp-opt");
    if (b) { b.disabled = true; try { await DO[b.dataset.do](); } catch (err) { b.disabled = false; toast(err.message, true); } return; }
    if (o && !e.target.closest("select") && C.pick !== o.dataset.o) { C.pick = o.dataset.o; dialog(); const r = $("compBody").querySelector(`[value="${C.pick}"]`); if (r) r.focus(); }
  });
  $("compBody").addEventListener("change", (e) => {
    if (e.target.matches("[data-few]")) { C.few = e.target.checked; dialog(); }
    if (e.target.dataset.model) { C.model[e.target.dataset.model] = e.target.value; C.pick = e.target.dataset.model; dialog(); }
    if (e.target.name === "compWith" && C.pick !== e.target.value) { C.pick = e.target.value; dialog(); $("compBody").querySelector(`[value="${C.pick}"]`).focus(); }
  });
  $("smCompBtn").addEventListener("click", open);
  $("compClose").addEventListener("click", () => $("compDlg").close());

  // ------------------------------------------------------------ lo encontrado en el video que se mira
  function card(f) {
    if (f !== undefined) { if (!f || !C.file || f.id !== C.file.id) C.edit = null; C.file = f; }
    const box = $("smComp"), r = C.file && C.videos[C.file.id];
    box.hidden = !r;
    if (!r) return;
    const on = C.edit || r.conductas, all = !!C.edit || r.estado === "sugerido", rest = Object.keys(C.names).filter((k) => !on.includes(k));
    const chip = (k, yes) => `<button type="button" class="cp-chip${yes ? " on" : ""}${yes && C.key.includes(k) ? " key" : ""}" data-k="${k}" aria-pressed="${yes}">${yes ? "✓" : "+"} ${esc(C.names[k])}</button>`;
    const secs = (r.movimiento || {}).segundos, changed = C.edit && [...C.edit].sort().join() !== [...r.conductas].sort().join();
    box.innerHTML = `<div class="cp-head"><b>Comportamiento</b><span class="st ${r.estado === "sugerido" ? "pendiente" : "aprobado"}">${r.estado === "sugerido" ? "Sugerido por la IA" : `Revisado${r.persona ? " por " + esc(r.persona) : ""}`}</span></div>
      <div class="cp-chips">${on.map((k) => chip(k, true)).join("") || `<span class="muted">Sin conductas marcadas.</span>`}</div>
      <p>${esc(r.que_se_ve)}${secs ? ` <span class="muted">A la vista ${String(secs).replace(".", ",")} s.</span>` : ""}</p>
      ${all && rest.length ? `<details${C.more ? " open" : ""}><summary>Falta alguna</summary><div class="cp-chips">${rest.map((k) => chip(k, false)).join("")}</div></details>` : ""}
      ${r.estado === "sugerido" || changed ? `<button type="button" class="btn primary small" data-save>${changed ? "Guardar corrección" : "Confirmar"}</button>` : `<button type="button" class="linkish" data-change>Cambiar</button>`}`;
    const d = box.querySelector("details"); if (d) d.addEventListener("toggle", () => { C.more = d.open; });
  }
  $("smComp").addEventListener("click", async (e) => {
    const k = e.target.closest("[data-k]"), r = C.file && C.videos[C.file.id];
    if (!r) return;
    if (e.target.closest("[data-change]")) { C.edit = [...r.conductas]; C.more = true; return card(); }
    if (k) { const now = C.edit || [...r.conductas]; C.edit = now.includes(k.dataset.k) ? now.filter((x) => x !== k.dataset.k) : [...now, k.dataset.k]; return card(); }
    if (!e.target.closest("[data-save]")) return;
    const who = window.summaryView.reviewer(); if (!who) return;
    const id = C.file.id, next = window.summaryView.after(id);
    e.target.disabled = true;
    try { C.videos[id] = await post("decidir", { id, persona: who, conductas: C.edit }); } catch (err) { e.target.disabled = false; toast(err.message, true); return; }
    C.edit = null; line(); card();
    if ($("smStateFilter").value === "comportamiento") window.summaryView.go(next);      // sigue con el próximo por confirmar
  });

  // En «Comportamiento por confirmar», lo destacado va primero.
  window.craixComp = { load, card, waiting: (id) => (C.videos[id] || {}).estado === "sugerido", rank: (id) => (important(id) ? 0 : 1) };
})();
