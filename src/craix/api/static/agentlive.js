/* Muestra en la interfaz lo que hace el agente, como si lo hiciera la persona: el procesamiento en vivo en «Procesar», el
   archivo o recorte que está mirando y los cambios aplicados. Consulta a crAIX cada segundo; no usa ninguna IA.
   Lo que la persona le pidió iniciar se abre de una vez. Lo demás no interrumpe: si está usando la pantalla, avisa y pasa cuando ella suelta. */
"use strict";
(function () {
  const QUIET = 7000;                         // ms sin tocar nada antes de mover la pantalla
  let wanted = 0, due = null;                 // wanted: la persona acaba de pedir un proceso; due: etapa en vivo que espera a que suelte la pantalla
  let seq = -1, touched = 0, timer = null, known = "", spKnown = false, misses = 0;
  let follow = store.get("craix.agente.seguir") !== "no";
  const same = (a, b) => String(a || "").replace(/[\\/]+$/, "").replaceAll("/", "\\").toLowerCase() === String(b || "").replace(/[\\/]+$/, "").replaceAll("/", "\\").toLowerCase();
  const short = (p) => String(p).split(/[\\/]/).filter(Boolean).pop() || p;
  ["pointerdown", "keydown", "wheel"].forEach((n) => window.addEventListener(n, () => { touched = Date.now(); }, { passive: true, capture: true }));
  const free = () => follow && Date.now() - touched > QUIET && !document.querySelector("dialog[open]") && !crop.active;

  /* ------------------------------------------------ aviso */
  const bar = document.createElement("div"), text = document.createElement("span"), go = document.createElement("button"), chk = document.createElement("label");
  bar.className = "agent-live"; bar.hidden = true; bar.setAttribute("role", "status");
  go.type = "button"; go.hidden = true;
  const box = document.createElement("input"); box.type = "checkbox"; box.checked = follow;
  chk.append(box, " Seguir en pantalla");
  box.addEventListener("change", () => { follow = box.checked; store.set("craix.agente.seguir", follow ? "si" : "no"); });
  bar.innerHTML = '<svg aria-hidden="true"><use href="#i-inga"/></svg>'; bar.append(text, go, chk); document.body.append(bar);
  let hide = 0;
  function tell(msg, button, action) {
    text.textContent = msg; bar.hidden = false; go.hidden = !button; go.textContent = button || ""; go.onclick = action || null;
    clearTimeout(hide); hide = setTimeout(() => { bar.hidden = true; }, 12000);
  }

  /* Decisiones: solo se piden si un agente trabajó en esta campaña desde que se abrió crAIX. */
  const card = document.createElement("div"), count = $("agentCount"); let later = 0, asked = 0;
  card.className = "agent-ask"; card.hidden = true; card.setAttribute("role", "status");
  card.innerHTML = '<span class="face"><svg aria-hidden="true"><use href="#i-inga"/></svg></span><div><b></b><small>INGA sigue trabajando mientras tanto</small></div><button type="button" class="later">Después</button><button type="button">Revisar</button>';
  document.body.append(card);
  card.querySelector(".later").onclick = () => { later = Infinity; card.hidden = true; };           // no insiste: queda el número en «Agente»
  card.querySelector("button:last-child").onclick = () => { card.hidden = true; window.craixAgente.revisar(); };
  async function ask() {
    const here = $("folderInput").value.trim(); asked = Date.now();
    if (!here) return;
    const r = await fetch("/api/agent/pendientes?carpeta=" + encodeURIComponent(here), { cache: "no-store" }), d = r.ok ? await r.json() : { total: 0 };
    const n = d.activo ? d.total : 0, marks = JSON.stringify(d.propuesto || {});
    if (marks !== JSON.stringify(window.craixPropuesto || {})) { window.craixPropuesto = d.propuesto || {}; if (window.speciesView) window.speciesView.marks(); }      // «Propuesto: …» en cada individuo
    count.hidden = !n; count.textContent = n; if (!n) later = 0;
    card.querySelector("b").textContent = n === 1 ? "1 decisión lo espera" : `${n} decisiones lo esperan`;
    card.hidden = !n || n <= later || window.craixAgente.abierto(); if (!card.hidden) bar.hidden = true;
  }

  async function openFolder(folder) {
    $("folderInput").value = folder;
    await scan(true);
  }
  function watchDetection(folder) {
    logSeq = 0; $("logBox").innerHTML = "";
    showView("viewProcess", true);
    startPolling();
  }

  async function reviewItem(id, second) {
    if (currentView !== "viewReview") { setReviewCat("todos", false); showView("viewReview", true); }
    if (!rv.items.some((i) => i.id === id)) await loadReview(true, { soft: true });
    const it = rv.items.find((i) => i.id === id);
    if (!it || rv.selected === id) return;
    if (!rv.filtered.some((i) => i.id === id)) {
      $("cameraFilter").value = ""; if (it.status !== "pendiente") $("statusFilter").value = "todos";
      setReviewCat("todos", false); applyReviewFilters(id);
    } else selectItem(id, "follow");
    const v = $("rvMedia").querySelector("video");
    if (v && second) v.addEventListener("loadedmetadata", () => { v.currentTime = second; }, { once: true });
  }

  /* Un enlace del agente deja el archivo en pausa en el instante indicado, en la etapa más adelantada en que está: «Resumen» si sus especies ya
     están verificadas; «Identificar», con la especie propuesta en el recuadro, si ya tiene; si no, «Revisar». Con `repaso` no se sale de la fase. */
  window.craixIr = async (d) => {
    touched = Date.now(); if (d.carpeta && !same(d.carpeta, $("folderInput").value.trim())) { await openFolder(d.carpeta); await loadReview(true, { soft: true }); }
    if (!d.repaso && (d.recorte || /\/ROI_/i.test(d.id || "")) && await window.summaryView.visit(d)) return;
    if (window.speciesView && await window.speciesView.visit(d)) return;
    if (!rv.items.length) await loadReview(true, { soft: true });
    const id = String(d.id || "").replaceAll("\\", "/"), low = (x) => String(x).toLowerCase(), file = low(id.split("/").pop());
    const hint = low(id + " " + (d.texto || "")), named = (i) => hint.includes(low(i.camera));
    let frame = d.cuadro;
    const search = () => {
      let it = rv.items.find((i) => i.id === id);
      if (!it) { it = rv.items.find((i) => (i.animals || []).some((a) => a.roi === id)); if (it) frame = it.animals.find((a) => a.roi === id).frame_number; }
      if (it) return it;                            // si no: cambió de carpeta al corregirlo, o el agente escribió solo el nombre
      const all = rv.items.filter((i) => low(i.name) === file);
      return all.find(named) || all[0];
    };
    let it = search();
    if (!it || (it.id !== id && !named(it))) {      // INGA también habla de otras campañas: se abre la que lo tiene
      const now = $("folderInput").value.trim(), other = (await api("/api/archivos/buscar", { method: "POST", body: { nombre: file, texto: hint, mensaje: d.mensaje || "", desde: d.desde || "", en_pantalla: now } }).catch(() => ({}))).lugar;
      if (other && (!it || other.camara_segura)) {
        if (typeof isRunning === "function" && lastJob && isRunning(lastJob.status)) { toast(`Ese archivo es de la campaña «${other.nombre}». Ábrala cuando termine el procesamiento.`, true); return; }
        await openFolder(other.carpeta); await loadReview(true, { soft: true });
        it = search();
        if (it) toast(`Es de otra campaña: abrí «${other.nombre}».`);
      }
    }
    if (!it) { toast(`No encontré ${file} en las campañas de crAIX. Puede que se haya movido.`, true); return; }
    if (it.id !== id && !named(it)) { const n = rv.items.filter((i) => low(i.name) === file).length; if (n > 1) toast(`Hay ${n} archivos con ese nombre. Este es el de ${it.camera}.`); }
    if (d.fase !== "deteccion" && await window.summaryView.visit({ ...d, id: it.id })) return;
    // con especie por verificar: en «Identificar», donde el recuadro dice el animal. Lo que es de detección (o aún no tiene especie) sigue en «Revisar».
    if (!/\/ROI_/i.test(id) && d.fase !== "deteccion" && window.speciesView && await window.speciesView.visitFile(it.id, d)) return;
    const second = d.segundo != null ? d.segundo : frame && it.kind === "video" ? (frame - 1) / (it.fps || 20) : null;
    if (currentView !== "viewReview") showView("viewReview", true);
    if (rv.selected !== it.id) await reviewItem(it.id);
    if (second == null) return;
    // crAIX acomoda el video al cargarlo: se insiste hasta que quede en el instante pedido
    for (let k = 0; k < 20 && rv.selected === it.id; k++) {
      const v = $("rvMedia").querySelector("video");       // la lista puede volver a crear el reproductor al actualizarse
      if (!v) { await new Promise((r) => setTimeout(r, 150)); continue; }
      if (v.readyState && v.paused && Math.abs(v.currentTime - Math.min(second, v.duration || second)) < 0.15 && k > 2) break;
      if (v.readyState) { v.pause(); if (Math.abs(v.currentTime - second) > 0.1) v.currentTime = second; }
      await new Promise((r) => setTimeout(r, 150));
    }
  };
  if (location.hash.startsWith("#ir=")) { try { const d = JSON.parse(decodeURIComponent(location.hash.slice(4))); history.replaceState(null, "", "/"); setTimeout(() => window.craixIr(d), 1500); } catch (e) { /* enlace dañado */ } }

  async function refreshAll() {
    refreshSteps(); scan(true);
    await loadReview(true, { soft: true });
    if (currentView === "viewSpecies" && window.speciesView) await window.speciesView.refresh();
    if (currentView === "viewSummary" && window.summaryView) await window.summaryView.refresh();
    if (currentView === "viewEco" && window.ecoView) window.ecoView.refresh();
    if (currentView === "viewTrace") window.traceView.refresh();
  }

  /* Pasar a la etapa que sigue cuando la actual termina. Se queda quieto si la persona está usando la pantalla. */
  window.craixSigue = (from, to, ms) => {
    const at = Date.now();
    setTimeout(() => {
      if (window.craixRepaso && window.craixRepaso.on) return;
      const step = stepState && stepState[VIEW_STEP[to]];
      if (follow && currentView === from && touched < at && !document.querySelector("dialog[open]") && !crop.active && step && step.unlocked) showView(to, true);
    }, ms);
  };

  /* La pantalla muestra lo mismo que se decide en el panel. Todo pasa por una fila para no saltar de un lado a otro. */
  const pause = (ms) => new Promise((r) => setTimeout(r, ms));
  let line = Promise.resolve(), turn = 0, decision = null;
  const queue = (fn) => { line = line.then(fn).catch(() => {}); return line; };
  const calm = () => follow && !document.querySelector("dialog[open]") && !crop.active;
  async function look(phase, id) {
    if (phase === "especies") {
      if (currentView !== "viewSpecies") { showView("viewSpecies", true); await window.speciesView.refresh(); }
      await window.speciesView.show(id);
    } else await reviewItem(id);
  }
  async function walk(e) {                                 // lo que la IA tiene en la imagen, de a uno, hasta que conteste
    const mine = turn;
    for (const id of e.ids || []) { if (mine !== turn || !free()) return; await look(e.fase, id); await pause(1500); }
  }
  /* Lo aprobado se actualiza todo de una vez y se abre solo lo último: recorrer 98 recortes dejaba la pantalla atrasada. Si llegan
     más cambios mientras tanto, se juntan en una sola actualización. */
  let news = [], waiting = false;
  function land(events) { news.push(...events); if (!waiting) { waiting = true; queue(settle); } }
  async function settle() {
    const all = news; news = []; waiting = false;
    const act = all.filter((e) => e.accion).pop(), rows = all.filter((e) => !e.accion), e = rows[rows.length - 1];
    await refreshAll();
    if (act) {
      if (window.speciesView && window.speciesView.config) window.speciesView.config();        // país o umbral
      if (window.craixSensibilidad) window.craixSensibilidad();
      tell(act.estado === "deshecha" ? `Se deshizo: ${act.accion}` : `✓ ${act.accion}`);
    }
    if (e) {
      const n = rows.reduce((s, r) => s + (r.estado === "aplicada" ? r.total || 0 : 0), 0), one = rows.every((r) => r.nombre === e.nombre), crops = rows.every((r) => r.fase === "especies");
      if (!n) tell("Se aplicaron cambios en la campaña.");
      else if (crops) tell(`✓ ${n === 1 ? "1 recorte" : n + " recortes"}${one && e.nombre ? ": " + e.nombre : n === 1 ? " actualizado" : " actualizados"}`);
      else tell(`✓ ${n === 1 ? "1 archivo actualizado" : n + (rows.some((r) => r.fase === "especies") ? " registros actualizados" : " archivos actualizados")}`);
      const id = e.ids && e.ids[e.ids.length - 1];
      if (id && !waiting && currentView !== "viewSummary" && calm() && (e.persona || free())) { await look(e.fase, id); if (decision && !waiting) await pause(900); }      // en el Resumen se ve ahí mismo
    }
    if (decision && !waiting && calm()) await look(decision.fase, decision.id);
  }
  window.addEventListener("message", (e) => {
    if (e.origin !== location.origin || !e.data) return;
    if (e.data.craix === "decision") {                     // la propuesta que la persona tiene abierta en el panel
      decision = e.data.id ? e.data : null; turn++;
      if (decision && calm()) queue(async () => { if (decision === e.data) await look(decision.fase, decision.id); });
    } else if (e.data.craix === "cambio") { clearTimeout(timer); tick(); }
  });

  const stage = async (e) => (await window.summaryView.visit({ id: e.id, segundo: e.segundo, cuadro: e.cuadro }, false)) || reviewItem(e.id, e.segundo);
  async function handle(events) {
    const project = events.filter((e) => e.tipo === "proyecto").pop();
    if (project && !same(project.carpeta, $("folderInput").value.trim())) {
      if (free()) { await openFolder(project.carpeta); tell(`INGA abrió la campaña «${short(project.carpeta)}»`); }
      else tell(`INGA trabaja en «${short(project.carpeta)}»`, "Abrirla", () => openFolder(project.carpeta));
    }
    const mine = events.filter((e) => same(e.carpeta, $("folderInput").value.trim()));
    const file = mine.filter((e) => e.tipo === "archivo_creado").pop();
    if (file) tell(`Archivo listo para descargar en el panel de INGA: ${file.nombre.split("/").pop()}`);
    const seen = mine.filter((e) => e.tipo === "comportamiento").pop();
    if (seen) { await window.craixComp.load(); tell(`Análisis guardado como sugerencia: ${seen.nombre}`, "Ver y confirmar", () => window.craixComp.show(seen.id)); }
    const dark = events.filter((e) => e.tipo === "tema").pop(), view = mine.filter((e) => e.tipo === "ver").pop();
    if (events.some((e) => e.tipo === "idioma" && e.idioma !== window.craixIdioma.codigo)) { setTimeout(() => location.reload(), 1200); return; }
    if (events.some((e) => e.tipo === "plantilla")) { window.craixPlantilla.refresh(); toast("INGA cambió la plantilla de informes."); }
    if (dark && document.documentElement.getAttribute("data-theme") !== dark.tema) $("themeBtn").click();
    if (view && currentView !== view.vista) queue(() => showView(view.vista));      // lo pidió la persona: respeta las etapas bloqueadas
    const begun = mine.filter((e) => e.tipo === "inicio").pop();
    if (begun) { wanted = Date.now(); if (calm() && ["deteccion", "campana", "reanalisis"].includes(begun.clase) && currentView !== "viewProcess") showView("viewProcess", true); }
    const fresh = mine.filter((e) => e.tipo === "cambio");
    if (mine.length) turn++;
    if (fresh.length) land(fresh);
    const last = mine.filter((e) => ["archivo", "recorte", "mosaico", "propuesta"].includes(e.tipo)).pop();
    if (!last || seen) return;
    if (last.tipo === "archivo" && last.id) {
      tell(`INGA mira ${short(last.id)}`, free() ? "" : "Ver", () => stage(last));
      if (free()) await stage(last);
    } else if (last.tipo === "recorte" && last.id) {
      tell(last.total > 1 ? `INGA compara ${last.total} recortes` : `INGA mira el recorte ${short(last.id)}`);
      if (free()) { if (currentView !== "viewSpecies") showView("viewSpecies", true); await window.speciesView.show(last.id); }
    } else if (last.tipo === "mosaico") { tell(`INGA mira ${last.representan} ${last.fase === "especies" ? "recorte(s)" : "archivo(s)"} en una sola imagen`); queue(() => walk(last)); }
    else if (last.tipo === "propuesta") bar.hidden = true;
  }

  let ticking = false;
  async function tick() {
    if (ticking) return;
    ticking = true;
    if (!document.hidden) {
      try {
        const r = await fetch("/api/actividad?desde=" + seq, { cache: "no-store" });
        if (r.status === 404) return;             /* sin soltar el turno: no se vuelve a consultar */                  // crAIX abierto con una versión anterior
        const a = await r.json();
        misses = 0;
        if (seq >= 0 && a.seq < seq) seq = -1; else { const ev = a.eventos; seq = a.seq; if (ev.length) await handle(ev); }
        await jobs(a);
        if (Date.now() - asked > 4000) await ask();
      } catch (e) { misses++; }
    }
    ticking = false; clearTimeout(timer);
    timer = setTimeout(tick, misses > 3 ? 5000 : 1000);
  }

  const now = () => free() || (calm() && Date.now() - wanted < 90000);          // cargar el modelo puede tardar
  async function jobs(a) {
    const d = a.deteccion, s = a.especies, here = $("folderInput").value.trim();
    if (!d && !s) due = null;
    if (due && free()) { const show = due; due = null; show(); }
    if (d && d.id !== known) {
      // Un trabajo que esta página no inició: lo pidió un agente (o se abrió en otra pestaña).
      const started = pollTimer !== null;
      known = d.id;
      if (!started) {
        if (!here) await openFolder(d.carpeta);
        if (same(d.carpeta, $("folderInput").value.trim())) {
          if (now() || currentView === "viewProcess") { watchDetection(); tell("INGA está procesando: véalo en vivo"); wanted = 0; }
          else { logSeq = 0; startPolling(); due = () => showView("viewProcess", true); tell("INGA está procesando esta campaña", "Ver en vivo", () => { due = null; watchDetection(); }); }
        } else tell(`INGA procesa «${short(d.carpeta)}»`, "Abrir y ver", async () => { await openFolder(d.carpeta); watchDetection(); });
      }
    } else if (!d) known = "";
    if (s && !spKnown) {
      spKnown = true;
      if (same(s.carpeta, here) && window.speciesView) {
        const show = () => { due = null; showView("viewSpecies", true); };
        if (currentView === "viewSpecies") window.speciesView.refresh(); else if (now()) { show(); wanted = 0; } else due = show;
        tell("INGA está identificando especies", currentView === "viewSpecies" ? "" : "Ver", show);
      }
    } else if (!s && spKnown) { spKnown = false; if (currentView !== "viewSpecies") refreshSteps(); }
  }
  tick();
})();
