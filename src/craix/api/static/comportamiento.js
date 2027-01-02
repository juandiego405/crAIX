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
    line(); card(); if (C.running || C.engine.bajando) watch();                 // un análisis en curso se sigue viendo tras recargar
  }
  const pending = (id) => { const r = C.videos[id]; return !!r && (r.estado === "sugerido" || !!r.nueva); };
  const waiting = () => Object.keys(C.videos).filter(pending);
  const important = (id) => ((C.videos[id] || {}).conductas || []).some((k) => C.key.includes(k));

  function line() {
    const done = Object.keys(C.videos).length, w = waiting().length, r = C.run;
    $("smCompLine").textContent = C.running && r ? `${r.titulo || "Analizando"}: ${r.hechos} de ${r.total}${r.faltan_s ? ` · faltan ${mins(r.faltan_s)}` : ""}`
      : C.engine && C.engine.bajando ? (C.engine.paso === "Descargando" ? `Descargando ${Math.round(C.engine.avance * 100)} %` : "Preparando el análisis, una sola vez")
      : w ? `${w} por confirmar` : done ? `${done} videos analizados` : "Qué hace cada animal en los videos";
    // Cerrada la ventana, el avance se sigue viendo aquí. Mientras abre el modelo no hay cuenta: la barra solo se mueve.
    const loading = !C.running && C.engine && C.engine.bajando, on = !!(C.running && r) || !!loading, bar = $("smCompBar"), pc = !on ? 0 : loading ? (C.engine.paso === "Descargando" ? Math.round(C.engine.avance * 100) : 0) : share();
    $("smCompBtn").classList.toggle("running", on); bar.hidden = !on; bar.classList.toggle("wait", on && !pc); bar.firstChild.style.width = pc ? `${pc}%` : "";
    if (pc) bar.setAttribute("aria-valuenow", pc); else bar.removeAttribute("aria-valuenow");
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
      const was = C.running || (C.engine && C.engine.bajando), before = C.run ? C.run.hechos : 0, look = phase();
      C.run = p.corrida; C.running = p.corriendo; C.engine = p.motor;
      const on = C.running || C.engine.bajando;
      if (C.run && C.run.hechos !== before) { const r = await get("resultados").catch(() => null); if (r) C.videos = r.videos; card(); }
      else if (phase() !== look) card();
      const bar = $("smComp").querySelector(".cp-run");
      if (bar) { bar.firstChild.style.width = `${share()}%`; bar.setAttribute("aria-valuenow", share()); }
      line();
      if (!on) { clearInterval(C.timer); C.timer = null; }
      if ($("compDlg").open) { if (was && !on) await options(); else dialog(); }
      else if (was && !on && C.run && C.run.estado !== "en_curso" && C.seen !== C.run.id) { C.seen = C.run.id; if (C.run.estado === "detenido") toast(ended(C.run)); else tellDone(C.run); }
    }, 1500);
  }
  const share = () => Math.round(((C.run && C.run.avance) || 0) * 100);
  // El aviso se queda hasta que la persona lo cierre: puede estar en otra especie, en otra pestaña o lejos de la pantalla.
  const note = document.createElement("div");
  note.className = "cp-notice"; note.hidden = true; note.setAttribute("role", "status"); document.body.append(note);
  function tellDone(r) {
    const name = (r.video || "").split("/").pop(), good = r.estado === "terminado" && r.hechos;
    if (r.video && good && currentView === "viewSummary" && C.file && C.file.id === r.video) return;             // ya lo está viendo
    note.innerHTML = `<svg aria-hidden="true"><use href="#i-paw"/></svg><span><b>${good ? (r.video ? "Comportamiento listo" : "Análisis de comportamiento listo") : "El análisis no terminó"}</b><small></small></span>
      <button type="button" class="see">${r.video ? (good ? "Ver y confirmar" : "Ver el video") : "Ver lo encontrado"}</button><button type="button" class="x" aria-label="Cerrar aviso" title="Cerrar">✕</button>`;
    note.querySelector("small").textContent = r.video && good ? name : r.video ? `${name}. ${r.mensaje || ""}` : ended(r);
    note.querySelector(".see").hidden = !r.video && !waiting().length;
    note.classList.toggle("bad", !good); note.hidden = false;
    note.querySelector(".see").onclick = () => { note.hidden = true; if (r.video) show(r.video); else { if (currentView !== "viewSummary") showView("viewSummary", true); DO.see(); } };
    note.querySelector(".x").onclick = () => { note.hidden = true; };
  }
  const phase = () => (C.running && C.run ? `${C.run.id} ${C.run.titulo}` : "");
  const ended = (r) => (r.estado === "terminado" ? `Listo: ${r.hechos} ${r.hechos === 1 ? "video analizado" : "videos analizados"}${r.importantes ? `, ${r.importantes} con algo destacado` : ""}. ` : "") + (r.mensaje || "");

  // ------------------------------------------------------------ elegir con qué
  async function options() {
    try {
      C.opts = await get("opciones");
      C.opts.opciones = C.opts.opciones.filter((o) => o.id !== "claude" || o.listo).sort((a, b) => ORDER.indexOf(a.id) - ORDER.indexOf(b.id));      // sin clave, Claude es solo el plan
    } catch (e) { $("compBody").innerHTML = `<p class="camp-err">${esc(e.message)}</p>`; return; }
    const ready = C.opts.opciones.filter((o) => o.listo).map((o) => o.id);
    if (!C.pick) C.pick = store.get("craix.comp.con");
    if (!C.opts.opciones.some((o) => o.id === C.pick)) C.pick = C.pick === "claude" ? "claude_plan" : (ready.includes("local") ? "local" : ready[0] || "local");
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
    if (o.id === "claude_plan") return o.listo ? 30 + o.video.s * count() : null;
    const m = modelOf(o); return m ? m.video.s * count() : null;
  }
  const NAME = { local: "En este equipo", claude_plan: "Claude", claude: "Claude con clave de API", chatgpt: "ChatGPT" }, ORDER = Object.keys(NAME);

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
      if (o.listo && o.memoria < o.memoria_minima) rows.push(`<em>Hay poca memoria libre (${n(o.memoria)} GB; necesita ${o.memoria_minima}). Cierre otros programas y <button type="button" class="linkish" data-do="again">compruebe otra vez</button>.</em>`);
      if (!o.listo) rows.push(o.motor.bajando && o.motor.paso !== "Descargando" ? "Preparando, una sola vez. Tarda cerca de un minuto." : o.motor.bajando ? `<span class="cp-bar"><i style="width:${o.motor.avance * 100}%"></i></span>${esc(o.motor.paso)} ${Math.round(o.motor.avance * 100)} % <button type="button" class="linkish" data-do="cancel">Detener</button>`
        : `${o.motor.error ? `<em>${esc(o.motor.error)}</em><br>` : ""}<button type="button" class="btn soft small" data-do="download">${o.motor.avance > 0.01 ? "Continuar la descarga" : `Descargar (${n(o.motor.gb)} GB, una sola vez)`}</button>`);
    } else if (!o.listo) {
      rows.push(`Usa su suscripción de ${NAME[o.id]}. Se conecta una sola vez.`);
      rows.push(`<button type="button" class="btn soft small" data-do="connect">Conectar ${NAME[o.id]}</button>`);
    } else if (o.id === "claude_plan") {
      rows.push("Las imágenes de los videos se envían a Claude. Empieza solo al pulsar Analizar.");
      rows.push(`<b>≈ ${mins(s)}</b> · usa el cupo de su plan${o.plan ? " " + esc(o.plan[0].toUpperCase() + o.plan.slice(1)) : ""}`);
    } else {
      rows.push("Las imágenes de los videos se envían a " + (o.id === "claude" ? "Claude" : NAME[o.id]) + ".");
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
    if (C.engine) o.opciones.find((x) => x.id === "local").motor = C.engine;
    if (C.running && r) {
      const pc = r.total ? (r.hechos + r.omitidos) / r.total * 100 : 0;
      body.innerHTML = `<p><b>${esc(r.titulo || "Analizando")}</b> · ${r.hechos} de ${r.total}${r.faltan_s !== null ? ` · faltan ${mins(r.faltan_s)}` : ""}</p>
        <span class="cp-bar"><i style="width:${pc}%"></i></span>
        <p class="muted">${NAME[r.opcion]}${r.tokens ? ` · ${n(r.tokens)} tokens` : ""}${r.usd ? ` · US$ ${r.usd.toFixed(2).replace(".", ",")}` : ""}. Puede cerrar esta ventana y seguir trabajando.</p>
        <div class="bulk-actions"><button type="button" class="btn ghost" data-do="stop">Detener</button></div>`;
      return;
    }
    const w = waiting().length, left = o.pendientes.length, chosen = o.opciones.find((x) => x.id === C.pick) || o.opciones[0];
    const end = r && r.estado !== "en_curso" && !(r.mensaje || "").startsWith("Hay poca memoria") ? `<div class="cp-end ${r.estado}">${esc(ended(r))}</div>` : "";
    const see = w ? `<button type="button" class="btn ${left ? "ghost" : "primary"}" data-do="see">Ver lo encontrado (${w})</button>` : "";
    const notes = [o.sin_confirmar ? `${n(o.sin_confirmar)} ${o.sin_confirmar === 1 ? "video espera" : "videos esperan"} que usted confirme la especie en «Identificar especies».` : "", o.fotos ? "Las fotos no se analizan." : ""].filter(Boolean).join(" ");
    if (!left) {
      body.innerHTML = `${end}<p>${o.analizados ? "Todos los videos con especie confirmada ya están analizados." : "Todavía no hay videos con la especie confirmada por una persona."}</p>
        <p class="muted">${notes}</p><div class="bulk-actions">${see}${o.analizados ? `<a class="btn ghost" href="${csv()}">Descargar tabla</a>` : ""}</div>`;
      return;
    }
    body.innerHTML = `${end}<p><b>${n(left)} ${left === 1 ? "video" : "videos"}</b> con especie confirmada por analizar. <span class="muted">${notes}</span></p>
      <div class="cp-kind"><p><b>Esta es una mirada rápida, para muchos videos.</b> La IA ve unos pocos cuadros de cada uno: sirve para encontrar los interesantes, pero puede pasar por alto detalles o equivocarse.</p>
        <p><b>¿Solo un video?</b> Ábralo en Resumen y pulse <b>Analizar este video</b>.</p>
        <p><b>¿Necesita detalle?</b> Abra el video en Resumen y pulse <b>Análisis detallado con INGA</b>. Lo mira por partes y deja el resultado en la tarjeta del video para que usted lo confirme; tarda más y usa tokens.</p></div>
      <div class="cp-opts" role="radiogroup" aria-label="Con qué analizar">${o.opciones.map(option).join("")}</div>
      ${left > TRY ? `<label class="cp-few"><input type="checkbox" data-few${C.few ? " checked" : ""}> Probar primero con ${TRY} videos</label>` : ""}
      <p class="muted">Lo que diga la IA es una sugerencia: usted la confirma o la corrige.</p>
      <div class="bulk-actions">${see}<button type="button" class="btn primary" data-do="start"${chosen.listo ? "" : " disabled"}>Analizar ${n(count())} ${count() === 1 ? "video" : "videos"}</button></div>`;
  }
  const csv = () => `/api/comportamiento/tabla.csv?carpeta=${encodeURIComponent(folder())}`;

  const DO = {
    async start() { store.set("craix.comp.con", C.pick); const o = C.opts.opciones.find((x) => x.id === C.pick);
      const ask = { opcion: C.pick, modelo: (modelOf(o) || { id: "" }).id, ids: C.few ? C.opts.pendientes.slice(0, TRY) : null };
      try { C.run = await post("iniciar", ask); }
      catch (e) {
        if (!e.message.includes("CONVERSACION_ABIERTA")) throw e;
        if (!confirm("Hay una conversación con Claude abierta en INGA. ¿Cerrarla para analizar? Queda guardada en el historial.")) { dialog(); return; }
        C.run = await post("iniciar", { ...ask, cerrar: true });
      }
      C.running = true; C.few = false; line(); dialog(); watch(); },
    async again() { await options(); },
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
    if (f !== undefined) { if (!f || !C.file || f.id !== C.file.id) C.edit = C.del = null; C.file = f; }
    else if (C.edit && document.activeElement && ["cpText", "cpMore"].includes(document.activeElement.id)) return;       // no se interrumpe a quien escribe
    const box = $("smComp"), r = C.file && C.videos[C.file.id], ed = C.edit;
    const mine = C.running && C.run && C.file && C.run.video === C.file.id, ok = C.file && known(C.file);
    const busy = `<div class="cp-busy" role="status"><span class="spinner"></span>${esc(mine && /^Mirando/.test(C.run.titulo) ? "Mirando el video…" : mine && C.run.titulo.startsWith("En pausa") ? C.run.titulo : "Abriendo el análisis…")}<button type="button" class="btn ghost small" data-act="halt">Detener</button></div><span class="cp-bar cp-run" role="progressbar" aria-label="Avance del análisis" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${share()}"><i style="width:${share()}%"></i></span>`;
    const deep = `<div class="cp-more"><button type="button" class="linkish cp-deep" data-act="deep" title="INGA mira este video por partes. Usted revisa el mensaje antes de enviarlo.">Análisis detallado con INGA</button><button type="button" class="cp-q" data-act="why" aria-label="¿Qué es el análisis detallado?" aria-expanded="${!!C.why}" title="¿Qué es esto?">?</button></div>${C.why ? `<p class="cp-why">Si la descripción no le convence, INGA puede mirar este video por partes y hacer un análisis más profundo. Lo deja aquí como sugerencia y usted lo confirma o lo corrige. Es más costoso: tarda más, gasta tokens y envía imágenes a la IA conectada.</p>` : ""}`;
    box.hidden = !r && !(C.file && C.file.kind === "video");
    box.classList.toggle("editing", !!(r && ed));
    if (box.hidden) return;
    if (!r) { box.innerHTML = `<div class="cp-head"><b>Comportamiento</b><span class="muted">${mine ? "" : "Sin analizar"}</span></div>${mine ? busy
      : ok ? `<button type="button" class="btn primary small" data-act="one">Analizar este video</button><p class="muted cp-note">Mirada rápida en este equipo. Gratis.</p>`
      : `<p class="muted cp-note">Verifique la especie para poder analizarlo.</p>`}${deep}`; return; }
    const again = mine ? busy : ok && !(sugBy(r) === "agente") ? `<button type="button" class="linkish cp-again" data-act="one" title="Mirada rápida en este equipo. Gratis.">Analizar otra vez</button>` : "";
    const secs = (r.movimiento || {}).segundos, sug = r.estado === "sugerido";
    const tag = (k) => `<span class="cp-chip on${C.key.includes(k) ? " key" : ""}">${esc(C.names[k])}</span>`;
    const detail = (x) => (x.detalle ? `<details class="cp-det"${sug || x === r.nueva ? " open" : ""}><summary>Detalle por momentos</summary><p>${esc(x.detalle)}</p></details>` : "");
    const pick = (k) => { const yes = ed.on.includes(k); return `<button type="button" class="cp-chip pick${yes ? " on" : ""}" data-k="${k}" aria-pressed="${yes}">${esc(C.names[k])}</button>`; };
    box.innerHTML = `<div class="cp-head"><b>Comportamiento</b><span class="st ${sug ? "pendiente" : "aprobado"}">${sug ? (r.proveedor === "agente" ? "Sugerido por INGA" : "Sugerido por la IA") : `${r.estado === "corregido" ? "Corregido" : "Confirmado"}${r.persona ? " por " + esc(r.persona) : ""}`}</span></div>`
      + (ed ? `<p class="muted">Marque lo que hace el animal y desmarque lo que no.</p>
      <div class="cp-chips">${Object.keys(C.names).map(pick).join("")}</div>
      <label class="cp-text">Descripción<textarea id="cpText" rows="3" maxlength="300">${esc(ed.text)}</textarea></label>
      ${r.detalle ? `<label class="cp-text">Detalle por momentos<textarea id="cpMore" rows="6" maxlength="2000">${esc(ed.more)}</textarea></label>` : ""}
      <div class="cp-acts"><button type="button" class="btn primary small" data-act="save">Guardar</button><button type="button" class="btn ghost small" data-act="cancel">Cancelar</button></div>`
      : `<div class="cp-chips">${r.conductas.map(tag).join("") || `<span class="muted">Sin conductas marcadas.</span>`}</div>
      <p>${esc(r.que_se_ve)}${secs ? ` <span class="muted">A la vista ${String(secs).replace(".", ",")} s.</span>` : ""}</p>${detail(r)}`
      + (C.del ? `<p>¿Eliminar este análisis? El video no se borra y podrá analizarse otra vez.</p>
      <div class="cp-acts"><button type="button" class="btn ghost small cp-del" data-act="remove">Sí, eliminar</button><button type="button" class="btn ghost small" data-act="cancel">Cancelar</button></div>`
      : r.nueva ? `<div class="cp-new"><b>${r.nueva.proveedor === "agente" ? "INGA" : "La IA"} hizo otro análisis</b><div class="cp-chips">${r.nueva.conductas.map(tag).join("") || `<span class="muted">Sin conductas marcadas.</span>`}</div>
      <p>${esc(r.nueva.que_se_ve)}</p>${detail(r.nueva)}<div class="cp-acts"><button type="button" class="btn primary small" data-act="use">Usar este</button><button type="button" class="btn ghost small" data-act="keep">Conservar el anterior</button></div></div>`
      : `<div class="cp-acts">${sug ? `<button type="button" class="btn primary small" data-act="save">Confirmar</button>` : ""}<button type="button" class="btn ghost small" data-act="edit">Corregir</button><button type="button" class="btn ghost small cp-del" data-act="ask">Eliminar</button></div>${again}${deep}`));
  }
  // Análisis a fondo de un solo video: se deja escrito el pedido al agente y la persona decide si lo envía (gasta tokens).
  const sugBy = (r) => (r.estado === "sugerido" ? r.proveedor : "");
  async function one(b) {                                    // solo este video, con la IA de este equipo
    const id = C.file.id;
    if (C.engine && C.engine.bajando && C.engine.paso !== "Descargando") { toast("crAIX está preparando el análisis, una sola vez. Inténtelo en un minuto."); return watch(); }
    if (C.engine && !C.engine.listo) { C.pick = "local"; toast("Primero descargue el análisis en este equipo. Es una sola vez."); return open(); }
    b.disabled = true;
    try { C.run = await post("iniciar", { opcion: "local", video: id }); note.hidden = true; C.running = true; line(); card(); watch(); }
    catch (e) { b.disabled = false; toast(e.message, true); }
  }
  const known = (f) => (f.animals || []).every((a) => ["aceptado", "corregido"].includes(a.status));
  const deepen = (f) => window.craixAgente.escribir(`Analice a fondo el comportamiento en el video ${f.name} (id: ${f.id}). Mírelo completo, por tramos, y de cerca donde haga falta. `
    + "Diga qué hace el animal y en qué segundo, qué es seguro y qué es dudoso. "
    + (known(f) ? "Al terminar, guárdelo como sugerencia en la tarjeta Comportamiento; yo lo confirmo. No cambie nada más." : "No cambie nada: la especie todavía no está verificada.")
    + (window.craixIdioma && craixIdioma.codigo !== "es" ? ` Escriba el análisis en ${craixIdioma.nombres[craixIdioma.codigo]}.` : ""));
  $("smComp").addEventListener("input", (e) => { if (e.target.id === "cpText" && C.edit) C.edit.text = e.target.value; if (e.target.id === "cpMore" && C.edit) C.edit.more = e.target.value; });
  $("smComp").addEventListener("click", async (e) => {
    const b = e.target.closest("button"), r = C.file && C.videos[C.file.id];
    if (!b) return;
    if (b.dataset.act === "deep") return deepen(C.file);
    if (b.dataset.act === "one") return one(b);
    if (b.dataset.act === "halt") { b.disabled = true; b.textContent = "Deteniendo…"; try { await post("detener"); } catch (err) { toast(err.message, true); } return; }
    if (b.dataset.act === "why") { C.why = !C.why; card(); const q = $("smComp").querySelector(".cp-q"); q.focus(); const y = $("smComp").querySelector(".cp-why"); if (y) y.scrollIntoView({ block: "nearest" }); return; }
    if (!r) return;
    const k = b.dataset.k, act = b.dataset.act, focus = (s) => { const x = $("smComp").querySelector(s); if (x) x.focus(); };
    if (k) { C.edit.past.push(C.edit.on); C.edit.ahead = []; C.edit.on = C.edit.on.includes(k) ? C.edit.on.filter((x) => x !== k) : [...C.edit.on, k]; card(); return focus(`[data-k="${k}"]`); }
    if (act === "edit") { C.edit = { version: r.version, on: [...r.conductas], text: r.que_se_ve, more: r.detalle || "", past: [], ahead: [] }; card(); return focus("[data-k]"); }
    if (act === "ask") { C.del = true; card(); return focus('[data-act="cancel"]'); }
    if (act === "cancel") { C.edit = C.del = null; card(); return focus('[data-act="edit"]'); }
    const who = window.summaryView.reviewer(); if (!who) return;
    const id = C.file.id, where = folder(), next = window.summaryView.after(id), ed = C.edit;
    b.disabled = true;
    try {
      const said = act === "use" || act === "keep" ? await post("elegir", { id, persona: who, usar: act === "use", seen: r.version })
        : act === "remove" ? await post("eliminar", { id, persona: who, seen: r.version })
        : await post("decidir", { id, persona: who, conductas: ed ? ed.on : null, descripcion: ed ? ed.text : null, detalle: ed && r.detalle ? ed.more : null, seen: ed ? ed.version : r.version });
      if (where !== folder()) return;
      if (act === "remove") { delete C.videos[id]; toast("Análisis eliminado. Ctrl+Z lo recupera."); }
      else { C.videos[id] = said; toast(act === "keep" ? "Se conservó el anterior. Ctrl+Z lo deshace." : `${said.estado === "corregido" ? "Corrección guardada" : "Comportamiento confirmado"}. Ctrl+Z lo deshace.`); }
    } catch (err) { b.disabled = false; toast(err.message, true); return; }
    if (C.file && C.file.id === id) C.edit = C.del = null;
    line(); card();
    if ($("smStateFilter").value === "comportamiento") window.summaryView.go(next);      // sigue con el próximo por confirmar
  });

  // Ctrl+Z y Ctrl+Y: mientras se corrige, sobre las etiquetas; si no, sobre la última decisión guardada.
  let moving = false;
  async function undo(again) {
    if (C.edit) {
      const [from, to] = again ? [C.edit.ahead, C.edit.past] : [C.edit.past, C.edit.ahead];
      if (from.length) { to.push(C.edit.on); C.edit.on = from.pop(); card(); }
      return;
    }
    if (moving) return;
    const who = window.summaryView.reviewer(); if (!who) return;
    const where = folder();
    moving = true;
    try {
      const r = await post(again ? "rehacer" : "deshacer", { persona: who });
      if (where !== folder()) return;
      if (r.video) C.videos[r.id] = r.video; else delete C.videos[r.id];
      C.del = null; line(); card(); window.summaryView.go(r.id);
      toast(`Comportamiento: cambio ${again ? "rehecho" : "deshecho"}.`);
    } catch (err) { toast(err.message, true); } finally { moving = false; }
  }
  document.addEventListener("keydown", (e) => {
    if (currentView !== "viewSummary" || !(e.ctrlKey || e.metaKey) || e.altKey || document.querySelector("dialog[open]")) return;
    if (e.target.matches && e.target.matches('textarea, select, [contenteditable], input:not([type="checkbox"])')) return;      // ahí deshace el texto
    const k = e.key.toLowerCase(), again = k === "y" || (k === "z" && e.shiftKey);
    if (again || k === "z") { e.preventDefault(); if (!e.repeat) undo(again); }
  });

  // En «Comportamiento por confirmar», lo destacado va primero.
  async function show(id) {                                  // el aviso de que INGA guardó un análisis
    if (currentView !== "viewSummary") showView("viewSummary", true);
    $("smCameraFilter").value = ""; $("smStateFilter").value = "todos";
    await window.summaryView.refresh(); window.summaryView.go(id); card();
  }
  window.addEventListener("message", (e) => {                 // lo que la persona hace en las decisiones de INGA
    if (e.origin !== location.origin || !e.data) return;
    if (e.data.craix === "comportamiento" && e.data.id) load().then(() => show(String(e.data.id)));
    if (e.data.craix === "cambio" && Object.keys(C.videos).length) load();
  });
  window.craixComp = { load, card, show, waiting: pending, rank: (id) => (important(id) ? 0 : 1) };
})();
