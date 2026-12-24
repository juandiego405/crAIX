// crAIX - Analitica: tiempo humano (cronometro en la cabecera) y ahorro estimado de trabajo humano (Resumen)
(() => {
  const A = { tab: "precision", view: null, res: null, time: null, lastAct: Date.now(), resuming: false, filters: {},
    draft: null, detail: "completado", editId: null };
  const folder = () => $("folderInput").value.trim();
  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const nf = (x, d = 0) => Number(x || 0).toLocaleString("es-CO", { minimumFractionDigits: d, maximumFractionDigits: d });
  const hrs = (s) => (s === null || s === undefined ? "—" : `${nf(s / 3600, 2)} h`);
  const hms = (s) => {
    s = Math.max(0, Math.round(s || 0));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}`;
  };
  const dur = (s) => (s >= 3600 ? `${nf(s / 3600, 2)} h` : s >= 60 ? `${nf(s / 60, 1)} min` : `${nf(s, 0)} s`);
  const when = (t) => (t ? new Date(t * 1000).toLocaleString("es-CO", { dateStyle: "short", timeStyle: "short" }) : "—");
  const localInput = (t) => {
    if (!t) return "";
    const d = new Date(t * 1000), p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  const fromInput = (v) => (v ? new Date(v).getTime() / 1000 : null);
  const who = () => (store.get("craix.reviewer") || "").trim();

  // =============================================================== TIEMPO HUMANO
  const ACT_OF_VIEW = { viewProcess: "preparacion", viewReview: "revision", viewSpecies: "identificacion", viewSummary: "registro" };
  const open = (s) => ["activa", "pausada", "auto_pausada"].includes(s.estado);
  const SHORT = { preparacion: "Preparación", revision: "Revisión", identificacion: "Identificación", registro: "Registro" };
  const hour = (t) => new Date(t * 1000).toLocaleTimeString("es-CO", { hour: "2-digit", minute: "2-digit" });

  function mine() {
    if (!A.time) return null;
    const me = who().toLowerCase();
    const list = A.time.sesiones.filter((s) => open(s) && (!me || s.persona.toLowerCase() === me));
    return list[list.length - 1] || null;
  }
  function sessionSeconds(s) {
    const now = Date.now() / 1000;
    return s.intervalos.reduce((n, [a, b]) => n + ((b ?? (s.estado === "activa" ? now : (s.ultimo_aviso || a))) - a), 0);
  }

  async function loadTime() {
    if (!folder()) { A.time = null; renderChip(); return; }
    try { A.time = await api(`/api/time?data_folder=${encodeURIComponent(folder())}`); } catch (e) { A.time = null; }
    renderChip();
    if ($("timeDlg").open) renderTimeDlg();
  }

  async function act(action, body = {}) {
    try {
      A.time = await api(`/api/time/${action}`, { method: "POST", body: { data_folder: folder(), ...body } });
      renderChip();
      if ($("timeDlg").open) renderTimeDlg();
      if (A.tab === "ahorro" && $("viewSummary").classList.contains("impact-on")) loadSavings();
      return true;
    } catch (e) { toast(e.message, true); return false; }
  }

  function renderChip() {
    const chip = $("timeChip"), s = mine();
    chip.classList.toggle("on", !!s && s.estado === "activa");
    chip.classList.toggle("paused", !!s && s.estado !== "activa");
    const label = s ? SHORT[s.actividad] || "" : "";
    $("timeChipTxt").textContent = !folder() ? "Tiempo humano"
      : !s ? "Tiempo humano" : s.estado === "activa" ? `${hms(sessionSeconds(s))} · ${label}`
      : `${hms(sessionSeconds(s))} · en pausa`;
    chip.title = s ? (s.estado === "auto_pausada" ? "Sesión en pausa por inactividad: se reanuda sola al seguir trabajando"
      : s.estado === "pausada" ? "Sesión en pausa" : "Cronometrando el tiempo humano (clic para ver o corregir)")
      : "Registrar el tiempo humano dedicado a esta carpeta";
  }
  setInterval(() => { const s = mine(); if (s && s.estado === "activa") renderChip(); }, 1000);

  // Solo tiempo activo: aviso al servidor cada minuto mientras haya interaccion reciente; una pausa
  // automatica por inactividad se reanuda sola al volver a trabajar (una pausa manual, no).
  ["pointerdown", "keydown", "wheel", "mousemove"].forEach((ev) => document.addEventListener(ev, () => {
    A.lastAct = Date.now();
    const s = mine();
    if (s && s.estado === "auto_pausada" && !A.resuming) {
      A.resuming = true;
      act("resume", { id: s.id }).then((ok) => { A.resuming = false; if (ok) toast("Sesión reanudada: volviste a trabajar."); });
    }
  }, { passive: true }));
  setInterval(() => {
    const s = mine();
    if (s && s.estado === "activa" && Date.now() - A.lastAct < 150000) {
      api("/api/time/ping", { method: "POST", body: { data_folder: folder(), id: s.id } })
        .then((t) => { A.time = t; renderChip(); }).catch(() => {});
    }
  }, 60000);
  setInterval(loadTime, 30000);

  function renderTimeDlg() {
    const t = A.time;
    const s = mine();
    const acts = (t && t.actividades) || {};
    $("tdFolder").textContent = folder() || "—";
    if (!$("tdWho").value) $("tdWho").value = who();
    if (!$("tdAct").options.length) {
      $("tdAct").innerHTML = Object.entries(acts).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
      $("tdManAct").innerHTML = $("tdAct").innerHTML;
    }
    if (!s) $("tdAct").value = ACT_OF_VIEW[currentView] || "revision";
    else $("tdAct").value = s.actividad;
    $("tdStart").hidden = !!s;
    $("tdPause").hidden = !s || s.estado !== "activa";
    $("tdResume").hidden = !s || s.estado === "activa";
    $("tdFinish").hidden = !s;
    $("tdState").innerHTML = !folder() ? "Elija la carpeta madre en «Procesar»."
      : !s ? "Sin sesión abierta." : s.estado === "activa" ? `<b>Cronometrando</b> · ${hms(sessionSeconds(s))}`
      : s.estado === "auto_pausada" ? `<b>En pausa por inactividad</b> · se reanuda sola al seguir trabajando`
      : `<b>En pausa</b> · ${hms(sessionSeconds(s))}`;
    if (!t) { $("tdTotals").innerHTML = ""; $("tdList").innerHTML = ""; $("tdRuns").innerHTML = ""; return; }
    const tot = t.totales;
    $("tdTotals").innerHTML = `<div class="td-total"><b>${tot.total_s ? hrs(tot.total_s) : "Tiempo humano no registrado"}</b>
      <span>horas-persona registradas${tot.solapado_s ? ` · ${dur(tot.solapado_s)} simultáneos de una misma persona contados una vez` : ""}</span></div>
      <div class="td-split">${Object.entries(tot.por_persona).map(([p, v]) => `<span>${esc(p)}: <b>${dur(v)}</b></span>`).join("")}</div>
      <div class="td-split">${Object.entries(tot.por_actividad).filter(([, v]) => v).map(([k, v]) => `<span>${esc(acts[k])}: <b>${dur(v)}</b></span>`).join("")}</div>`;
    const list = [...t.sesiones].reverse();
    $("tdList").innerHTML = list.length ? list.map((x) => A.editId === x.id ? editRow(x, acts) : `
      <li data-id="${x.id}">
        <div class="td-main"><b>${esc(x.persona)}</b> · ${esc(acts[x.actividad] || x.actividad)}
          <span class="td-tag ${x.origen}">${x.origen === "manual" ? "fuera de la app" : "cronómetro"}</span>
          ${open(x) ? `<span class="td-tag td-live">${x.estado === "activa" ? "en curso" : "en pausa"}</span>` : ""}
          ${x.ediciones && x.ediciones.length ? `<span class="td-tag">corregida</span>` : ""}</div>
        <div class="td-iv">${x.intervalos.map(([a, b]) => `${when(a)} → ${b ? hour(b) : "…"}`).join(" · ")}${x.nota ? ` · <i>${esc(x.nota)}</i>` : ""}</div>
        <span class="td-dur">${dur(sessionSeconds(x))}</span>
        <span class="td-act"><button type="button" class="btn ghost small" data-edit="${x.id}">Corregir</button>
          <button type="button" class="btn ghost small" data-del="${x.id}" title="Borrar la sesión">✕</button></span>
      </li>`).join("") : `<li class="td-empty">Aún no hay sesiones en esta carpeta.</li>`;
    $("tdRuns").innerHTML = t.procesamiento.length ? t.procesamiento.map((r) =>
      `<li><b>${esc(r.etapa)}</b> · ${when(r.inicio)} · ${dur(r.segundos)} · ${nf(r.archivos)} ${r.etapa.includes("3") ? "recortes" : "archivos"} · ${esc(r.camaras.join(", "))}${r.estado !== "terminado" ? ` · ${esc(r.estado)}` : ""}</li>`).join("")
      : `<li class="td-empty">Sin corridas registradas (se registran desde esta versión de crAIX).</li>`;
  }

  function editRow(x, acts) {
    return `<li class="td-edit" data-id="${x.id}">
      <div class="td-edit-grid">
        <label>Persona<input class="rv-input" data-f="persona" value="${esc(x.persona)}"></label>
        <label>Actividad<select class="rv-input" data-f="actividad">${Object.entries(acts).map(([k, v]) => `<option value="${k}" ${k === x.actividad ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
        <label class="wide">Nota<input class="rv-input" data-f="nota" value="${esc(x.nota || "")}"></label>
      </div>
      <div class="td-ivs">${x.intervalos.map(([a, b], i) => `<div class="td-ivrow" data-i="${i}">
        <input type="datetime-local" class="rv-input" data-f="a" value="${localInput(a)}"> →
        <input type="datetime-local" class="rv-input" data-f="b" value="${localInput(b)}" ${b ? "" : 'placeholder="abierto"'}>
        <button type="button" class="btn ghost small" data-rmiv="${i}" ${x.intervalos.length < 2 ? "disabled" : ""}>Quitar</button></div>`).join("")}</div>
      <div class="td-edit-act"><button type="button" class="btn soft small" data-cancel>Cancelar</button>
        <button type="button" class="btn approve small" data-save="${x.id}">Guardar corrección</button></div>
    </li>`;
  }

  $("timeChip").addEventListener("click", async () => {
    if (!folder()) { toast("Elija primero la carpeta madre en «Procesar».", true); return; }
    $("tdWho").value = who();
    await loadTime();
    const now = new Date(), p = (n) => String(n).padStart(2, "0");
    $("tdManDate").value = `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
    $("tdManWho").value = who();
    renderTimeDlg();
    $("timeDlg").showModal();
  });
  $("tdClose").addEventListener("click", () => $("timeDlg").close());
  $("tdStart").addEventListener("click", () => {
    const p = $("tdWho").value.trim();
    if (!p) { $("tdWho").focus(); toast("Escriba el nombre de la persona.", true); return; }
    store.set("craix.reviewer", p);
    A.lastAct = Date.now();
    act("start", { persona: p, actividad: $("tdAct").value });
  });
  $("tdAct").addEventListener("change", () => {     // cambiar de actividad con la sesion abierta: empieza otra
    const s = mine();
    if (s && s.actividad !== $("tdAct").value) act("start", { persona: s.persona, actividad: $("tdAct").value });
  });
  $("tdPause").addEventListener("click", () => { const s = mine(); if (s) act("pause", { id: s.id }); });
  $("tdResume").addEventListener("click", () => { const s = mine(); if (s) act("resume", { id: s.id }); });
  $("tdFinish").addEventListener("click", () => { const s = mine(); if (s) act("finish", { id: s.id }); });
  $("tdManAdd").addEventListener("click", async () => {
    const d = $("tdManDate").value, a = $("tdManFrom").value, b = $("tdManTo").value;
    if (!d || !a || !b) { toast("Indique la fecha y las horas de inicio y fin.", true); return; }
    const ok = await act("manual", { persona: $("tdManWho").value.trim(), actividad: $("tdManAct").value,
      inicio: fromInput(`${d}T${a}`), fin: fromInput(`${d}T${b}`), nota: $("tdManNote").value });
    if (ok) { $("tdManNote").value = ""; toast("Trabajo registrado."); }
  });
  $("tdList").addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.edit) { A.editId = b.dataset.edit; renderTimeDlg(); }
    else if ("cancel" in b.dataset) { A.editId = null; renderTimeDlg(); }
    else if (b.dataset.del) {
      if (!confirm("¿Borrar esta sesión de tiempo humano?")) return;
      act("delete", { id: b.dataset.del });
    } else if (b.dataset.rmiv !== undefined) {
      b.closest(".td-ivrow").remove();
    } else if (b.dataset.save) {
      const li = b.closest("li");
      const ivs = [...li.querySelectorAll(".td-ivrow")].map((r) => [fromInput(r.querySelector('[data-f="a"]').value),
        fromInput(r.querySelector('[data-f="b"]').value)]);
      const ok = await act("edit", { id: b.dataset.save, persona: li.querySelector('[data-f="persona"]').value,
        actividad: li.querySelector('[data-f="actividad"]').value, nota: li.querySelector('[data-f="nota"]').value,
        intervalos: ivs, editor: who() });
      if (ok) { A.editId = null; renderTimeDlg(); toast("Sesión corregida."); }
    }
  });

  // =============================================================== PESTAÑAS DEL PANEL «IMPACTO DE LA IA»
  function showTab(t) {
    A.tab = t;
    $("imTabs").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.t === t));
    $("smImpactBody").hidden = t !== "precision";
    $("imSavings").hidden = t !== "ahorro";
    $("imBaseline").hidden = true;
    $("imMethod").hidden = t !== "metodo";
    if (t === "ahorro") loadSavings();
    if (t === "metodo") renderMethod();
  }
  $("imTabs").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.t)));

  // =============================================================== AHORRO DE TRABAJO
  // Version simple (sin nada que llenar): una persona a mano frente a la misma persona con crAIX.
  // A mano: ver cada video completo + etiquetar a la velocidad manual de [R1] (7,2–28,8 s por archivo).
  // Con crAIX: tiempo humano medido solo de la trazabilidad. Ver analytics/quick.py.
  async function loadSavings() {
    if (!folder()) return;
    const box = $("imSavings");
    if (!A.quick) box.innerHTML = `<p class="muted">Calculando…</p>`;
    try {
      A.quick = await api("/api/analytics/quick", { method: "POST", body: { data_folder: folder() } });
      renderQuick();
    } catch (e) { box.innerHTML = `<p class="muted">${esc(e.message)}</p>`; }
  }

  const pc = (v) => (v === null || v === undefined ? "—" : `${nf(v, Math.abs(v) < 10 ? 1 : 0)} %`.replace("-", "−"));
  const span = (a, b) => (Math.abs(a - b) < 1 ? dur(a) : `${dur(a)} – ${dur(b)}`);

  function quickFormula(q) {
    const sum = `<munder><mo>∑</mo><mtext>videos</mtext></munder>`;
    const v = q && q.archivos;
    const brk = (x, y, d = 0) => M.row(M.mo("["), num(x, d), M.mo(";"), num(y, d), M.mo("]"), M.mt("&#8239;s"));
    return `<div class="fx">
      <div class="fx-line"><span class="fx-n">1</span><div class="fx-body">
        ${M.eq(T("a mano"), M.mo("="), sum, M.sub(M.mi("d"), M.mi("v")), M.mo("+"), M.mi("N"), M.mo("·"), M.sub(M.mi("t"), M.mt("R1")), M.mo("+"),
          M.row(M.mi("C"), M.mo("·"), M.mi("M"), M.mo("+"), M.mi("L"), M.mo("·"), M.mi("K")))}
        ${v ? `<div class="fx-num">${M.eq(T("a mano"), M.mo("="), M.row(num(q.ver_videos_s), M.mt("&#8239;s")), M.mo("+"),
          brk(q.etiquetado_total_s[0], q.etiquetado_total_s[1]), M.mo("+"), brk(q.registro_s[0], q.registro_s[1]), M.mo("="), brk(q.manual_s[0], q.manual_s[1]))}</div>` : ""}
        <p class="fx-txt">Una persona sin herramientas: ve cada video completo una vez (d<sub>v</sub>, su duración real); decide presencia y especie de cada uno de los N archivos a la velocidad manual de [R1] (t<sub>R1</sub> entre 7,2 y 28,8 s); y pasa a la hoja de cálculo cámara, archivo, fecha, hora, presencia y conteo: C campos${v ? ` (${nf(q.registro_campos)})` : ""} con M = 1,35 s de preparación cada uno y L teclas${v ? ` (${nf(q.registro_teclas)})` : ""} a K = 0,20–0,28 s cada una [R5]. La especie no se cuenta dos veces: ya está en t<sub>R1</sub>.</p></div></div>
      <div class="fx-line"><span class="fx-n">2</span><div class="fx-body">
        ${M.eq(T("crAIX"), M.mo("="), M.sub(M.mi("A"), M.mt("rev")), M.mo("·"), M.sub(M.mi("r"), M.mt("rev")), M.mo("+"), M.sub(M.mi("A"), M.mt("esp")), M.mo("·"), M.sub(M.mi("r"), M.mt("esp")))}
        ${v && q.calculable ? `<div class="fx-num">${M.eq(T("crAIX"), M.mo("="), num(q.humano.acciones_revision), M.mo("×"), M.row(num(q.humano.ritmo_revision_s, 1), M.mt("&#8239;s")), M.mo("+"),
          num(q.humano.acciones_especies), M.mo("×"), M.row(num(q.humano.ritmo_especies_s, 1), M.mt("&#8239;s")), M.mo("≈"), M.row(num(q.humano.segundos), M.mt("&#8239;s")))}</div>` : ""}
        <p class="fx-txt">A: acciones efectivas, una por archivo revisado y una por individuo verificado o quitado, aunque se hayan aprobado en bloque (la persona igual los mira); lo deshecho, repetido o de prueba no suma. r: ritmo típico de la persona en cada etapa, la mediana del tiempo entre dos decisiones seguidas sobre archivos distintos (sin ir y volver sobre el mismo ni pausas de más de 5 min). El procesamiento automático no ocupa a la persona y no se suma.</p></div></div>
      <div class="fx-line"><span class="fx-n">3</span><div class="fx-body">
        ${M.eq(M.mt("Ahorro&nbsp;(%)"), M.mo("="), M.row(M.mo("("), M.mn("1"), M.mo("−"), M.frac(T("crAIX"), T("a mano")), M.mo(")")), M.mo("×"), M.mn("100"))}
        ${v && q.calculable ? `<div class="fx-num">${M.eq(M.mt("Ahorro&nbsp;(%)"), M.mo("="), M.row(M.mo("("), M.mn("1"), M.mo("−"), M.frac(M.row(num(q.humano.segundos), M.mt("&#8239;s")), brk(q.manual_s[0], q.manual_s[1])), M.mo(")")), M.mo("×"), M.mn("100"), M.mo("="), M.row(M.mo("["), num(q.ahorro_pct[0], 1), M.mo(";"), num(q.ahorro_pct[1], 1), M.mo("]"), M.mt("&#8239;%")))}</div>` : ""}
        <p class="fx-txt">El extremo bajo usa la persona más rápida a mano (500 imágenes por hora y 0,20 s por tecla); el alto, la más lenta del rango publicado.</p></div></div>
    </div>`;
  }

  const EXTRA = ["Duración, fps y resolución de cada video", "Marca y modelo de la cámara", "Cuadro y segundo exactos de cada individuo",
    "Recuadro de cada animal y su recorte", "Las 5 especies sugeridas con su puntaje", "Revisor, fecha y hora de cada decisión",
    "Qué cambió, de qué a qué y por qué (trazabilidad)", "Archivos movidos a su carpeta con animales / sin animales"];

  function renderQuick() {
    const q = A.quick, box = $("imSavings");
    if (!q.archivos) { box.innerHTML = `<div class="qk-empty"><h3>Todavía no hay archivos revisados</h3><p>El ahorro se calcula con lo que ya pasó por «Revisar».</p></div>`; return; }
    if (!q.calculable) { box.innerHTML = `<div class="qk-empty"><h3>Todavía no hay decisiones registradas</h3><p>En cuanto revises archivos con crAIX, aquí verás el ahorro de tiempo.</p></div>`; return; }
    const [lo, hi] = q.ahorro_pct, [mlo, mhi] = q.manual_s, hm = q.humano, h = hm.segundos, k = q.por_mil;
    const acts = hm.acciones_revision + hm.acciones_especies;
    const pos = lo >= 0;
    const people = (hours) => hours / (20 * 8);         // personas para 10.000 archivos en un mes (20 jornadas de 8 h)
    const p10 = { lo: people(k.manual_h[0] * 10), hi: people(k.manual_h[1] * 10), craix: people(k.craix_h * 10) };
    const ppl = (x) => `${nf(x, 1)} ${x <= 1 ? "persona" : "personas"}`;
    const churn = hm.decisiones_registradas - acts;
    box.innerHTML = `
      <div class="qk-hero ${pos ? "" : "mixed"}">
        <span class="ai-badge"><svg class="ic-ai" viewBox="0 0 24 24"><use href="#i-ai"/></svg></span>
        <div>
          <p class="qk-claim">Con crAIX se estima entre <b class="${lo < 0 ? "neg" : ""}">${pc(lo)}</b> y <b class="${hi < 0 ? "neg" : ""}">${pc(hi)}</b> de ahorro de tiempo humano</p>
          <p class="qk-sub">Una persona haciendo a mano estos <b>${nf(q.archivos)}</b> archivos, hasta dejarlos registrados en una hoja de cálculo, tardaría entre <b>${span(mlo, mhi)}</b>; con crAIX su trabajo efectivo fue de <b>${dur(h)}</b>.</p>
          ${pos ? "" : `<p class="qk-warn">El extremo bajo supone a una persona muy rápida a mano (500 imágenes por hora [R1]). Con pocos archivos el resultado varía mucho.</p>`}
        </div>
      </div>
      <div class="qk-grid">
        <div class="qk-card"><span>A mano · 1 persona</span><b>${span(mlo, mhi)}</b>
          <ul class="qk-parts">
            ${q.videos ? `<li><i>Ver ${nf(q.videos)} video${q.videos === 1 ? "" : "s"} completo${q.videos === 1 ? "" : "s"}</i><em>${dur(q.ver_videos_s)}</em></li>` : ""}
            <li><i>Decidir presencia y especie [R1]</i><em>${span(q.etiquetado_total_s[0], q.etiquetado_total_s[1])}</em></li>
            <li><i>Registrar en Excel ${nf(q.registro_campos)} campos [R5]</i><em>${span(q.registro_s[0], q.registro_s[1])}</em></li>
          </ul></div>
        <div class="qk-card good"><span>Con crAIX · 1 persona</span><b>${dur(h)}</b>
          <ul class="qk-parts">
            <li><i>${nf(acts)} acciones efectivas</i><em>${nf(hm.acciones_revision)} en Revisar · ${nf(hm.acciones_especies)} en Especies</em></li>
            <li><i>Ritmo típico de la persona</i><em>${hm.intervalos_medidos < 3 ? "10 s por acción (por defecto, aún sin medir)" : Math.abs(hm.ritmo_revision_s - hm.ritmo_especies_s) < 0.5 ? `${nf(hm.ritmo_revision_s, 1)} s por acción` : `${nf(hm.ritmo_revision_s, 1)} s en Revisar · ${nf(hm.ritmo_especies_s, 1)} s en Especies`}</em></li>
            ${churn > 0 ? `<li class="dim"><i>No cuentan</i><em>${nf(churn)} registros deshechos, repetidos o de prueba</em></li>` : ""}
          </ul></div>
        <div class="qk-card muted"><span>Procesamiento automático</span><b>${q.procesamiento_s ? dur(q.procesamiento_s) : "—"}</b>
          <small>MegaDetector y SpeciesNet trabajan solos: no ocupan a la persona</small></div>
      </div>
      <div class="qk-scale">
        <h4>Llevado a escala, al ritmo de esta carpeta</h4>
        <div class="qk-scale-row">
          <div><span>Por cada 1.000 archivos</span><b>${nf(k.manual_h[0], 1)}–${nf(k.manual_h[1], 1)} h</b><small>a mano</small><b class="g">${nf(k.craix_h, 1)} h</b><small>con crAIX</small></div>
          <div><span>10.000 archivos en un mes (20 jornadas de 8 h)</span><b>${nf(p10.lo, 1)}–${ppl(p10.hi)}</b><small>a mano</small><b class="g">${ppl(p10.craix)}</b><small>con crAIX</small></div>
        </div>
        <p class="muted small">Proyección lineal con la mezcla de archivos de esta carpeta (videos, imágenes y duraciones) y el ritmo medido de la persona. Sirve para dimensionar cuántas personas haría falta contratar.</p>
      </div>
      <div class="qk-extra"><h4>Además, crAIX deja registrado sin tiempo extra</h4>
        <ul>${EXTRA.map((x) => `<li>${x}</li>`).join("")}</ul>
        <p class="muted small">A mano casi nunca se toman estos datos. No se suman al ahorro: si se contaran, la diferencia sería mayor.</p></div>
      <div class="qk-ref"><b>Como contraste publicado:</b> en Petroni et al. (2024) [R3], revisar las predicciones de un modelo en lugar de etiquetar a mano redujo el tiempo humano un <b>${nf(q.contraste_r3.ahorro_pct, 0)} %</b> (de 12 h 29 min a 4 h 18 min). Es otro estudio, con otras especies y herramientas: se muestra como referencia, no se traslada a crAIX.</div>
      <details class="qk-how"><summary>Cómo se calcula</summary>${quickFormula(q)}
        <p class="muted small">Referencias completas en «Metodología y referencias».</p></details>`;
  }

  function tile(key, label, value, sub, cls = "") {
    return `<button type="button" class="sv-tile ${cls} ${A.detail === key ? "on" : ""}" data-detail="${key}">
      <span class="sv-l">${label}</span><b>${value}</b><small>${sub}</small><span class="sv-more">Ver desglose ›</span></button>`;
  }

  function renderSavings() {
    const r = A.res, d = r.completado, lot = r.lote, h = r.humano, s = r.ahorro;
    const state = { supuesta: "Línea base supuesta, sin calibrar", calibrada: "Línea base calibrada con mediciones propias",
      mixta: "Línea base parcialmente calibrada" }[r.estado_linea_base];
    const filt = A.filters;
    $("imSavings").innerHTML = `
      <div class="sv-head">
        <div><h3>${esc(r.titulo)}</h3>
          <span class="sv-badge ${r.estado_linea_base}">${state}</span>
          <span class="muted"> · línea base versión ${r.linea_base.version} (${esc((r.linea_base.fecha || "").replace("T", " "))})</span></div>
        <div class="sv-filters">
          <select id="svCam" class="rv-input"><option value="">Todas las cámaras</option>${r.camaras.map((c) => `<option ${filt.camara === c ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
          <label>Desde <input type="date" id="svFrom" class="rv-input" value="${esc(filt.desde || "")}"></label>
          <label>Hasta <input type="date" id="svTo" class="rv-input" value="${esc(filt.hasta || "")}"></label>
        </div>
      </div>
      <div class="sv-tiles">
        ${tile("completado", "Archivos completados", nf(d.archivos), `de ${nf(lot.archivos)} archivos · flujo terminado y verificado`)}
        ${tile("manual", "Trabajo manual equivalente", hrs(d.t_manual), `${nf(d.t_manual)} s estimados para lo completado`)}
        ${tile("humano", "Tiempo humano con crAIX", h.registrado ? hrs(h.segundos) : "No registrado",
          h.registrado ? `${nf(h.sesiones)} sesiones · horas-persona` : "Use «Tiempo humano» arriba a la derecha", h.registrado ? "" : "warn")}
        ${tile("ahorro", "Horas-persona ahorradas", s.horas === null ? "No calculable" : hrs(s.horas * 3600),
          s.horas === null ? esc(s.motivo) : "manual equivalente − tiempo humano", s.horas === null ? "warn" : s.horas < 0 ? "neg" : "good")}
        ${tile("porcentaje", "Porcentaje de ahorro", s.porcentaje === null ? "No calculable" : `${nf(s.porcentaje, 1)} %`,
          s.porcentaje === null ? (s.horas === null ? "Falta el tiempo humano" : esc(s.motivo)) : "sobre el trabajo manual equivalente", s.porcentaje === null ? "warn" : s.porcentaje < 0 ? "neg" : "good")}
        ${tile("proceso", "Procesamiento automático", r.procesamiento.corridas ? hrs(r.procesamiento.segundos) : "Sin registro",
          `MegaDetector y SpeciesNet · no es trabajo humano`)}
      </div>
      <div class="sv-lot">Trabajo manual equivalente del <b>lote completo</b>: <b>${hrs(lot.t_manual)}</b>
        (${nf(lot.archivos)} archivos, ${nf(lot.pendientes)} pendientes). Es un potencial: no es ahorro conseguido mientras haya pendientes.</div>
      <div class="sv-detail" id="svDetail">${detailHTML(A.detail)}</div>
      <div class="sv-cols">
        <div class="sv-box"><h4>Escenarios configurables</h4>
          <p class="muted small">Factores sobre la línea base para ver la sensibilidad del resultado. No son intervalos de confianza.</p>
          <table class="sv-table"><thead><tr><th>Escenario</th><th>Factor</th><th>Manual equivalente</th><th>Ahorro</th><th>%</th></tr></thead>
          <tbody>${r.escenarios.map((e) => `<tr><td>${esc(e.nombre)}</td><td>× ${nf(e.factor, 2)}</td><td>${hrs(e.horas_manual * 3600)}</td>
            <td>${e.ahorro_horas === null ? "No calculable" : hrs(e.ahorro_horas * 3600)}</td><td>${e.porcentaje === null ? "—" : `${nf(e.porcentaje, 1)} %`}</td></tr>`).join("")}</tbody></table></div>
        <div class="sv-box"><h4>Avisos</h4><ul class="sv-warn">${r.avisos.map((w) => `<li>${esc(w)}</li>`).join("") || "<li>Sin avisos.</li>"}</ul></div>
      </div>
      <div class="sv-actions">
        <button type="button" class="btn approve" id="svReport"><svg class="ic"><use href="#i-download"/></svg>Guardar reporte (Excel)</button>
        <span class="muted small">Guarda una instantánea de la línea base, los archivos incluidos, el tiempo humano, las referencias y la fórmula.</span>
        <ul class="sv-reports" id="svReports"></ul>
      </div>`;
    const refilter = () => {
      A.filters = { camara: $("svCam").value, desde: $("svFrom").value, hasta: $("svTo").value };
      loadSavings();
    };
    ["svCam", "svFrom", "svTo"].forEach((id) => $(id).addEventListener("change", refilter));
    $("imSavings").onclick = (e) => {
      const t = e.target.closest("[data-time]");
      if (!t) return;
      $("timeChip").click();
      setTimeout(() => {
        if (t.dataset.time === "manual") { const h = $("tdManualHead"); if (h) h.scrollIntoView({ block: "start", behavior: "smooth" }); }
        else { const b = $("tdStart"); if (b && !b.hidden) b.focus(); }
      }, 350);
    };
    $("imSavings").querySelectorAll("[data-detail]").forEach((b) => b.addEventListener("click", () => {
      A.detail = b.dataset.detail;
      $("imSavings").querySelectorAll("[data-detail]").forEach((x) => x.classList.toggle("on", x === b));
      $("svDetail").innerHTML = detailHTML(A.detail);
    }));
    $("svReport").addEventListener("click", saveReport);
  }

  function catTable(blk) {
    const rows = blk.por_categoria.map((p) => `<tr><td>${esc(p.nombre)}</td><td>${nf(p.archivos)}</td><td>${nf(p.segundos, 1)} s</td>
      <td>${nf(p.subtotal)} s</td><td><span class="prov ${p.procedencia}">${esc(p.procedencia_txt)}</span>${p.referencia ? ` ${esc(p.referencia)} §${esc(p.seccion)}` : ""}</td></tr>`).join("");
    const tasks = blk.tareas.map((t) => `<tr class="${t.incluida ? "" : "off"}"><td>Tarea por lote: ${esc(t.nombre)} <small>(${esc(t.unidad_txt)})</small></td>
      <td>${nf(t.veces)}</td><td>${nf(t.segundos, 1)} s</td><td>${t.incluida ? `${nf(t.subtotal)} s` : "—"}</td><td>${t.incluida ? "" : esc(t.motivo)}</td></tr>`).join("");
    return `<table class="sv-table"><thead><tr><th>Categoría o tarea</th><th>Cantidad</th><th>Tiempo unitario</th><th>Subtotal</th><th>Procedencia</th></tr></thead>
      <tbody>${rows}${tasks}${blk.sin_categoria ? `<tr class="off"><td>Sin categoría (no se suman)</td><td>${nf(blk.sin_categoria)}</td><td>—</td><td>—</td><td>Agregue una categoría en «Línea base»</td></tr>` : ""}
      <tr class="tot"><td>Total</td><td>${nf(blk.archivos)} archivo${blk.archivos === 1 ? "" : "s"}</td><td></td><td>${nf(blk.t_manual)} s = ${hrs(blk.t_manual)}</td><td></td></tr></tbody></table>`;
  }

  // ---- formulas escritas como ecuaciones (MathML), no como texto de codigo
  const M = {
    mi: (x) => `<mi>${x}</mi>`, mn: (x) => `<mn>${x}</mn>`, mo: (x) => `<mo>${x}</mo>`, mt: (x) => `<mtext>${x}</mtext>`,
    sub: (a, b) => `<msub>${a}${b}</msub>`, frac: (a, b) => `<mfrac>${a}${b}</mfrac>`, row: (...x) => `<mrow>${x.join("")}</mrow>`,
    eq: (...x) => `<math display="block"><mrow>${x.join("")}</mrow></math>`,
  };
  const T = (sub) => M.sub(M.mi("T"), M.mt(sub)), H = (sub) => M.sub(M.mi("H"), M.mt(sub));
  const num = (v, d = 0) => M.mn(nf(v, d));
  // Las cuatro ecuaciones; con `v` (valores del calculo) se agrega una linea con los numeros reemplazados.
  function formulaHTML(v) {
    const sum = `<munder><mo>∑</mo><mi>c</mi></munder>`;
    const lines = [
      { eq: M.eq(T("manual"), M.mo("="), sum, M.sub(M.mi("N"), M.mi("c")), M.mo("·"), M.sub(M.mi("t"), M.mi("c")), M.mo("+"), T("lote")),
        num: v ? M.eq(T("manual"), M.mo("="),
          ...(v.terminos.length ? v.terminos.map(([n, t], i) => (i ? M.mo("+") : "") + num(n) + M.mo("×") + M.row(num(t, t % 1 ? 1 : 0), M.mt("&#8239;s"))) : [num(0)]),
          ...(v.tareas_s ? [M.mo("+"), M.row(num(v.tareas_s), M.mt("&#8239;s"))] : []),
          M.mo("="), M.row(num(v.t_manual), M.mt("&#8239;s"))) : "",
        txt: "Archivos completados por categoría (N<sub>c</sub>) por los segundos por archivo de esa categoría (t<sub>c</sub>), más las tareas que se hacen una vez por lote, especie o cámara (T<sub>lote</sub>)." },
      { eq: M.eq(H("manual"), M.mo("="), M.frac(T("manual"), M.mn("3600"))),
        num: v ? M.eq(H("manual"), M.mo("="), M.frac(M.row(num(v.t_manual), M.mt("&#8239;s")), M.mn("3600")), M.mo("="), M.row(num(v.h_manual, 2), M.mt("&#8239;h"))) : "",
        txt: "Horas de trabajo manual equivalente." },
      { eq: M.eq(H("ahorradas"), M.mo("="), H("manual"), M.mo("−"), H("crAIX")),
        num: v ? (v.h_ahorro === null ? `<p class="fx-na">No calculable: ${v.h_humano === null ? "tiempo humano no registrado" : "sin denominador"}.</p>`
          : M.eq(H("ahorradas"), M.mo("="), num(v.h_manual, 2), M.mo("−"), num(v.h_humano, 2), M.mo("="), M.row(num(v.h_ahorro, 2), M.mt("&#8239;h")))) : "",
        txt: "Horas-persona ahorradas: las manuales equivalentes menos las horas humanas registradas con crAIX (H<sub>crAIX</sub>). Se conservan los negativos." },
      { eq: M.eq(M.mt("Ahorro&nbsp;(%)"), M.mo("="), M.frac(H("ahorradas"), H("manual")), M.mo("×"), M.mn("100")),
        num: v ? (v.porcentaje === null || v.porcentaje === undefined ? `<p class="fx-na">No calculable.</p>`
          : M.eq(M.mt("Ahorro&nbsp;(%)"), M.mo("="), M.frac(num(v.h_ahorro, 2), num(v.h_manual, 2)), M.mo("×"), M.mn("100"), M.mo("="), M.row(num(v.porcentaje, 2), M.mt("&#8239;%")))) : "",
        txt: "Porcentaje sobre el trabajo manual equivalente. Si el denominador es cero: «No calculable»." },
    ];
    return `<div class="fx">${lines.map((l, i) => `<div class="fx-line"><span class="fx-n">${i + 1}</span>
      <div class="fx-body">${l.eq}${l.num ? `<div class="fx-num">${l.num}</div>` : ""}<p class="fx-txt">${l.txt}</p></div></div>`).join("")}</div>`;
  }

  // Sin tiempo humano el ahorro no se puede afirmar: se explica y se ofrece registrarlo ahi mismo.
  function noTimeHTML() {
    return `<div class="sv-notime"><h4>Falta el tiempo humano de esta carpeta</h4>
      <p>El ahorro compara el trabajo manual equivalente con el tiempo que <b>personas</b> dedicaron con crAIX. Ese tiempo no se inventa
      ni se deduce de las fechas de revisión, así que mientras no esté registrado el resultado es «No calculable».</p>
      <div class="sv-notime-act">
        <button type="button" class="btn approve" data-time="manual">Registrar el tiempo que ya trabajé</button>
        <button type="button" class="btn outline" data-time="start">Cronometrar desde ahora</button>
      </div>
      <p class="muted small">Para esta carpeta, ya revisada, use «Registrar el tiempo que ya trabajé» con la fecha y las horas reales de revisión e identificación. En las próximas, inicie el cronómetro al empezar.</p></div>`;
  }

  function detailHTML(key) {
    const r = A.res;
    if (!r) return "";
    const formula = formulaHTML(r.formula_valores);
    if (key === "completado") {
      const pend = r.archivos.filter((a) => !a.completo);
      const why = {};
      pend.forEach((a) => { why[a.motivo] = (why[a.motivo] || 0) + 1; });
      return `<h4>Archivos completados por categoría</h4>${catTable(r.completado)}
        ${pend.length ? `<p class="muted small">No completados: ${Object.entries(why).map(([k, v]) => `${esc(k)} (${nf(v)})`).join(" · ")}.</p>` : ""}
        <p class="muted small">Se cuentan archivos originales únicos (videos o imágenes). Los recortes, cuadros, trayectorias e individuos no suman archivos.</p>`;
    }
    if (key === "manual") return `<h4>Trabajo manual equivalente (lo completado)</h4>${catTable(r.completado)}${formula}
      <h4>Lote completo, incluidos los pendientes (potencial)</h4>${catTable(r.lote)}`;
    if (key === "humano") {
      const h = r.humano;
      if (!h.registrado) return noTimeHTML();
      return `<h4>Tiempo humano registrado (horas-persona)</h4>
        <table class="sv-table"><thead><tr><th>Persona</th><th>Tiempo</th></tr></thead><tbody>${Object.entries(h.por_persona).map(([p, v]) => `<tr><td>${esc(p)}</td><td>${dur(v)}</td></tr>`).join("")}</tbody></table>
        <table class="sv-table"><thead><tr><th>Actividad</th><th>Tiempo</th></tr></thead><tbody>${Object.entries(h.por_actividad).map(([k, v]) => `<tr><td>${esc(h.actividades[k])}</td><td>${dur(v)}</td></tr>`).join("")}</tbody></table>
        <p class="muted small">Los intervalos simultáneos de una misma persona se cuentan una vez${h.solapado_s ? ` (${dur(h.solapado_s)} descontados)` : ""}; personas distintas en paralelo sí suman.
        ${h.atribuible ? "" : "<b>Con filtros, este tiempo es de toda la carpeta y no se puede atribuir al subconjunto.</b>"}</p>`;
    }
    if ((key === "ahorro" || key === "porcentaje") && !r.humano.registrado) return noTimeHTML() + `<h4>Cálculo</h4>${formula}`;
    if (key === "ahorro" || key === "porcentaje") return `<h4>Cálculo</h4>${formula}
      ${r.ahorro.motivo ? `<p class="muted small">${esc(r.ahorro.motivo)}</p>` : ""}
      <p class="muted small">Los resultados negativos se conservan: indican más trabajo humano que la línea base.</p>`;
    if (key === "proceso") return `<h4>Procesamiento automático y tiempo transcurrido</h4>
      <p>Procesamiento automático (MegaDetector y SpeciesNet, desatendido): <b>${r.procesamiento.corridas ? dur(r.procesamiento.segundos) : "sin registro"}</b> en ${nf(r.procesamiento.corridas)} corridas. No se suma como trabajo humano.</p>
      ${r.procesamiento.detalle && r.procesamiento.detalle.length ? `<table class="sv-table"><thead><tr><th>Etapa</th><th>Inicio</th><th>Duración</th><th>Archivos</th><th>Cámaras</th><th>Origen</th></tr></thead><tbody>
        ${r.procesamiento.detalle.map((p) => `<tr><td>${esc(p.etapa)}${p.dispositivo ? ` <small class="muted">${esc(p.dispositivo)}</small>` : ""}</td><td>${when(p.inicio)}</td><td>${dur(p.segundos)}</td><td>${nf(p.archivos)}</td><td>${esc((p.camaras || []).join(", "))}</td><td>${esc(p.origen)}</td></tr>`).join("")}</tbody></table>` : ""}
      <p class="muted small">Las corridas hechas antes de que crAIX registrara estos tiempos se recuperan de los registros de la Etapa 1 (_craix_logs). Las de SpeciesNet anteriores no dejaron registro de duración.</p>
      <p>Tiempo total transcurrido (desde la primera actividad registrada hasta la última): <b>${r.transcurrido.segundos ? dur(r.transcurrido.segundos) : "—"}</b>${r.transcurrido.inicio ? ` · ${when(r.transcurrido.inicio)} → ${when(r.transcurrido.fin)}` : ""}.</p>
      ${r.procesamiento.atribuible ? "" : "<p class='muted small'>Con filtros no se puede atribuir el procesamiento al subconjunto.</p>"}`;
    return "";
  }

  async function saveReport() {
    try {
      const out = await api("/api/analytics/report", { method: "POST", body: { data_folder: folder(), ...A.filters } });
      toast(`Reporte guardado en ${out.carpeta}`);
      window.location.href = `/api/analytics/report/download?data_folder=${encodeURIComponent(folder())}&name=${encodeURIComponent(out.nombre)}`;
      loadReports();
    } catch (e) { toast(e.message, true); }
  }
  async function loadReports() {
    const ul = $("svReports");
    if (!ul) return;
    const list = await api(`/api/analytics/reports?data_folder=${encodeURIComponent(folder())}`).catch(() => []);
    ul.innerHTML = list.slice(0, 6).map((r) => `<li><a href="/api/analytics/report/download?data_folder=${encodeURIComponent(folder())}&name=${encodeURIComponent(r.nombre)}">${esc(r.fecha.replace("T", " "))}</a></li>`).join("");
  }

  // =============================================================== LINEA BASE Y CALIBRACION
  async function loadBaseline() {
    try {
      A.view = await api("/api/analytics/baseline");
      A.draft = JSON.parse(JSON.stringify(A.view.linea_base));
      renderBaseline();
    } catch (e) { $("imBaseline").innerHTML = `<p class="muted">${esc(e.message)}</p>`; }
  }

  const PROV_OPTS = (v) => Object.entries(A.view.procedencias).map(([k, t]) => `<option value="${k}" ${k === v ? "selected" : ""}>${esc(t)}</option>`).join("");
  const REF_OPTS = (v) => `<option value="">—</option>` + A.view.referencias.map((r) => `<option value="${r.id}" ${r.id === v ? "selected" : ""}>${r.id}</option>`).join("");

  function renderBaseline() {
    const v = A.view, d = A.draft, st = v.estadisticas;
    const cats = d.categorias.map((c, i) => `
      <div class="lb-cat" data-i="${i}">
        <div class="lb-cat-head"><span class="lb-ord">${i + 1}</span>
          <input class="rv-input lb-name" data-k="nombre" value="${esc(c.nombre)}">
          <span class="prov ${c.procedencia}">${esc(v.procedencias[c.procedencia])}</span>
          <button type="button" class="btn ghost small" data-up="${i}" ${i ? "" : "disabled"} title="Subir (se evalúa antes)">↑</button>
          <button type="button" class="btn ghost small" data-down="${i}" ${i < d.categorias.length - 1 ? "" : "disabled"} title="Bajar">↓</button>
          <button type="button" class="btn ghost small" data-rm="${i}" title="Quitar la categoría">✕</button></div>
        <div class="lb-grid">
          <label>Tipo<select class="rv-input" data-k="tipo"><option value="imagen" ${c.tipo === "imagen" ? "selected" : ""}>Imagen</option><option value="video" ${c.tipo === "video" ? "selected" : ""}>Video</option></select></label>
          <label>Animales<select class="rv-input" data-k="animales"><option value="0" ${!c.animales ? "selected" : ""}>Sin animales</option><option value="1" ${c.animales ? "selected" : ""}>Con animales</option></select></label>
          <label>Duración mín. (s)<input class="rv-input" type="number" min="0" step="1" data-k="dur_min" value="${c.dur_min ?? ""}" ${c.tipo === "imagen" ? "disabled" : ""}></label>
          <label>Duración máx. (s)<input class="rv-input" type="number" min="0" step="1" data-k="dur_max" value="${c.dur_max ?? ""}" ${c.tipo === "imagen" ? "disabled" : ""}></label>
          <label title="Caso difícil: solo archivos con al menos este número de individuos simultáneos">Individuos mín.<input class="rv-input" type="number" min="1" step="1" data-k="ind_min" value="${c.ind_min ?? ""}"></label>
          <label class="lb-sec">Segundos por archivo<input class="rv-input" type="number" min="0" step="0.1" data-k="segundos" value="${c.segundos}"></label>
          <label>Procedencia<select class="rv-input" data-k="procedencia">${PROV_OPTS(c.procedencia)}</select></label>
          <label>Referencia<select class="rv-input" data-k="referencia" ${c.procedencia === "referencia" ? "" : "disabled"}>${REF_OPTS(c.referencia)}</select></label>
          <label>Sección<input class="rv-input" data-k="seccion" value="${esc(c.seccion || "")}" ${c.procedencia === "referencia" ? "" : "disabled"}></label>
          <label class="wide">Tareas incluidas<input class="rv-input" data-k="tareas_incluidas" value="${esc(c.tareas_incluidas || "")}"></label>
          <label class="wide">Tareas excluidas<input class="rv-input" data-k="tareas_excluidas" value="${esc(c.tareas_excluidas || "")}"></label>
          <label class="wide">Herramienta del flujo de referencia<input class="rv-input" data-k="herramienta" value="${esc(c.herramienta || "")}"></label>
        </div>
        ${c.medicion ? `<p class="muted small">Medición propia: ${esc(c.medicion.fecha)} · n = ${c.medicion.n} mediciones, ${c.medicion.archivos} archivos · mediana ${nf(c.medicion.mediana, 1)} s · ${esc(c.medicion.experiencia || "")}</p>` : ""}
      </div>`).join("");
    const tasks = d.tareas_lote.map((t, i) => `<tr data-t="${i}">
      <td><input class="rv-input" data-k="nombre" value="${esc(t.nombre)}" placeholder="Ej.: consulta de conservación"></td>
      <td><input class="rv-input" type="number" min="0" step="1" data-k="segundos" value="${t.segundos}"></td>
      <td><select class="rv-input" data-k="unidad">${Object.entries(v.unidades).map(([k, x]) => `<option value="${k}" ${k === t.unidad ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></td>
      <td><select class="rv-input" data-k="procedencia">${PROV_OPTS(t.procedencia || "supuesto")}</select></td>
      <td><input class="rv-input" data-k="nota" value="${esc(t.nota || "")}"></td>
      <td><button type="button" class="btn ghost small" data-rmt="${i}">✕</button></td></tr>`).join("");
    const scen = d.escenarios.map((e, i) => `<tr data-e="${i}"><td><input class="rv-input" data-k="nombre" value="${esc(e.nombre)}"></td>
      <td><input class="rv-input" type="number" min="0.05" step="0.05" data-k="factor" value="${e.factor}"></td>
      <td><button type="button" class="btn ghost small" data-rme="${i}">✕</button></td></tr>`).join("");
    const meas = (v.linea_base.mediciones || []).map((m) => `<tr><td>${esc(catName(m.categoria))}</td><td>${esc(m.tarea)}</td><td>${esc(m.persona)}</td>
      <td>${dur(m.segundos)}</td><td>${nf(m.archivos)}</td><td>${nf(m.segundos / m.archivos, 1)} s</td><td>${esc(m.herramienta)}</td><td>${esc(m.fecha)}</td>
      <td>${esc(m.experiencia)}</td><td><button type="button" class="btn ghost small" data-rmm="${m.id}">✕</button></td></tr>`).join("");
    const stats = v.linea_base.categorias.map((c) => {
      const s = st[c.id];
      return `<tr><td>${esc(c.nombre)}</td><td>${s.n}</td><td>${nf(s.archivos)}</td><td>${s.promedio === null ? "—" : `${nf(s.promedio, 1)} s`}</td>
        <td>${s.mediana === null ? "—" : `${nf(s.mediana, 1)} s`}</td><td>${s.desviacion === null ? "—" : `${nf(s.desviacion, 1)} s`}</td>
        <td>${s.minimo === null ? "—" : `${nf(s.minimo, 1)}–${nf(s.maximo, 1)} s`}</td><td>${nf(c.segundos, 1)} s</td>
        <td>${s.n ? `<button type="button" class="btn soft small" data-cal="${c.id}">Usar en la línea base</button>` : ""}</td></tr>`;
    }).join("");
    $("imBaseline").innerHTML = `
      <div class="lb-head"><div><h3>Línea base manual · versión ${v.linea_base.version}</h3>
        <span class="muted">${esc((v.linea_base.fecha || "").replace("T", " "))} · ${esc(v.linea_base.cambio || "")}</span></div>
        <span class="sv-badge ${v.linea_base.categorias.every((c) => c.procedencia === "medicion") ? "calibrada" : "supuesta"}">${v.linea_base.categorias.every((c) => c.procedencia === "medicion") ? "Calibrada" : (v.estandar && v.estandar.activa ? "Configuración estándar · sin calibrar" : "Supuestos sin calibrar")}</span></div>
      ${(() => {
        const std = v.estandar || {};
        return `<div class="lb-std ${std.activa ? "on" : ""}">
          <div class="lb-std-ic">★</div>
          <div class="lb-std-txt"><b>${esc(std.nombre || "Configuración estándar")}</b>${std.activa ? `<span class="lb-std-on">En uso</span>` : ""}
            <p>${esc(std.nota || "")}</p></div>
          ${std.activa ? "" : `<button type="button" class="btn approve small" id="lbStd" title="Crea una versión nueva; el historial y las mediciones se conservan">Usar la configuración estándar</button>`}
        </div>`;
      })()}
      <p class="muted small">Las categorías son excluyentes: cada archivo cae en la primera que cumple, en este orden. Un video más largo que los rangos definidos queda «sin categoría» (no recibe el tiempo de los cortos): agregue una categoría para ese rango. Los casos difíciles se definen con una categoría propia (por ejemplo, «5 o más individuos») puesta antes de la general.</p>
      <label class="lb-scope">Alcance de tareas comparado<textarea class="rv-input" id="lbScope" rows="2">${esc(d.alcance_tareas || "")}</textarea></label>
      <div class="lb-cats">${cats}</div>
      <button type="button" class="btn soft small" id="lbAddCat">+ Agregar categoría</button>
      <h4>Tareas por lote</h4>
      <p class="muted small">Trabajo que se hace una vez (por lote, por especie o por cámara) y no por archivo: organización de carpetas, consultas taxonómicas o de conservación, preparación de la tabla final… No se cobra por cada archivo.</p>
      <table class="sv-table lb-table"><thead><tr><th>Tarea</th><th>Segundos</th><th>Se cuenta</th><th>Procedencia</th><th>Nota</th><th></th></tr></thead><tbody>${tasks || `<tr><td colspan="6" class="muted">Sin tareas por lote.</td></tr>`}</tbody></table>
      <button type="button" class="btn soft small" id="lbAddTask">+ Agregar tarea por lote</button>
      <h4>Escenarios configurables</h4>
      <table class="sv-table lb-table"><thead><tr><th>Escenario</th><th>Factor sobre la línea base</th><th></th></tr></thead><tbody>${scen}</tbody></table>
      <button type="button" class="btn soft small" id="lbAddScen">+ Agregar escenario</button>
      <div class="lb-save"><input class="rv-input" id="lbChange" placeholder="Describa el cambio (queda en el historial)">
        <button type="button" class="btn soft" id="lbReset">Descartar cambios</button>
        <button type="button" class="btn approve" id="lbSave">Guardar como versión ${v.linea_base.version + 1}</button></div>

      <h4>Calibración con mediciones del equipo</h4>
      <p class="muted small">Mida el mismo resultado final y la misma calidad que deja crAIX, con archivos representativos. El promedio por archivo (tiempo total ÷ archivos) se usa para estimar el trabajo total; también se muestran la mediana, la dispersión y el tamaño de muestra.</p>
      <div class="lb-meas-form">
        <select class="rv-input" id="lmCat">${v.linea_base.categorias.map((c) => `<option value="${c.id}">${esc(c.nombre)}</option>`).join("")}</select>
        <input class="rv-input" id="lmTask" placeholder="Tarea medida">
        <input class="rv-input" id="lmWho" placeholder="Persona" value="${esc(who())}">
        <input class="rv-input" id="lmMin" type="number" min="0" step="0.1" placeholder="Duración (min)">
        <input class="rv-input" id="lmFiles" type="number" min="1" step="1" placeholder="Archivos">
        <input class="rv-input" id="lmTool" placeholder="Herramienta manual">
        <input class="rv-input" id="lmDate" type="date">
        <input class="rv-input" id="lmExp" placeholder="Experiencia del evaluador">
        <button type="button" class="btn approve small" id="lmAdd">Agregar medición</button>
      </div>
      <table class="sv-table"><thead><tr><th>Categoría</th><th>Tarea</th><th>Persona</th><th>Duración</th><th>Archivos</th><th>s/archivo</th><th>Herramienta</th><th>Fecha</th><th>Experiencia</th><th></th></tr></thead>
        <tbody>${meas || `<tr><td colspan="10" class="muted">Sin mediciones todavía.</td></tr>`}</tbody></table>
      <table class="sv-table"><thead><tr><th>Categoría</th><th>Mediciones</th><th>Archivos</th><th>Promedio</th><th>Mediana</th><th>Desviación</th><th>Mín–máx</th><th>En uso</th><th></th></tr></thead><tbody>${stats}</tbody></table>
      <h4>Historial de versiones</h4>
      <ul class="lb-hist">${[...(v.linea_base.historial || []), v.linea_base].reverse().map((h) => `<li><b>v${h.version}</b> · ${esc((h.fecha || "").replace("T", " "))} · ${esc(h.cambio || "")}</li>`).join("")}</ul>`;
    wireBaseline();
  }
  const catName = (id) => ((A.view.linea_base.categorias.find((c) => c.id === id)) || { nombre: id }).nombre;

  function readDraft() {
    const d = A.draft;
    d.alcance_tareas = $("lbScope").value;
    $("imBaseline").querySelectorAll(".lb-cat").forEach((el) => {
      const c = d.categorias[+el.dataset.i];
      el.querySelectorAll("[data-k]").forEach((inp) => {
        const k = inp.dataset.k;
        let val = inp.value;
        if (["dur_min", "dur_max", "ind_min"].includes(k)) val = val === "" ? null : Number(val);
        else if (k === "segundos") val = Number(val);
        else if (k === "animales") val = val === "1";
        else if (k === "referencia") val = val || null;
        c[k] = val;
      });
      if (c.tipo === "imagen") { c.dur_min = null; c.dur_max = null; }
      if (c.procedencia !== "referencia") { c.referencia = null; c.seccion = ""; }
      if (c.procedencia !== "medicion") c.medicion = null;
    });
    $("imBaseline").querySelectorAll("tr[data-t]").forEach((tr) => {
      const t = d.tareas_lote[+tr.dataset.t];
      tr.querySelectorAll("[data-k]").forEach((inp) => { t[inp.dataset.k] = inp.dataset.k === "segundos" ? Number(inp.value) : inp.value; });
    });
    $("imBaseline").querySelectorAll("tr[data-e]").forEach((tr) => {
      const e = d.escenarios[+tr.dataset.e];
      tr.querySelectorAll("[data-k]").forEach((inp) => { e[inp.dataset.k] = inp.dataset.k === "factor" ? Number(inp.value) : inp.value; });
    });
  }

  function wireBaseline() {
    const box = $("imBaseline");
    box.querySelectorAll('.lb-cat [data-k="procedencia"], .lb-cat [data-k="tipo"]').forEach((s) => s.addEventListener("change", () => { readDraft(); renderBaseline(); }));
    $("lmDate").value = new Date().toISOString().slice(0, 10);
  }

  async function baselineClick(e) {
    const b = e.target.closest("button");
    const rewire = () => {};
    if (!b) { rewire(); return; }
    const d = A.draft;
    const ds = b.dataset;
    if (ds.up || ds.down || ds.rm || ds.rmt || ds.rme || b.id === "lbAddCat" || b.id === "lbAddTask" || b.id === "lbAddScen") {
      readDraft();
      if (ds.up) { const i = +ds.up; [d.categorias[i - 1], d.categorias[i]] = [d.categorias[i], d.categorias[i - 1]]; }
      if (ds.down) { const i = +ds.down; [d.categorias[i + 1], d.categorias[i]] = [d.categorias[i], d.categorias[i + 1]]; }
      if (ds.rm) d.categorias.splice(+ds.rm, 1);
      if (ds.rmt) d.tareas_lote.splice(+ds.rmt, 1);
      if (ds.rme) d.escenarios.splice(+ds.rme, 1);
      if (b.id === "lbAddCat") d.categorias.push({ id: `cat_${Date.now().toString(36)}`, nombre: "Video con animales, 21–60 s", tipo: "video",
        animales: true, dur_min: 21, dur_max: 60, ind_min: null, segundos: 150, procedencia: "supuesto", referencia: null, seccion: "",
        tareas_incluidas: d.categorias[0] ? d.categorias[d.categorias.length - 1].tareas_incluidas : "", tareas_excluidas: "", herramienta: "", medicion: null });
      if (b.id === "lbAddTask") d.tareas_lote.push({ nombre: "", segundos: 0, unidad: "lote", procedencia: "supuesto", nota: "" });
      if (b.id === "lbAddScen") d.escenarios.push({ nombre: "Escenario", factor: 1 });
      renderBaseline();
      return;
    }
    if (b.id === "lbStd") {
      try {
        A.view = await api("/api/analytics/baseline/standard", { method: "POST" });
        A.draft = JSON.parse(JSON.stringify(A.view.linea_base));
        renderBaseline();
        toast(`Configuración estándar aplicada (versión ${A.view.linea_base.version}).`);
      } catch (e) { toast(e.message, true); }
      return;
    }
    if (b.id === "lbReset") { A.draft = JSON.parse(JSON.stringify(A.view.linea_base)); renderBaseline(); return; }
    if (b.id === "lbSave") {
      readDraft();
      try {
        A.view = await api("/api/analytics/baseline", { method: "POST", body: { categorias: d.categorias, tareas_lote: d.tareas_lote,
          escenarios: d.escenarios, alcance_tareas: d.alcance_tareas, cambio: $("lbChange").value } });
        A.draft = JSON.parse(JSON.stringify(A.view.linea_base));
        A.res = null;
        toast(`Línea base guardada como versión ${A.view.linea_base.version}.`);
        renderBaseline();
      } catch (err) { toast(err.message, true); rewire(); }
      return;
    }
    if (b.id === "lmAdd") {
      const min = parseFloat($("lmMin").value), n = parseInt($("lmFiles").value, 10);
      try {
        A.view = await api("/api/analytics/measurement", { method: "POST", body: { categoria: $("lmCat").value, tarea: $("lmTask").value,
          persona: $("lmWho").value, segundos: (min || 0) * 60, archivos: n || 0, herramienta: $("lmTool").value,
          fecha: $("lmDate").value, experiencia: $("lmExp").value } });
        readDraft(); renderBaseline();
        toast("Medición agregada.");
      } catch (err) { toast(err.message, true); rewire(); }
      return;
    }
    if (ds.rmm) {
      A.view = await api("/api/analytics/measurement/delete", { method: "POST", body: { id: ds.rmm } });
      readDraft(); renderBaseline();
      return;
    }
    if (ds.cal) {
      if (!confirm(`¿Usar el promedio medido como tiempo de «${catName(ds.cal)}»? Se guarda como una versión nueva de la línea base.`)) { rewire(); return; }
      try {
        A.view = await api("/api/analytics/calibrate", { method: "POST", body: { id: ds.cal } });
        A.draft = JSON.parse(JSON.stringify(A.view.linea_base));
        A.res = null;
        renderBaseline();
        toast("Categoría calibrada con mediciones propias.");
      } catch (err) { toast(err.message, true); rewire(); }
      return;
    }
    rewire();
  }

  $("imBaseline").addEventListener("click", baselineClick);

  // =============================================================== METODOLOGIA Y REFERENCIAS
  async function renderMethod() {
    if (!A.view) { try { A.view = await api("/api/analytics/baseline"); } catch (e) { return; } }
    const v = A.view;
    const refs = v.referencias.filter((r) => ["R1", "R3", "R5"].includes(r.id));
    const others = v.referencias.filter((r) => !["R1", "R3", "R5"].includes(r.id));
    const card = (r) => `<article class="mt-ref"><span class="mt-id">${r.id}</span>
        <div><p>${esc(r.cita)} <a href="${r.doi}" target="_blank" rel="noopener">${esc(r.doi)}</a></p>
        <p><b>Sección ${esc(r.seccion)}.</b> ${esc(r.reporta)}</p><p class="muted small">${esc(r.uso)}</p></div></article>`;
    $("imMethod").innerHTML = `
      <h3>Metodología y referencias</h3>
      <div class="mt-grid">
        <section><h4>Qué se compara</h4>
          <p>El tiempo de <b>una persona</b> haciendo a mano lo mismo que hace con crAIX —mirar cada archivo, decir si hay animales y qué especie, y dejarlo registrado en una hoja de cálculo— frente al tiempo de trabajo efectivo de esa persona con crAIX. La comparación es directa, persona contra persona: así se ve cuánto trabajo (y cuántas contrataciones) se evita.</p></section>
        <section><h4>De dónde salen los tiempos</h4>
          <p><b>A mano:</b> la duración real de cada video (hay que verlo completo), la velocidad de etiquetado manual publicada en [R1] (125 a 500 imágenes por hora) y el tiempo de teclear el registro según el modelo de pulsaciones de [R5]. Los extremos de esos rangos dan el rango del resultado.</p>
          <p><b>Con crAIX:</b> se mide de la trazabilidad, sin nada que llenar: cuántas acciones hicieron falta de verdad y a qué ritmo trabaja la persona. Las pruebas, lo deshecho y lo repetido no inflan el tiempo.</p>
          <p><b>No se suma</b> el valor de los datos extra que crAIX registra solo (duración, cámara, cuadro de cada individuo, sugerencias, trazabilidad): la estimación es conservadora.</p></section>
      </div>
      <h4>Cómo se calcula</h4>
      ${quickFormula(null)}
      <h4>Referencias usadas</h4>
      <div class="mt-refs">${refs.map(card).join("")}</div>
      <details class="qk-how"><summary>Otras referencias consultadas (no se usan en el cálculo)</summary>
        <div class="mt-refs">${others.map(card).join("")}</div></details>`;
  }

  window.analyticsView = {
    reset() { A.res = null; showTab("precision"); },
    refresh() { if (A.tab === "ahorro") loadSavings(); },
    time: loadTime,
  };
  loadTime();
})();
