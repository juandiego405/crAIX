// crAIX - Etapa 3: identificacion de especies con SpeciesNet y verificacion humana
(() => {
  const LEVEL = { especie: "especie", genero: "género", familia: "familia", orden: "orden", clase: "clase",
    reino: "reino", ninguno: "sin identificar" };
  const SOURCE = {
    clasificador: "la especie superó el umbral",
    agrupado_a_genero: "ninguna especie superó el umbral; se agrupó a género",
    agrupado_a_familia: "ninguna especie superó el umbral; se agrupó a familia",
    agrupado_a_orden: "ninguna especie superó el umbral; se agrupó a orden",
    agrupado_a_clase: "ninguna especie superó el umbral; se agrupó a clase",
    sin_identificar: "ninguna opción superó el umbral",
  };
  const STATUS = { pendiente: "Pendiente", aceptado: "Aceptado", corregido: "Corregido" };
  const sp = { cfg: null, cams: [], items: [], filtered: [], selected: null, chosen: null, origin: "",
    poll: null, view: store.get("craix.sp.view") === "video" ? "video" : "crop", loaded: false };
  const pct = (v) => (v === null || v === undefined ? "" : `${Math.round(v * 100)}%`);
  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const folder = () => $("folderInput").value.trim();
  const countryName = (code) => ((sp.cfg && sp.cfg.countries.find((c) => c.codigo === code)) || {}).nombre || code;
  const I = (n) => `<svg class="ic"><use href="#i-${n}"/></svg>`;
  const BLANK = "f1856211-cfb7-4a5b-9158-c0f72fd09ee6", VEHICLE = "e2895ed5-780b-48f6-8a11-9e27cb594511";
  const taxName = (t) => (!t ? "—" : t.uuid === BLANK ? "En blanco (el modelo no ve un animal)"
    : t.uuid === VEHICLE ? "Vehículo" : t.nivel === "ninguno" || t.nivel === "reino" ? "Animal sin identificar"
    : t.nombre_comun ? t.nombre_comun.charAt(0).toUpperCase() + t.nombre_comun.slice(1) : t.nombre_cientifico);

  // ------------------------------------------------------------ configuracion
  async function loadConfig() {
    if (sp.cfg) return;
    sp.cfg = await api("/api/species/config");
    const own = store.get("craix.sp.server") === "1" ? () => "" : (k) => store.get(k);      // crAIX ya los tiene guardados: manda lo suyo
    setCountry(own("craix.sp.country") || sp.cfg.country, false);
    const th = parseFloat(own("craix.sp.threshold") || sp.cfg.threshold);
    $("spThreshold").value = th;
    showThreshold();
    if (![...$("spViews").options].some((o) => +o.value === sp.cfg.views)) $("spViews").add(new Option(`El recorte y ${sp.cfg.views} momentos más`, sp.cfg.views));      // puesto a mano en settings.yaml
    $("spViews").value = sp.cfg.views;
    $("spReviewer").value = store.get("craix.reviewer") || "";
    if (!sp.cfg.model_available) toast(`No se encontró el modelo de SpeciesNet en ${sp.cfg.model_dir}.`, true);
  }

  // El agente usa el mismo país y umbral que se ven aquí.
  function savePrefs() {
    const country = store.get("craix.sp.country"), th = parseFloat(store.get("craix.sp.threshold"));
    if (country || th) api("/api/species/preferencias", { method: "POST", body: { country: country || (sp.cfg && sp.cfg.country) || "COL", threshold: th || (sp.cfg && sp.cfg.threshold) || 0.5 } }).catch(() => {});
  }
  // Una sola vez: lo que este navegador recordaba pasa a crAIX. Después, si el agente cambia el país o el umbral, no se pisa.
  setTimeout(() => { if (store.get("craix.sp.server") === "1") return; savePrefs(); store.set("craix.sp.server", "1"); }, 1500);
  async function config() {
    const c = await api("/api/species/config"); if (sp.cfg && c.country === sp.cfg.country && c.threshold === sp.cfg.threshold) return;
    store.set("craix.sp.country", c.country); store.set("craix.sp.threshold", String(c.threshold)); sp.cfg = null; await loadConfig();
  }


  // ------------------------------------------------------------ selector de pais con bandera
  const flagUrl = (c) => (c && c.iso2 ? `/static/flags/${c.iso2}.png` : "");
  const countryOf = (code) => (sp.cfg ? sp.cfg.countries.find((c) => c.codigo === code) : null);
  const fold = (t) => String(t || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

  function setCountry(code, notify = true) {
    const c = countryOf(code) || countryOf("COL");
    $("spCountry").value = c.codigo;
    $("spCountryName").textContent = c.nombre;
    $("spCountryFlag").src = flagUrl(c);
    if (notify) $("spCountry").dispatchEvent(new Event("change"));
    configInfo();
  }

  function configInfo() {
    const c = countryOf($("spCountry").value);
    if (!c) return;
    $("spCfgFlag").src = flagUrl(c);
    $("spCfgCountry").textContent = c.nombre;
    $("spCfgTh").textContent = `Umbral ${Math.round(parseFloat($("spThreshold").value) * 100)} %`;
  }

  // La configuracion se pliega cuando ya hay recortes para revisar; el usuario puede abrirla y se recuerda su eleccion.
  function autoConfig(hasItems, running) {
    /* la configuracion vive en una ventana emergente: se abre con la etiqueta del pais o desde la portada */
  }

  // Desplaza solo la lista (no la columna entera) para que el recorte elegido quede a la vista.
  function listInView(li, center = false) {
    const ul = $("spList");
    if (!li) return;
    const top = li.offsetTop, h = li.offsetHeight, view = ul.clientHeight;
    if (center) ul.scrollTop = top - (view - h) / 2;
    else if (top < ul.scrollTop) ul.scrollTop = top - 6;
    else if (top + h > ul.scrollTop + view) ul.scrollTop = top + h - view + 6;
  }

  function renderCountryList() {
    const q = fold($("spCountrySearch").value.trim());
    const cur = $("spCountry").value;
    const list = sp.cfg.countries.filter((c) => !q || fold(c.nombre).includes(q) || c.codigo.toLowerCase().startsWith(q));
    sp.countryList = list;
    sp.countryIdx = Math.max(0, list.findIndex((c) => c.codigo === cur));
    if (q) sp.countryIdx = 0;
    $("spCountryList").innerHTML = list.map((c, i) => `<li data-i="${i}" role="option" class="${c.codigo === cur ? "sel" : ""} ${i === sp.countryIdx ? "on" : ""}">
      <img src="${flagUrl(c)}" alt="" loading="lazy">${esc(c.nombre)}<small>${c.codigo}</small></li>`).join("")
      || `<li class="none">Sin resultados</li>`;
    $("spCountryList").querySelectorAll("li[data-i]").forEach((li) => li.addEventListener("mousedown", (e) => {
      e.preventDefault(); pickCountry(+li.dataset.i);
    }));
    const on = $("spCountryList").querySelector("li.on");
    if (on) on.scrollIntoView({ block: "nearest" });
  }

  function openCountry() {
    $("spCountryPop").hidden = false;
    $("spCountryBtn").setAttribute("aria-expanded", "true");
    $("spCountrySearch").value = "";
    renderCountryList();
    $("spCountrySearch").focus();
  }
  function closeCountry() {
    $("spCountryPop").hidden = true;
    $("spCountryBtn").setAttribute("aria-expanded", "false");
  }
  function pickCountry(i) {
    const c = (sp.countryList || [])[i];
    if (c) setCountry(c.codigo);
    closeCountry();
  }

  function showThreshold() {
    const v = parseFloat($("spThreshold").value);
    $("spThresholdVal").textContent = v.toFixed(2).replace(".", ",");
    configInfo();
  }

  // ------------------------------------------------------------ camaras y trabajo
  async function loadStatus() {
    if (!folder()) return;
    $("spFolder").textContent = folder().length > 34 ? "…" + folder().slice(-33) : folder();
    $("spFolder").title = folder();
    const st = await api("/api/species/status", { method: "POST", body: { data_folder: folder() } });
    sp.cams = st.cameras;
    if (sp.offFolder !== folder()) { sp.offFolder = folder(); sp.off = new Set(); }
    // Lo que se ve marcado es lo que se identifica, lo haya elegido la persona o el agente.
    sp.locked = !!(st.job && ["en_cola", "cargando_modelo", "procesando"].includes(st.job.status));
    if (sp.locked && (st.job.cameras || []).length) sp.off = new Set(sp.cams.map((c) => c.camara).filter((c) => !st.job.cameras.includes(c)));
    renderCams();
    if (st.job && ["en_cola", "cargando_modelo", "procesando"].includes(st.job.status)) startPolling();
    if (!sp.items.length) renderHero();
  }

  // Camaras: solo se marcan (y se pueden marcar) las que tienen recortes nuevos sin identificar. Las que ya
  // pasaron por SpeciesNet aparecen como «ya identificada» y no se vuelven a procesar: asi nunca se tocan las
  // verificaciones y correcciones hechas.
  function renderCams() {
    const box = $("spCams"), other = sp.cams.reduce((n, c) => n + (c.lista ? c.otro_metodo : 0), 0);
    $("spOther").hidden = !other || sp.locked;
    $("spOther").firstElementChild.textContent = `${other} ${other === 1 ? "recorte sin verificar se identificó" : "recortes sin verificar se identificaron"} mirando otra cantidad de momentos. Lo que ya verificó una persona no cambia.`;
    if (!sp.cams.length) { box.innerHTML = `<span class="muted">No hay cámaras con resultados en esta carpeta.</span>`; updateStart(); return; }
    const order = (c) => (c.lista && c.recortes > c.identificados ? 0 : !c.lista && c.recortes ? 1 : 2);
    box.innerHTML = [...sp.cams].sort((x, y) => order(x) - order(y)).map((c) => {
      const pend = c.recortes - c.identificados;
      if (c.lista && pend > 0) {
        return `<label class="sp-cam"><input type="checkbox" value="${esc(c.camara)}" ${sp.off && sp.off.has(c.camara) ? "" : "checked"} ${sp.locked ? "disabled" : ""}>
          <span><b>${esc(c.camara)}</b><small><b class="new">${pend} recortes por identificar</b>${c.identificados ? ` · ${c.identificados} ya identificados (se conservan)` : ""}</small></span></label>`;
      }
      if (c.lista && c.recortes) {
        return `<label class="sp-cam done" title="Ya pasó por SpeciesNet: no se vuelve a procesar y sus verificaciones se conservan">
          <span class="sp-cam-ok">✓</span><span><b>${esc(c.camara)}</b><small>Ya identificada · ${c.recortes} recortes · ${c.especie_revisada} verificados</small></span></label>`;
      }
      const why = c.recortes ? `<small class="warn">Faltan ${c.pendientes_revision} por revisar en <b>Revisar</b></small>` : `<small class="muted">Sin recortes de animales</small>`;
      return `<label class="sp-cam off"><input type="checkbox" value="${esc(c.camara)}" disabled><span><b>${esc(c.camara)}</b>${why}</span></label>`;
    }).join("");
    box.querySelectorAll("input").forEach((i) => i.addEventListener("change", () => { if (i.checked) sp.off.delete(i.value); else sp.off.add(i.value); updateStart(); }));
    updateStart();
  }

  const selectedCams = () => [...$("spCams").querySelectorAll("input:checked")].map((i) => i.value);

  function updateStart() {
    const cams = selectedCams();
    const ready = sp.cams.filter((c) => c.lista);
    const btn = $("spStart");
    const pending = sp.cams.filter((c) => cams.includes(c.camara)).reduce((n, c) => n + (c.recortes - c.identificados), 0);
    // Si todo lo de las camaras elegidas ya paso por SpeciesNet no hay nada que identificar: boton apagado.
    const allDone = ready.length && !ready.some((c) => c.recortes > c.identificados);
    btn.disabled = !cams.length || !(sp.cfg && sp.cfg.model_available) || !!sp.poll || allDone;
    btn.classList.toggle("done", !!allDone);
    const anyPending = ready.some((c) => c.recortes > c.identificados);
    btn.textContent = !ready.length ? "Termine la revisión para identificar"
      : !anyPending ? "Todo identificado"
      : !cams.length ? "Elija al menos una cámara"
      : allDone ? "Todo identificado"
      : `Identificar especies (${pending} recortes)`;
    btn.closest(".card").classList.toggle("sp-run-done", craixOriginal(btn) === "Todo identificado");
    btn.title = allDone ? "Todos los recortes de las cámaras elegidas ya tienen especie. Para cambiar país o umbral use «Aplicar país y umbral»." : "";
    // "Aplicar" aparece cuando ya hay resultados y se cambio el pais o el umbral
    const used = sp.items.find((i) => cams.includes(i.camera));
    const changed = used && (used.country !== $("spCountry").value
      || Math.abs((used.threshold || 0) - parseFloat($("spThreshold").value)) > 1e-6);
    $("spApply").hidden = !changed || !!sp.poll;
  }

  async function start(redo = false) {
    const body = { data_folder: folder(), cameras: redo ? null : selectedCams(), redo, country: $("spCountry").value,
      threshold: parseFloat($("spThreshold").value) };
    try {
      await api("/api/species/start", { method: "POST", body });
      startPolling();
    } catch (e) { toast(e.message, true); }
  }

  async function applyParams() {
    try {
      const r = await api("/api/species/apply", { method: "POST", body: { data_folder: folder(), cameras: selectedCams(),
        country: $("spCountry").value, threshold: parseFloat($("spThreshold").value) } });
      toast(`Predicciones recalculadas (${r.updated}) con ${countryName($("spCountry").value)} y umbral ${$("spThresholdVal").textContent}; las ya verificadas se conservan.`);
      await loadItems(true);
    } catch (e) { toast(e.message, true); }
  }

  function startPolling() {
    if (sp.poll) return;
    $("spJob").hidden = false; $("spCancel").hidden = false;
    sp.poll = setInterval(pollJob, 1000);
    pollJob();
    updateStart();
  }

  async function pollJob() {
    const j = await api("/api/species/job").catch(() => null);
    if (!j) return;
    const total = j.total || 0;
    $("spBar").style.width = `${total ? Math.round((j.done / total) * 100) : (j.status === "terminado" ? 100 : 5)}%`;
    $("spJobText").textContent = j.status === "cargando_modelo" ? "Cargando SpeciesNet…"
      : j.status === "procesando" ? `Clasificando ${j.done} de ${total} recortes · ${j.device}`
      : j.status === "terminado" ? `Listo: ${j.classified} recortes clasificados en ${j.elapsed_s} s.`
      : j.status === "cancelado" ? "Detenido." : j.status === "error" ? `Error: ${j.message}` : "";
    const pctDone = total ? Math.round((j.done / total) * 100) : 0;
    $("spCfgJob").hidden = !["en_cola", "cargando_modelo", "procesando"].includes(j.status);
    $("spCfgJob").textContent = j.status === "cargando_modelo" ? "Cargando…" : `Identificando ${pctDone} %`;
    if (!["en_cola", "cargando_modelo", "procesando"].includes(j.status)) {
      clearInterval(sp.poll); sp.poll = null;
      $("spCancel").hidden = true;
      if (j.status === "error") toast(j.message, true);
      await loadStatus();
      await loadItems(true);
    }
  }

  // ------------------------------------------------------------ lista de recortes
  async function loadItems(keep = true, preferId = null) {
    if (!folder()) return;
    let data;
    try { data = await api("/api/species/items", { method: "POST", body: { data_folder: folder() } }); }
    catch (e) { toast(e.message, true); return; }
    sp.items = data.items;
    const sm = data.summary;
    // ¿Esta carga cerró la identificación? Se muestra la portada «Identificación completa» (con su animación)
    // en lugar de quedarse en el último recorte.
    const pendNow = sm.pendiente;
    if (pendNow && window.craixCelebrate) window.craixCelebrate.pending("identificacion");
    sp.justDone = sp.pendFolder === folder() && sp.pendPrev > 0 && pendNow === 0 && sm.total > 0 && !(window.craixRepaso && window.craixRepaso.on);
    sp.pendPrev = pendNow; sp.pendFolder = folder();
    if (sp.justDone && window.craixSigue) window.craixSigue("viewSpecies", "viewSummary", 4500);
    sp.summary = sm;
    $("spDone").textContent = sm.aceptado + sm.corregido;
    $("spTotal").textContent = sm.total;
    $("spBreak").textContent = sm.total ? `· ${sm.aceptado} aceptados · ${sm.corregido} corregidos` : "";
    $("spProgBar").style.width = `${sm.total ? Math.round(((sm.aceptado + sm.corregido) / sm.total) * 100) : 0}%`;
    $("speciesCount").hidden = !sm.pendiente;
    $("speciesCount").textContent = sm.pendiente;
    const cams = [...new Set(sp.items.map((i) => i.camera))];
    const cf = $("spCameraFilter"), cur = cf.value;
    cf.innerHTML = `<option value="">Cámaras</option>` + cams.map((c) => `<option>${esc(c)}</option>`).join("");
    cf.value = cams.includes(cur) ? cur : "";
    if (sp.cfgFolder !== folder()) { sp.cfgFolder = folder(); autoConfig(sm.total > 0, !!sp.poll); }
    applyFilters(preferId || (keep ? sp.selected : null) || store.get(`craix.sp.sel:${folder()}`));
    drawConfirmLink();
    updateStart();
    if (window.refreshSteps) window.refreshSteps();
    if (window.craixRepaso) window.craixRepaso.check("especies", sp.items);
  }

  function applyFilters(preferId = null) {
    const st = $("spStatusFilter").value, cam = $("spCameraFilter").value;
    sp.filtered = sp.items.filter((i) => (st === "todos" || i.status === st) && (!cam || i.camera === cam));
    const ul = $("spList");
    if (!sp.filtered.length) {
      ul.innerHTML = sp.items.length ? `<li class="rv-empty">No hay recortes con estos filtros.</li>`
        : `<li class="rv-empty queue-empty">Sin clasificaciones todavía.</li>`;
    } else {
      ul.innerHTML = sp.filtered.map((i) => {
        const t = i.final || i.prediction;
        const score = i.final ? "" : `<small>${pct(i.score)}</small>`;
        return `<li data-id="${encodeURIComponent(i.id)}" class="${i.status}">
          <span class="dot-st ${i.status === "aceptado" ? "aprobado" : i.status === "corregido" ? "corregido" : ""}"></span>
          <span class="n">${esc(taxName(t))}${score}<span class="k">${esc(i.camera)} · ${esc(i.video)} · animal ${i.animal}</span></span>
          <span class="lvl">${i.final ? LEVEL[i.final.nivel] || "" : LEVEL[i.level] || ""}</span></li>`;
      }).join("");
      ul.querySelectorAll("li[data-id]").forEach((li) => li.addEventListener("click", () => select(decodeURIComponent(li.dataset.id), "none")));
    }
    // «Aceptar todas» es todas: todos los pendientes de la carpeta, sin importar filtros ni si son varios individuos
    const nBulk = sp.items.filter((i) => i.status === "pendiente").length;
    $("spBulk").disabled = !nBulk;
    $("spBulkText").textContent = nBulk ? `Aceptar todas (${nBulk})` : "Aceptar todas";
    $("spBulkHint").hidden = sp.items.length > 0;
    $("spExport").disabled = !sp.items.length;
    const pend = sp.items.filter((i) => i.status === "pendiente").length;
    $("spQueueCount").textContent = sp.items.length ? `· ${pend} pendiente${pend === 1 ? "" : "s"}` : "";
    const keep = sp.justDone ? null : sp.filtered.find((i) => i.id === preferId) ? preferId : (sp.filtered[0] || {}).id;
    sp.justDone = false;
    select(keep || null, "nearest");
  }

  // ------------------------------------------------------------ recorte seleccionado
  function current() { return sp.items.find((i) => i.id === sp.selected); }
  $("spDownload").addEventListener("click", () => {
    const it = current();
    if (!it || !it.video_id) return;
    window.CraixBoxes.download(folder(), it.video_id, $("spShowBoxes").checked, $("spShowLabels").checked, toast);
  });

  function select(id, scroll = "nearest") {
    const it = sp.items.find((i) => i.id === id);
    sp.selected = it ? it.id : null;
    if (it) store.set(`craix.sp.sel:${folder()}`, it.id);
    $("spList").querySelectorAll("li[data-id]").forEach((li) => li.classList.toggle("sel", decodeURIComponent(li.dataset.id) === sp.selected));
    const li = $("spList").querySelector("li.sel");
    if (li && scroll !== "none") listInView(li, scroll === "follow");
    hideSuggest();
    $("spSearch").value = ""; $("spComment").value = "";
    drawLike(it);
    if (!it) {
      $("spMedia").innerHTML = `<div class="viewer-empty"><img src="/static/craix_ave.png" alt=""><p>Elija un recorte de la lista para verificar la especie.</p></div>`;
      $("spName").textContent = "Ningún recorte seleccionado"; $("spWhere").innerHTML = ""; $("spLevel").textContent = "—";
      $("spMeta").innerHTML = ""; $("spBars").innerHTML = ""; $("spTax").innerHTML = ""; $("spPred").hidden = true;
      $("spChosen").innerHTML = `${I("tag")}<span class="muted">Elija una sugerencia o busque la especie</span>`;
      $("spIndBadge").hidden = true; $("spLevel").hidden = true; $("spMediaCap").textContent = ""; $("spDecideFor").textContent = "";
      renderHero(true);
      renderIndividuals(null);
      $("spAccept").disabled = true; $("spReopen").style.visibility = "hidden"; $("spDiscard").hidden = true; $("spAllWrap").hidden = true; $("spStatus").hidden = true; $("spLast").textContent = "";
      updateNav();
      return;
    }
    $("spHero").hidden = true;
    document.querySelector("#viewSpecies .sp-stage").classList.remove("hero-on");
    $("spName").textContent = it.video;
    const same = sp.items.filter((i) => i.video_id === it.video_id).length;
    $("spAllWrap").hidden = same < 2;
    $("spDiscard").hidden = !it.video_id;
    $("spDiscard").innerHTML = `${I("x")}Sacar ${it.kind === "video" ? "video" : "foto"} <kbd>X</kbd>`;
    $("spDiscard").title = "No hay ningún animal: pasa a «sin animales». No se borra y se puede deshacer (tecla X)";
    if (sp.allVideo !== it.video_id) { $("spAll").checked = false; sp.allVideo = it.video_id; }
    $("spAllText").innerHTML = `Aplicar a los <b>${same}</b> individuos del ${it.kind === "video" ? "video" : "archivo"}`;
    $("spAllWrap").classList.toggle("on", $("spAll").checked);
    $("spWhere").innerHTML = window.metaChips(it.camera, it.timestamp);
    const ordered = sp.items.filter((i) => i.video_id === it.video_id).sort((a, b) => a.animal - b.animal);
    $("spIndBadge").hidden = same < 1;
    $("spIndBadge").innerHTML = `${I("paw")}Individuo ${ordered.findIndex((i) => i.id === it.id) + 1} de ${same}`;
    $("spMediaCap").textContent = `Recorte del individuo ${it.animal}`;
    $("spDecideFor").textContent = `Su selección se guarda para el individuo ${it.animal}`;
    const st = $("spStatus");
    st.hidden = false; st.textContent = STATUS[it.status]; st.className = `st ${it.status === "pendiente" ? "pendiente" : it.status === "aceptado" ? "aprobado" : "corregido"}`;
    $("spViewSeg").querySelector('[data-v="video"]').disabled = !it.video_id;
    const lv = (it.final || it.prediction || {}).nivel || "ninguno";
    $("spLevel").hidden = false;
    $("spLevel").textContent = lv === "ninguno" ? "Sin identificar" : `Nivel: ${LEVEL[lv]}`;
    $("spLevel").className = `chip lvl-${lv}`;
    showMedia(it);

    const p = it.prediction;
    const meta = [];
    meta.push(`${I("tag")}<b>${esc(taxName(p))}</b>${it.score !== null && it.score !== undefined ? ` · ${pct(it.score)}` : ""}`);
    if (it.timestamp) meta.push(`${I("calendar")}${esc(it.timestamp.replace("T", " "))}`);
    if (it.kind === "video" && it.frame_number) meta.push(`${I("frame")}Cuadro ${it.frame_number}${it.second !== null ? ` · ${String(it.second).replace(".", ",")} s` : ""}`);
    meta.push(`<img class="flag" src="${flagUrl(countryOf(it.country))}" alt="">${esc(countryName(it.country))} · umbral ${Math.round((it.threshold || 0) * 100)} %`);
    const src = it.source || "";
    const why = src.startsWith("geocerca")
      ? `La especie más probable no se espera en ${countryName(it.country)}; se agrupó a ${LEVEL[it.level] || it.level}.`
      : SOURCE[src] || "";
    $("spSuggNote").innerHTML = it.source === "sin_identificar"
      ? "El detector encontró un animal; SpeciesNet no logró identificarlo."
      : why ? `${esc(why)}` : "Teclas <kbd>1</kbd>–<kbd>5</kbd> eligen · <kbd>←</kbd><kbd>→</kbd> navegan";
    if (it.blank >= .5 && it.status === "pendiente") $("spSuggNote").innerHTML = `<b class="warn">Mire bien este recorte.</b> SpeciesNet dudó de que hubiera un animal (${pct(it.blank)}). Los porcentajes de abajo solo comparan especies entre sí.`;
    $("spMeta").innerHTML = meta.map((m) => `<span>${m}</span>`).join("");

    // barras del top 5
    $("spBars").innerHTML = it.top5.map((t, k) => `<li data-k="${k}" class="${k === 0 ? "top" : ""} ${t.en_pais ? "" : "out"}">
      <span class="n">${k + 1}</span><span class="nm">${esc(taxName(t))}${t.nombre_cientifico && t.nivel !== "ninguno" ? ` <i>${esc(t.nombre_cientifico)}</i>` : ""}${t.en_pais ? "" : ` <span class="warn">· no esperada en ${esc(countryName(it.country))}</span>`}</span>
      <b>${pct(t.puntaje)}</b><span class="bar"><span style="width:${Math.max(2, Math.round(t.puntaje * 100))}%"></span></span></li>`).join("");
    markChosenBar();
    $("spBars").querySelectorAll("li").forEach((li) => li.addEventListener("click", () => chooseTop(+li.dataset.k)));

    // desplegable: prediccion + top 5 (+ la elegida a mano si no esta entre ellas)
    fillSelect(it, it.final || proposed(it) || p);
    $("spReopen").style.visibility = it.status === "pendiente" ? "hidden" : "visible";
    $("spLast").innerHTML = esc(it.status === "pendiente" ? "Sin verificar."
      : `${STATUS[it.status]} por ${it.reviewer} el ${it.reviewed_at}${it.comment ? ` · «${it.comment}»` : ""}. Puede cambiarlo eligiendo otra especie o con Reabrir.`)
      + (same > 1 ? ` <button type="button" class="sp-del-link" id="spRemove" title="El mismo animal contado dos veces, o algo que no es un animal">Quitar solo este individuo</button>` : "");
    if ($("spRemove")) $("spRemove").addEventListener("click", removeCurrent);
    renderIndividuals(it);
    updateNav();
  }

  // Todos los individuos del mismo video o foto, en la columna derecha: se ve de un vistazo si son el mismo
  // animal repetido, se pasa de uno a otro con un clic y se quitan desde ahi (con deshacer).
  function renderIndividuals(it) {
    const ul = $("spIndiv");
    if (!it) {
      $("spIndCounts").textContent = sp.items.length ? "Elija un recorte de la cola para ver aquí todos los individuos de su archivo."
        : "Aparecerán al seleccionar un recorte.";
      $("spIndSimul").textContent = "";
      ul.innerHTML = "";
      $("spIndFoot").hidden = true;
      return;
    }
    $("spIndTitle").textContent = it.kind === "video" ? "Individuos del video" : "Individuos de la foto";
    const all = sp.items.filter((i) => i.video_id === it.video_id).sort((a, b) => a.animal - b.animal);
    const ver = all.filter((i) => i.status !== "pendiente").length;
    $("spIndCounts").textContent = `${all.length} detectado${all.length === 1 ? "" : "s"} · ${ver} verificado${ver === 1 ? "" : "s"}`;
    $("spIndSimul").textContent = it.count ? `Hasta ${it.count} simultáneo${it.count === 1 ? "" : "s"}` : "";
    const shown = $("spOnlyPend").checked ? all.filter((i) => i.status === "pendiente" || i.id === it.id) : all;
    ul.innerHTML = shown.map((i) => `
      <li class="sp-ind-row ${i.id === it.id ? "on" : ""} st-${i.status}" data-id="${encodeURIComponent(i.id)}">
        <img src="${fileUrl(i.crop)}" alt="" loading="lazy">
        <div class="ind-txt"><span class="ind-h"><span class="num">${i.animal}</span>Individuo ${i.animal}</span>
          <span class="ind-sp">${esc(taxName(i.final || i.prediction))}</span>${(window.craixPropuesto || {})[i.id] ? `<span class="ind-ia">Propuesto: ${esc(window.craixPropuesto[i.id])}</span>` : ""}</div>
        <span class="ind-st ${i.status === "pendiente" ? "pend" : "ok"}">${i.status === "pendiente" ? "Pendiente" : "Verificado"}</span>
        ${all.length > 1 ? `<button type="button" class="x" data-x="${encodeURIComponent(i.id)}" title="Quitar este individuo (repetido o que no es un animal)">✕</button>` : ""}
      </li>`).join("");
    $("spIndFoot").hidden = false;
    $("spIndFoot").textContent = all.length > 1
      ? "Clic para revisarlo · ✕ quita uno repetido o que no es un animal (Ctrl+Z deshace)."
      : "Este archivo tiene un solo individuo.";
    // clic en un individuo: se ve en el video (o la foto) con su recuadro señalado
    ul.querySelectorAll(".sp-ind-row").forEach((el) => el.addEventListener("click", () => {
      if (sp.view !== "video") { sp.view = "video"; store.set("craix.sp.view", "video"); }
      select(decodeURIComponent(el.dataset.id), "follow");
    }));
    ul.querySelectorAll("button[data-x]").forEach((b) => b.addEventListener("click", (e) => {
      e.stopPropagation(); removeItem(sp.items.find((i) => i.id === decodeURIComponent(b.dataset.x)));
    }));
    const on = ul.querySelector(".on");
    if (on) on.scrollIntoView({ block: "nearest" });
    refreshIndPreview();
  }

  // Vista previa en la lista de individuos: la especie elegida (aun sin guardar) aparece como «→ especie».
  function refreshIndPreview() {
    const it = current();
    if (!it) return;
    const group = groupPreview(it);
    $("spIndiv").querySelectorAll(".sp-ind-row").forEach((li) => {
      const i = sp.items.find((x) => x.id === decodeURIComponent(li.dataset.id));
      const span = li.querySelector(".ind-sp");
      if (!i || !span) return;
      const prev = (group || i.id === it.id) && sp.chosen && (i.final || i.prediction || {}).etiqueta !== sp.chosen.etiqueta;
      span.innerHTML = prev ? `<em class="pv">→ ${esc(taxName(sp.chosen))}</em>` : esc(taxName(i.final || i.prediction));
      li.classList.toggle("preview", !!prev);
    });
  }

  // Sin recorte seleccionado, siempre el paujil desvanecido: bienvenida (antes de identificar), «nada en este
  // filtro» o «especies verificadas · ¿Continuamos?» cuando ya no queda nada pendiente.
  function renderHero(force = false) {
    const hero = $("spHero");
    const stage = document.querySelector("#viewSpecies .sp-stage");
    const show = !current();
    hero.hidden = !show;
    stage.classList.toggle("hero-on", show);
    $("spMedia").innerHTML = show ? "" : $("spMedia").innerHTML;
    if (!show) return;
    const pend = sp.items.filter((i) => i.status === "pendiente").length;
    const sm = sp.summary || { aceptado: 0, corregido: 0, total: 0 };
    const crops = (sp.cams || []).reduce((n, c) => n + (c.recortes || 0), 0);
    const ident = (sp.cams || []).reduce((n, c) => n + (c.identificados || 0), 0);
    const ready = (sp.cams || []).filter((c) => c.lista && c.recortes > c.identificados);
    const waiting = (sp.cams || []).filter((c) => c.pendientes_revision > 0 && c.con_animales > 0);
    const variant = !sp.items.length ? "welcome" : pend ? "filter" : ready.length ? "new" : waiting.length ? "waiting" : "done";
    const key = [variant, sp.items.length, pend, sm.aceptado, sm.corregido, crops, ident,
      ready.map((c) => c.camara).join(","), waiting.map((c) => c.camara + c.pendientes_revision).join(",")].join("|");
    if (variant === "done" && window.craixCelebrate) window.craixCelebrate("identificacion", "", "viewSpecies");
    if (!force && hero.dataset.key === key && hero.innerHTML) return;
    hero.dataset.key = key;
    const H = window.heroHTML;
    if (variant === "welcome") {
      hero.innerHTML = H({
        inner: true,
        title: "Prepara la identificación de especies",
        lead: crops ? `Hay <b>${window.fmtN(crops)}</b> recortes disponibles. Revise el país y el umbral antes de comenzar.`
          : "Cuando termine la revisión, aquí aparecerán los recortes para identificar.",
        steps: [["Configura el país y las cámaras"],
                ["Ejecuta la clasificación automática"]],
        button: `<button type="button" class="btn approve hero-btn" id="spHeroBtn" data-act="sp-start">Identificar especies</button>`
          + window.heroAct("Configurar país, umbral y cámaras", "sp-config"),
      });
    } else if (variant === "new") {
      // Llegaron camaras nuevas (procesadas y revisadas despues): no es «terminado», hay que identificarlas.
      const n = ready.reduce((k, c) => k + c.recortes - c.identificados, 0);
      hero.innerHTML = H({
        inner: true, done: `${window.fmtN(sm.total)} verificados`,
        title: "Hay recortes nuevos por identificar",
        lead: `<b>${window.fmtN(n)}</b> recortes de ${ready.map((c) => `<b>${esc(c.camara)}</b>`).join(", ")} ya pasaron la revisión y faltan por identificar.`,
        button: `<button type="button" class="btn approve hero-btn" data-act="sp-start">Identificar los nuevos</button>`
          + window.heroAct("Configurar", "sp-config")
          + window.heroAct("Ver el resumen", "sp-summary"),
      });
    } else if (variant === "waiting") {
      const n = waiting.reduce((k, c) => k + c.pendientes_revision, 0);
      hero.innerHTML = H({
        inner: true, done: `${window.fmtN(sm.total)} verificados`,
        title: "Faltan cámaras por revisar",
        lead: `${waiting.map((c) => `<b>${esc(c.camara)}</b>`).join(", ")} tiene${waiting.length === 1 ? "" : "n"} <b>${window.fmtN(n)}</b> archivo${n === 1 ? "" : "s"} por confirmar en <b>Revisar</b>. Al terminar, sus recortes se podrán identificar aquí.`,
        button: window.heroGo("Ir a Revisar", "viewReview") + window.heroAct("Ver el resumen", "sp-summary"),
      });
    } else if (variant === "done") {
      const nSp = new Set(sp.items.map((i) => i.final || i.prediction)       // como en Resumen: «sin identificar» no es un taxón
        .filter((t) => t && !["ninguno", "reino"].includes(t.nivel)).map((t) => t.etiqueta)).size;
      const extra = crops > ident ? crops - ident : 0;
      hero.innerHTML = H({
        inner: true, done: "Especies verificadas",
        title: "¿Continuamos con el resumen?",
        lead: `Usted verificó los <b>${window.fmtN(sm.total)}</b> individuos identificados.`
          + (extra ? ` Hay ${window.fmtN(extra)} recortes nuevos sin identificar: usa «Configurar identificación».` : ""),
        stats: [[window.fmtN(sm.aceptado), sm.aceptado === 1 ? "aceptado" : "aceptados"],
                [window.fmtN(sm.corregido), sm.corregido === 1 ? "corregido" : "corregidos"],
                [window.fmtN(nSp), nSp === 1 ? "taxón" : "taxones"]],
        button: window.heroGo("Continuar al Resumen", "viewSummary") + window.heroAct("Ver tabla", "sp-table"),
      });
    } else {
      hero.innerHTML = H({
        inner: true, done: "Al día con estos filtros",
        title: "Nada pendiente aquí",
        lead: `Quedan <b>${window.fmtN(pend)}</b> individuo${pend === 1 ? "" : "s"} por verificar con otros filtros.`,
        button: window.heroAct(`Ver los ${window.fmtN(pend)} pendientes`, "sp-pend", true),
      });
    }
  }

  const proposed = (it) => (it.status === "pendiente" && (sp.proposed || {})[it.id]) || null;

  // ---- media
  // «Video» (o «Foto» en imagenes) muestra el archivo completo con el recuadro del individuo encima, con la
  // especie predicha o la que se este eligiendo. Con «Aplicar a los N individuos» marcado, todos muestran esa
  // especie antes de guardar (vista previa); al desmarcar vuelven a su prediccion.
  const CB = window.CraixBoxes;
  const ov = { media: null, mediaTime: null, stop: null, trackFor: null, trackTimer: null };

  // Lleva el video al individuo: un poco antes de que aparezca o, si solo se tiene el recuadro del
  // recorte, justo a ese cuadro y en pausa para que se vea.
  function goTo(v, it, play = true) {
    if (sp.at && sp.at.id === it.id) {                     // un enlace del agente pidió ese instante
      v.pause(); v.currentTime = Math.min(sp.at.second, v.duration || sp.at.second); sp.at = null;
      return drawOverlay();
    }
    if (CB.onlyAtCrop(it) && it.fps) {
      v.pause();
      v.currentTime = Math.max(0, (it.frame_number - 1) / it.fps + 0.001);
    } else {
      v.currentTime = CB.startSecond(it, it.fps);
      if (play) v.play().catch(() => {});
    }
    drawOverlay();
  }

  function showMedia(it) {
    const box = $("spMedia");
    const full = !!it.video_id;
    const view = full ? sp.view : "crop";
    document.querySelectorAll("#spViewSeg button").forEach((b) => b.classList.toggle("on", b.dataset.v === view));
    $("spViewSeg").querySelector('[data-v="video"]').textContent = it.kind === "video" ? "Video" : "Foto";
    $("spOvToggles").hidden = view !== "video";
    sp.zoom = 1;
    box.classList.remove("zoomed");
    $("spZoomOut").hidden = $("spZoomIn").hidden = $("spZoomFit").hidden = view === "video";
    if (view === "video" && it.kind === "video") {
      $("spMediaCap").textContent = CB.onlyAtCrop(it)
        ? `Individuo ${it.animal}: recuadro del cuadro ${it.frame_number}`
        : `Individuo ${it.animal} · desde el segundo ${num(CB.startSecond(it, it.fps) + 0.3)}`;
      const same = box.querySelector(`video[data-vid="${CSS.escape(it.video_id)}"]`);
      if (same) {                      // mismo video: solo salta al individuo
        goTo(same, it);
      } else {
        if (ov.stop) ov.stop();
        box.innerHTML = `<video src="${fileUrl(it.video_id)}" data-vid="${esc(it.video_id)}" controls muted playsinline preload="auto"></video><canvas class="sp-overlay"></canvas>`;
        const v = box.querySelector("video");
        ov.media = v;
        v.addEventListener("loadedmetadata", () => goTo(v, current() || it), { once: true });
        ov.stop = CB.loop(v, (mt) => { ov.mediaTime = mt; drawOverlay(); });
      }
      if (!it.detailed) requestTrack(it);
    } else if (view === "video") {
      $("spMediaCap").textContent = `Foto completa · individuo ${it.animal}`;
      const same = box.querySelector(`img.sp-full[data-vid="${CSS.escape(it.video_id)}"]`);
      if (same) { drawOverlay(); return; }
      if (ov.stop) { ov.stop(); ov.stop = null; }
      box.innerHTML = `<img src="${fileUrl(it.video_id)}" data-vid="${esc(it.video_id)}" alt="Foto completa" class="sp-full"><canvas class="sp-overlay"></canvas>`;
      const img = box.querySelector("img");
      ov.media = img;
      img.addEventListener("load", drawOverlay, { once: true });
    } else {
      if (ov.stop) { ov.stop(); ov.stop = null; }
      ov.media = null;
      $("spMediaCap").textContent = `Recorte del individuo ${it.animal}`;
      box.innerHTML = `<img src="${fileUrl(it.crop)}" alt="Recorte del animal" class="sp-crop">`;
    }
  }
  const num = (v) => String(Math.round(v * 10) / 10).replace(".", ",");

  // ¿Esta activa la vista previa de «Aplicar a los N individuos»?
  const groupPreview = (it) => !!(it && sp.chosen && !$("spAllWrap").hidden && $("spAll").checked);

  function drawOverlay() {
    const it = current();
    const box = $("spMedia");
    const cv = box.querySelector("canvas.sp-overlay"), media = box.querySelector("video, img.sp-full");
    if (!it || !cv || !media) return;
    const isVideo = media.tagName === "VIDEO";
    const fr = isVideo ? CB.frameOf(media, it.fps, ov.mediaTime) : 0;
    const group = groupPreview(it);
    const here = sp.items.filter((i) => i.video_id === it.video_id), n = (a) => (here.length > 1 ? `${a.animal} · ` : "");
    const entries = here.map((a) => {
      const sel = a.id === it.id;
      const shownTaxon = sel || group ? (sp.chosen || a.final || a.prediction) : (a.final || proposed(a) || a.prediction);
      const changed = (sel || group) && sp.chosen && !(a.final && a.final.etiqueta === sp.chosen.etiqueta);
      const verified = a.status !== "pendiente" && !changed;
      const big = sel || group;
      return {
        b: isVideo ? CB.at(a, fr, a.fps, a.max_gap_frames) : a.bbox,
        col: CB.color(a.animal), sel, dim: !big, dashed: !verified, small: !big,
        text: big || sp.named === it.video_id ? `${n(a)}${taxName(shownTaxon)}${verified ? "  ✓" : ""}` : `${a.animal}`,
      };
    });
    CB.paint(cv, box, media, entries, { boxes: $("spShowBoxes").checked, labels: $("spShowLabels").checked });
  }
  new ResizeObserver(() => drawOverlay()).observe($("spMedia"));

  // Recorrido detallado (MegaDetector cuadro a cuadro, como en el Resumen): se pide al abrir el video y, cuando
  // esta listo, se actualizan las trayectorias sin reiniciar la reproduccion.
  async function requestTrack(it) {
    if (ov.trackFor === it.video_id) return;
    ov.trackFor = it.video_id;
    clearTimeout(ov.trackTimer);
    try { await api("/api/tracks/request", { method: "POST", body: { data_folder: folder(), ids: [it.video_id] } }); }
    catch (e) { return; }
    const vid = it.video_id;
    const tick = async () => {
      if (ov.trackFor !== vid) return;
      const st = await api(`/api/tracks/status?data_folder=${encodeURIComponent(folder())}&id=${encodeURIComponent(vid)}`).catch(() => null);
      if (!st || ov.trackFor !== vid) return;
      if (st.status === "listo") {
        const data = await api("/api/species/items", { method: "POST", body: { data_folder: folder() } }).catch(() => null);
        if (!data) return;
        const fresh = new Map(data.items.filter((x) => x.video_id === vid).map((x) => [x.id, x]));
        sp.items.forEach((x) => {
          const f = fresh.get(x.id);
          if (f) { x.trajectory = f.trajectory; x.detailed = f.detailed; x.max_gap_frames = f.max_gap_frames; }
        });
        drawOverlay();
        return;
      }
      if (st.status === "error") return;
      ov.trackTimer = setTimeout(tick, 800);
    };
    tick();
  }

  function zoom(f) {
    const img = $("spMedia").querySelector("img.sp-crop");
    if (!img) return;
    sp.zoom = f === 0 ? 1 : Math.min(4, Math.max(1, (sp.zoom || 1) * f));
    img.style.transform = sp.zoom > 1 ? `scale(${sp.zoom})` : "";
    $("spMedia").classList.toggle("zoomed", sp.zoom > 1);
  }


  // La prediccion del modelo (puede ser un genero, familia u orden que no esta en el top 5) se muestra arriba
  // de las sugerencias y se puede volver a elegir con un clic.
  function renderPred(it) {
    const box = $("spPred");
    const p = it.prediction;
    const inTop = p && it.top5.some((t) => t.etiqueta === p.etiqueta);
    if (it.source === "sin_identificar") {
      box.hidden = false;
      box.className = "sp-pred warn";
      box.innerHTML = `<b>Sin identificación de especie</b><small>Ninguna opción superó el umbral: elija una sugerencia o búsquela.</small>`;
      box.onclick = null;
      return;
    }
    if (!p || inTop) { box.hidden = true; box.onclick = null; return; }
    box.hidden = false;
    box.className = `sp-pred ${sp.chosen && sp.chosen.etiqueta === p.etiqueta ? "on" : ""}`;
    box.innerHTML = `<span>Predicción combinada</span><b>${esc(taxName(p))}</b> <i>${esc(LEVEL[p.nivel] || "")}</i>${it.score ? ` · <b>${pct(it.score)}</b>` : ""}`;
    box.onclick = () => setChosen(p, "modelo");
  }

  function fillSelect(it, chosen) {
    const opts = [];
    const seen = new Set();
    const add = (t, text, origin) => {
      if (!t || seen.has(t.etiqueta)) return;
      seen.add(t.etiqueta);
      opts.push({ t, text, origin });
    };
    if (it.prediction) add(it.prediction, `SpeciesNet: ${taxName(it.prediction)} (${LEVEL[it.prediction.nivel]})${it.score ? " · " + pct(it.score) : ""}`, "modelo");
    it.top5.forEach((t, k) => add(t, `${k + 1}. ${taxName(t)}${t.nombre_cientifico && t.nivel !== "ninguno" ? " — " + t.nombre_cientifico : ""} · ${pct(t.puntaje)}${t.en_pais ? "" : " · no esperada en " + countryName(it.country)}`, "top5"));
    if (chosen) add(chosen, `${taxName(chosen)}${chosen.nombre_cientifico ? " — " + chosen.nombre_cientifico : ""} (${LEVEL[chosen.nivel]})`, "busqueda");
    sp.options = opts;
    const idx = Math.max(0, opts.findIndex((o) => chosen && o.t.etiqueta === chosen.etiqueta));
    setChosen(opts[idx] ? opts[idx].t : null, opts[idx] ? opts[idx].origin : "");
  }

  function setChosen(t, origin) {
    sp.chosen = t; sp.origin = origin;
    const it = current();
    const fields = [["Clase", "clase"], ["Orden", "orden"], ["Familia", "familia"], ["Género", "genero"], ["Especie", "especie"]];
    const crumbs = !t ? [] : fields.map(([lbl, k]) => {
      let v = t[k] || "";
      if (k === "especie" && v) v = `${t.genero} ${v}`;
      return v ? `<span title="${lbl}">${esc(v.charAt(0).toUpperCase() + v.slice(1))}</span>` : "";
    }).filter(Boolean);
    $("spTax").innerHTML = !t ? "" : `<span class="lbl">Taxonomía</span>${crumbs.length ? crumbs.join('<i>›</i>') : '<span class="muted">sin taxonomía (no identificado)</span>'}`
      + (t.nombre_comun && t.nivel !== "ninguno" ? `<em>${esc(t.nombre_comun)}</em>` : "");
    const isPred = it && it.prediction && t && t.etiqueta === it.prediction.etiqueta;
    $("spChosen").innerHTML = t
      ? `${I("tag")}<b>${esc(taxName(t))}</b>${t.nombre_cientifico && t.nivel !== "ninguno" && t.nivel !== "reino" ? ` <i>${esc(t.nombre_cientifico)}</i>` : ""}`
        + ` <span class="lvl">${esc(LEVEL[t.nivel] || "")}</span>${isPred ? `<span class="src">predicción</span>` : `<span class="src man">elegida</span>`}`
      : `${I("tag")}<span class="muted">Elija una sugerencia o busque la especie</span>`;
    if (it) renderPred(it);
    const btn = $("spAccept");
    btn.disabled = !t || (t.nivel === "ninguno" && !asIs(it));
    const nAll = !$("spAllWrap").hidden && $("spAll").checked ? sp.items.filter((i) => it && i.video_id === it.video_id).length : 0;
    btn.innerHTML = `${I("check")}${asIs(it) ? "Está bien, seguir" : isPred ? "Aceptar predicción" : "Guardar corrección"}${nAll ? ` en los ${nAll}` : ""} <kbd>A</kbd>`;
    markChosenBar();
    drawOverlay();
    refreshIndPreview();
    btn.title = t && t.nivel === "ninguno" && isPred ? "El modelo no identificó el animal: elija una de las 5 opciones o escriba la especie" : "";
  }

  function markChosenBar() {
    const it = current();
    $("spBars").querySelectorAll("li").forEach((li) => {
      const t = it && it.top5[+li.dataset.k];
      li.classList.toggle("chosen", !!(t && sp.chosen && t.etiqueta === sp.chosen.etiqueta));
    });
    $("spLike").querySelectorAll("button").forEach((b) => b.classList.toggle("chosen", !!sp.chosen && sp.like[+b.dataset.i].etiqueta === sp.chosen.etiqueta));
  }

  // ------------------------------------------------------------ «Se parece a…»
  // Lo que una persona ya confirmó y más se parece a este recorte. Solo aparece si aporta algo: en lo pendiente y cuando dice algo distinto
  // de SpeciesNet. Al pasar por una foto se ve en grande junto al animal, para comparar.
  let likeTimer = null;
  function drawLike(it) {
    const box = $("spLike"), big = $("spLikeBig");
    clearTimeout(likeTimer); sp.like = []; box.hidden = big.hidden = true; box.replaceChildren();
    if (!it || it.status !== "pendiente") return;
    likeTimer = setTimeout(async () => {                       // al pasar rápido por la lista no se consulta cada recorte
      const r = await api("/api/species/similar", { method: "POST", body: { data_folder: folder(), id: it.id } }).catch(() => null);
      const found = (r && r.parecidos) || [];
      if (sp.selected !== it.id || !found.length || (it.prediction && found[0].etiqueta === it.prediction.etiqueta)) return;
      sp.like = found;
      // SpeciesNet no llegó a especie y esto se parece mucho: es la mejor pista que hay, va primero.
      const lead = found[0].parecido === "alto" && (!it.prediction || it.prediction.nivel !== "especie");
      $("spBars")[lead ? "before" : "after"](box); box.classList.toggle("lead", lead);
      box.innerHTML = `<h4>${lead ? "Mire primero: se parece mucho a lo ya confirmado" : "Se parece a lo ya confirmado"}</h4><div>${found.map((t, i) => `<button type="button" data-i="${i}" title="${esc(taxName(t))} · ${t.confirmados} ${t.confirmados === 1 ? "recorte confirmado" : "recortes confirmados"}">
        ${t.foto ? `<img src="/api/species/similar/foto?ref=${t.foto}" alt="">` : `<span class="no">${I("paw")}</span>`}
        <kbd>${i + 6}</kbd><b>${esc(taxName(t))}</b><small>${t.parecido === "alto" ? "muy parecido" : "algo parecido"}</small></button>`).join("")}</div>`;
      box.hidden = false;
      box.querySelectorAll("button").forEach((b) => {
        const t = found[+b.dataset.i];
        b.addEventListener("click", () => chooseLike(+b.dataset.i));
        if (!t.foto) return;
        const show = () => { big.querySelector("img").src = b.querySelector("img").src;
          big.querySelector("figcaption").textContent = `${taxName(t)} · ${t.camara}${t.revisor ? ` · confirmado por ${t.revisor}` : ""}`; big.hidden = false; };
        const hide = () => { big.hidden = true; };
        b.addEventListener("mouseenter", show); b.addEventListener("focus", show); b.addEventListener("mouseleave", hide); b.addEventListener("blur", hide);
      });
      markChosenBar();
    }, 120);
  }
  function chooseLike(i) {
    const it = current(), t = (sp.like || [])[i];
    if (!it || !t) return;
    fillSelect(it, t);
    setChosen(t, "parecido");
  }

  // ------------------------------------------------------------ confirmación rápida de lo que aceptó la IA
  const OK_GAP = 30 * 60000;
  // Una foto por visita (misma cámara y especie, con menos de 30 minutos entre fotos), si nadie ha confirmado otra de esa visita.
  function toConfirm() {
    const rows = sp.items.filter((i) => i.final && i.final.nivel === "especie" && i.timestamp)
      .sort((a, b) => a.camera.localeCompare(b.camera) || a.final.etiqueta.localeCompare(b.final.etiqueta) || a.timestamp.localeCompare(b.timestamp));
    const visits = []; let last = null;
    rows.forEach((i) => {
      const at = new Date(i.timestamp).getTime();
      if (last && last.cam === i.camera && last.sp === i.final.etiqueta && at - last.at <= OK_GAP) { last.rows.push(i); last.at = at; }
      else visits.push(last = { cam: i.camera, sp: i.final.etiqueta, at, rows: [i] });
    });
    const ai = (i) => (i.reviewer || "").startsWith("IA ·");
    return visits.filter((v) => v.rows.every(ai)).map((v) => v.rows.reduce((a, b) => ((b.score || 0) > (a.score || 0) ? b : a)));
  }
  function drawConfirmLink() {
    const n = toConfirm().length, b = $("spOkOpen");
    b.hidden = !n; b.textContent = `Confirmar lo que aceptó la IA (${n})`;
  }
  const quick = { list: [], at: 0, busy: false, changed: false };
  function openConfirm() {
    if (!reviewer()) return;
    Object.assign(quick, { list: toConfirm(), at: 0, changed: false });
    if (!quick.list.length) return;
    $("spOkDlg").showModal(); drawConfirm();
  }
  function drawConfirm() {
    const it = quick.list[quick.at];
    if (!it) { $("spOkDlg").close(); toast("Listo: ya vio todo lo que había aceptado la IA."); return; }
    $("spOkAsk").textContent = `¿Es ${taxName(it.final)}?`;
    $("spOkImg").src = fileUrl(it.crop);
    $("spOkInfo").textContent = `${quick.at + 1} de ${quick.list.length} · ${it.final.nombre_cientifico} · ${it.camera} · ${it.timestamp.replace("T", " ").slice(0, 16)}`;
    const nx = quick.list[quick.at + 1]; if (nx) new Image().src = fileUrl(nx.crop);
    $("spOkYes").focus();
  }
  async function answerConfirm(yes) {
    const it = quick.list[quick.at], who = reviewer();
    if (!it || !who || quick.busy) return;
    quick.busy = true;
    const request = yes ? { id: it.id, action: "corregir", label: it.final.etiqueta, origin: "confirmacion_rapida", comment: "", all_in_file: false, override: false }
      : { id: it.id, action: "reabrir", origin: "confirmacion_rapida" };
    try {
      const before = snapshot([it.id]);
      await api("/api/species/decision", { method: "POST", body: { data_folder: folder(), ...request, reviewer: who, seen: seenOf([it]) } });
      pushHistory({ type: "decide", request, before, label: `${yes ? "confirmar" : "reabrir"} ${taxName(it.final)} en ${it.video}` });
      quick.changed = true; quick.at++; drawConfirm();
    } catch (e) { toast(e.message, true); }
    finally { quick.busy = false; }
  }

  function chooseTop(k) {
    const it = current();
    if (!it || !it.top5[k]) return;
    setChosen(it.top5[k], "top5");
  }

  // ------------------------------------------------------------ busqueda manual
  let searchTimer = null;
  async function search() {
    const q = $("spSearch").value.trim();
    if (q.length < 2) { hideSuggest(); return; }
    const country = (current() || {}).country || $("spCountry").value;
    const res = await api(`/api/species/search?q=${encodeURIComponent(q)}&country=${country}`).catch(() => []);
    const ul = $("spSuggest");
    sp.suggest = res; sp.suggestIdx = 0;
    const addLi = `<li class="add" data-add="1">＋ Agregar «${esc(q)}» al diccionario de especies…</li>`;
    if (!res.length) {
      ul.innerHTML = `<li class="none">No está en la taxonomía de SpeciesNet ni en las agregadas.</li>` + addLi;
      ul.hidden = false;
      ul.querySelector("li.add").addEventListener("mousedown", (e) => { e.preventDefault(); openDictionary(q, true); });
      return;
    }
    ul.innerHTML = res.map((t, i) => `<li data-i="${i}" class="${i === 0 ? "on" : ""} ${t.en_pais ? "" : "out"}">
      <b>${esc(taxName(t))}</b> <i>${esc(t.nombre_cientifico)}</i>${t.origen === "agregada" ? `<span class="badge-o agregada">agregada</span>` : ""} <small>${LEVEL[t.nivel]}${t.en_pais ? "" : " · no esperada en " + esc(countryName(country))}</small></li>`).join("");
    ul.insertAdjacentHTML("beforeend", addLi);
    ul.hidden = false;
    ul.querySelectorAll("li[data-i]").forEach((li) => li.addEventListener("mousedown", (e) => { e.preventDefault(); pickSuggestion(+li.dataset.i); }));
    ul.querySelector("li.add").addEventListener("mousedown", (e) => { e.preventDefault(); openDictionary(q, true); });
  }
  function hideSuggest() { $("spSuggest").hidden = true; sp.suggest = []; }
  function pickSuggestion(i) {
    const t = (sp.suggest || [])[i];
    const it = current();
    if (!t || !it) return;
    fillSelect(it, t);
    setChosen(t, "busqueda");
    $("spSearch").value = "";
    hideSuggest();
  }

  // ------------------------------------------------------------ decisiones
  const seenOf = (items) => Object.fromEntries(items.map((i) => [i.id, i.version]));       // lo que esta pantalla muestra: si ya cambió, crAIX pregunta
  function reviewer() {
    const r = $("spReviewer").value.trim();
    if (!r) { $("spReviewer").classList.add("need"); $("spReviewer").focus(); toast("Escriba su nombre de revisor para registrar la verificación.", true); }
    return r;
  }

  // Repaso rápido: lo ya verificado que se deja igual no se vuelve a guardar; solo se pasa al siguiente.
  const asIs = (it) => !!(it && window.craixRepaso && window.craixRepaso.todo && it.status !== "pendiente" && it.final && sp.chosen
    && sp.chosen.etiqueta === it.final.etiqueta && ($("spAllWrap").hidden || !$("spAll").checked));
  function passed() { if (sp.filtered[sp.filtered.length - 1] === current()) window.craixRepaso.end(); else step(1); }

  async function save() {
    const it = current();
    if (!it || !sp.chosen || $("spAccept").disabled || sp.saving || (window.craixRepaso && window.craixRepaso.moving)) return;
    if (asIs(it) && !$("spComment").value.trim()) { passed(); return; }
    const last = window.craixRepaso && window.craixRepaso.todo && sp.filtered[sp.filtered.length - 1] === it;
    const who = reviewer(); if (!who) return;
    const isPred = it.prediction && sp.chosen.etiqueta === it.prediction.etiqueta;
    const all = !$("spAllWrap").hidden && $("spAll").checked;
    const idx = sp.filtered.findIndex((i) => i.id === it.id);
    // Con «todos», el siguiente es el primero de otro video (los de este quedan verificados).
    const rest = sp.filtered.slice(idx + 1).concat(sp.filtered.slice(0, idx).reverse());
    const next = (all ? rest.find((i) => i.video_id !== it.video_id) : (sp.filtered[idx + 1] || sp.filtered[idx - 1])) || {};
    $("spAccept").disabled = true; sp.saving = true;          // dos pulsaciones seguidas no guardan el recorte que sigue
    try {
      const request = { id: it.id, action: isPred ? "aceptar" : "corregir", label: sp.chosen.etiqueta,
        origin: isPred ? "modelo" : sp.origin, comment: $("spComment").value.trim(), all_in_file: all, override: all,
        suggested: it.status === "pendiente" ? sp.like.map((t) => t.etiqueta) : null };
      const touched = all ? sp.items.filter((i) => i.video_id === it.video_id && (i.id === it.id || i.status === "pendiente")).map((i) => i.id) : [it.id];
      const before = snapshot(touched);
      const r = await api("/api/species/decision", { method: "POST", body: { data_folder: folder(), ...request, reviewer: who,
        seen: seenOf(all ? sp.items.filter((i) => i.video_id === it.video_id) : [it]) } });
      pushHistory({ type: "decide", request, before, label: `${taxName(sp.chosen)} en ${all ? `${touched.length} individuos de ` : ""}${it.video}` });
      if (all) {
        toast(`${taxName(sp.chosen)} en ${r.applied} ${r.applied === 1 ? "individuo" : "individuos"} de ${it.video}`
          + (r.kept ? ` · ${r.kept} ya verificado${r.kept === 1 ? "" : "s"} con otra especie se dejó igual` : ""));
      } else toast(isPred ? `${taxName(sp.chosen)} aceptado` : `Corregido a ${taxName(sp.chosen)}`);
      await loadItems(true, last ? it.id : next.id || it.id);
      if (last) window.craixRepaso.end();
      listInView($("spList").querySelector("li.sel"), true);
    } catch (e) { toast(e.message, true); $("spAccept").disabled = false; }
    finally { sp.saving = false; }
  }

  function removeCurrent() { removeItem(current()); }

  async function removeItem(it) {
    if (!it) return;
    const who = reviewer(); if (!who) return;
    // se queda en el mismo video: el siguiente individuo de ese archivo, o el siguiente de la lista
    const same = sp.items.filter((i) => i.video_id === it.video_id && i.id !== it.id);
    const idx = sp.filtered.findIndex((i) => i.id === it.id);
    const next = (same.find((i) => i.animal > it.animal) || same[0] || sp.filtered[idx + 1] || sp.filtered[idx - 1] || {}).id;
    try {
      await api("/api/species/remove-animal", { method: "POST", body: { data_folder: folder(), id: it.id, reviewer: who, reason: "repetido o no es un animal", seen: seenOf([it]) } });
      pushHistory({ type: "remove", id: it.id, video_id: it.video_id, animal: it.animal, label: `quitar individuo ${it.animal} de ${it.video}` });
      toast(`Individuo ${it.animal} quitado de ${it.video} · Ctrl+Z para deshacer`);
      await loadStatus();
      await loadItems(true, next);
    } catch (e) { toast(e.message, true); }
  }

  // El video o la foto no tiene animales: sale de especies y queda en «sin animales» (Ctrl+Z lo devuelve con lo que ya tenia).
  async function discard() {
    const it = current();
    if (!it || !it.video_id || sp.saving || (window.craixRepaso && window.craixRepaso.moving)) return;
    const what = it.kind === "video" ? "el video" : "la foto";
    const n = sp.items.filter((i) => i.video_id === it.video_id).length;
    if (n > 1 && !confirm(`${it.video} tiene ${n} individuos y saldrían todos.\n\n¿Sacar ${what}? Para quitar solo uno, use la ✕ de la lista de individuos.`)) return;
    const who = reviewer(); if (!who) return;
    const idx = sp.filtered.findIndex((i) => i.id === it.id), other = (i) => i.video_id !== it.video_id;
    const after = sp.filtered.slice(idx + 1).find(other), next = after || sp.filtered.slice(0, idx).reverse().find(other);
    $("spDiscard").disabled = true; sp.saving = true;
    freeMedia();
    try {
      const r = await fileOut(it.video_id, who, $("spComment").value.trim());
      pushHistory({ type: "file", id: it.id, video_id: it.video_id, out_id: r.id, next: next && next.id, label: `sacar ${it.video}` });
      toast(`${it.video} pasó a «sin animales» · Ctrl+Z para deshacer`);
      await loadStatus();
      await loadItems(true, next && next.id);
      if (!after && window.craixRepaso && window.craixRepaso.todo) window.craixRepaso.end();
    } catch (e) { toast(e.message, true); showMedia(it); }
    finally { $("spDiscard").disabled = false; sp.saving = false; }
  }
  const fileOut = (id, who, reason = "") => api("/api/species/discard-file", { method: "POST", body: { data_folder: folder(), id, reviewer: who, reason,
    seen: seenOf(sp.items.filter((i) => i.video_id === id)) } });
  // Windows no deja mover un video que se está reproduciendo.
  function freeMedia() {
    const v = $("spMedia").querySelector("video");
    if (v) { v.pause(); v.removeAttribute("src"); v.load(); }
  }

  // ------------------------------------------------------------------ deshacer / rehacer (Ctrl+Z / Ctrl+Y)
  // Guarda lo que se hizo en esta sesion: quitar individuos y verificar especies (una a una, en todo el video
  // o en bloque). Deshacer deja cada recorte como estaba antes; rehacer lo vuelve a aplicar.
  const hist = { undo: [], redo: [], busy: false };
  function pushHistory(op) { hist.undo.push(op); hist.redo = []; updateHistory(); }
  function updateHistory() {
    const u = hist.undo[hist.undo.length - 1], r = hist.redo[hist.redo.length - 1];
    $("spUndo").disabled = !u || hist.busy;
    $("spRedo").disabled = !r || hist.busy;
    $("spUndo").title = u ? `Deshacer: ${u.label} (Ctrl+Z)` : "Nada para deshacer";
    $("spRedo").title = r ? `Rehacer: ${r.label} (Ctrl+Y)` : "Nada para rehacer";
  }
  function snapshot(ids) {
    return ids.map((id) => {
      const i = sp.items.find((x) => x.id === id);
      return { id, status: i ? i.status : "pendiente", label: i && i.final ? i.final.etiqueta : null,
               comment: i ? i.comment || "" : "", reviewer: i ? i.reviewer || "" : "", origin: i ? i.origin || "" : "" };
    });
  }
  async function decideRaw(body) {
    return api("/api/species/decision", { method: "POST", body: { data_folder: folder(), ...body,
      seen: seenOf(sp.items.filter((i) => i.id === body.id || (body.all_in_file && i.video_id === (sp.items.find((x) => x.id === body.id) || {}).video_id))) } });
  }
  async function applyOp(op, forward) {
    const who = reviewer(); if (!who) throw new Error("Escriba su nombre de revisor.");
    if (op.type === "remove") {
      if (forward) await api("/api/species/remove-animal", { method: "POST", body: { data_folder: folder(), id: op.id, reviewer: who, reason: "repetido o no es un animal", seen: seenOf(sp.items.filter((i) => i.id === op.id)) } });
      else await api("/api/species/restore-animal", { method: "POST", body: { data_folder: folder(), video_id: op.video_id, animal: op.animal, reviewer: who } });
      return forward ? null : op.id;
    }
    if (op.type === "file") {
      if (forward) { freeMedia(); op.out_id = (await fileOut(op.video_id, who)).id; return op.next; }
      op.video_id = (await api("/api/species/restore-file", { method: "POST", body: { data_folder: folder(), id: op.out_id, reviewer: who } })).id;
      return op.id;
    }
    if (forward) {
      if (op.type === "bulk") await api("/api/species/approve-many", { method: "POST", body: { data_folder: folder(), ids: op.before.map((b) => b.id), reviewer: who } });
      else await decideRaw({ ...op.request, reviewer: who });
      return op.request ? op.request.id : op.before[0].id;
    }
    for (const b of op.before) {             // deja cada recorte como estaba
      if (b.status === "pendiente") await decideRaw({ id: b.id, action: "reabrir", reviewer: who, restoring: true });
      else {                                 // lo que aceptó la IA o se aceptó en bloque vuelve a serlo: deshacer no es confirmarlo
        const ai = (b.reviewer || "").startsWith("IA ·"), unseen = ai || ["aceptacion_en_bloque", "recuperada", "propuesta_agente", "confirmacion_rapida"].includes(b.origin);
        await decideRaw({ id: b.id, action: "corregir", reviewer: ai ? b.reviewer : who, label: b.label, origin: unseen && b.origin ? b.origin : "deshacer", comment: b.comment, restoring: true });
      }
    }
    return op.before[0].id;
  }
  async function undo() {
    const op = hist.undo[hist.undo.length - 1];
    if (!op || hist.busy) return;
    hist.busy = true; updateHistory();
    try {
      const at = await applyOp(op, false);
      hist.undo.pop(); hist.redo.push(op);
      toast(`Deshecho: ${op.label}`);
      await loadStatus();
      await loadItems(true, at);
    } catch (e) { toast(e.message, true); }
    finally { hist.busy = false; updateHistory(); }
  }
  async function redo() {
    const op = hist.redo[hist.redo.length - 1];
    if (!op || hist.busy) return;
    hist.busy = true; updateHistory();
    try {
      const at = await applyOp(op, true);
      hist.redo.pop(); hist.undo.push(op);
      toast(`Rehecho: ${op.label}`);
      await loadStatus();
      await loadItems(true, at || undefined);
    } catch (e) { toast(e.message, true); }
    finally { hist.busy = false; updateHistory(); }
  }

  async function reopen() {
    const it = current(); if (!it || it.status === "pendiente") return;
    const who = reviewer(); if (!who) return;
    try {
      await api("/api/species/decision", { method: "POST", body: { data_folder: folder(), id: it.id, action: "reabrir", reviewer: who, seen: seenOf([it]) } });
      toast("Quedó pendiente otra vez");
      await loadItems(true, it.id);
    } catch (e) { toast(e.message, true); }
  }

  async function bulk() {
    const ids = sp.items.filter((i) => i.status === "pendiente").map((i) => i.id);
    if (!ids.length) return;
    const who = reviewer(); if (!who) return;
    const unid = sp.items.filter((i) => i.status === "pendiente" && i.source === "sin_identificar").length;
    if (!confirm(`¿Aceptar la predicción de SpeciesNet en los ${ids.length} recortes pendientes de la carpeta?`
      + (unid ? `\n\n${unid} quedarán como «Animal sin identificar» (verificado). Puede corregirlos después.` : ""))) return;
    try {
      const before = snapshot(ids);
      const r = await api("/api/species/approve-many", { method: "POST", body: { data_folder: folder(), ids, reviewer: who } });
      pushHistory({ type: "bulk", before, label: `aceptar ${ids.length} predicciones` });
      toast(`${r.approved} aceptados${r.skipped ? ` · ${r.skipped} omitidos` : ""}`);
      await loadItems(true);
    } catch (e) { toast(e.message, true); }
  }

  function exportCsv() { window.openTable("identificacion"); }

  function updateNav() {
    const idx = sp.filtered.findIndex((i) => i.id === sp.selected);
    const n = sp.filtered.length;
    $("spPos").textContent = idx >= 0 ? `${idx + 1} de ${n}` : (n ? `— de ${n}` : "");
    $("spPrev").disabled = idx <= 0;
    $("spNext").disabled = idx < 0 || idx >= n - 1;
    if (window.craixRepaso) window.craixRepaso.place();
  }
  function step(d) {
    const idx = sp.filtered.findIndex((i) => i.id === sp.selected);
    const t = sp.filtered[Math.min(Math.max(idx + d, 0), sp.filtered.length - 1)];
    if (t) select(t.id, "follow");
  }

  // ------------------------------------------------------------ diccionario de especies
  const dict = { origin: "todas", ranks: null, fromReview: false, timer: null };

  async function openDictionary(prefill = "", addMode = false) {
    hideSuggest();
    dict.fromReview = addMode && !!current();
    $("dictDialog").showModal();
    $("dictSearch").value = addMode ? "" : prefill;
    await loadRanks();
    if (addMode) showForm(prefill); else $("dictForm").hidden = true;
    loadDictionary();
  }

  async function loadRanks() {
    if (dict.ranks) return;
    dict.ranks = await api("/api/species/ranks");
    const opt = (arr) => arr.map((v) => `<option value="${esc(v)}">`).join("");
    $("dlClases").innerHTML = opt(dict.ranks.clases);
    $("dlOrdenes").innerHTML = opt(Object.keys(dict.ranks.ordenes).sort());
    $("dlFamilias").innerHTML = opt(Object.keys(dict.ranks.familias).sort());
    $("dlGeneros").innerHTML = opt(Object.keys(dict.ranks.generos).sort());
  }

  async function loadDictionary() {
    const q = $("dictSearch").value.trim();
    const r = await api(`/api/species/dictionary?q=${encodeURIComponent(q)}&origin=${dict.origin}`).catch((e) => { toast(e.message, true); return null; });
    if (!r) return;
    $("dictCount").textContent = `${r.total} especies${r.total > r.items.length ? ` (se muestran ${r.items.length}; afine la búsqueda)` : ""} · SpeciesNet: ${r.speciesnet} · agregadas: ${r.agregadas}`;
    const cls = (t) => [t.clase, t.orden, t.familia].filter(Boolean).map((v) => v.charAt(0).toUpperCase() + v.slice(1)).join(" › ");
    $("dictBody").innerHTML = r.items.map((t) => `<tr class="${t.origen}">
      <td><b>${esc(taxName(t))}</b></td>
      <td><i>${esc(t.nombre_cientifico)}</i></td>
      <td>${LEVEL[t.nivel] || ""}</td>
      <td>${esc(cls(t))}</td>
      <td><span class="badge-o ${t.origen}">${t.origen === "agregada" ? "Agregada" : "SpeciesNet"}</span>
        ${t.origen === "agregada" ? `<small>${esc(t.agregada_por)} · ${esc(t.fecha)}${t.nota ? ` · ${esc(t.nota)}` : ""}</small>` : ""}</td>
      <td>${t.origen === "agregada" ? `<button class="del" data-u="${esc(t.uuid)}" data-n="${esc(t.nombre_comun)}" title="Quitar del diccionario">Quitar</button>` : ""}</td>
    </tr>`).join("") || `<tr><td colspan="6" class="muted">Sin resultados.</td></tr>`;
    $("dictBody").querySelectorAll("button.del").forEach((b) => b.addEventListener("click", () => removeSpecies(b.dataset.u, b.dataset.n)));
  }

  function showForm(prefill = "") {
    const f = $("dictForm");
    f.reset();
    f.hidden = false;
    const words = prefill.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (words.length === 2 && dict.ranks && dict.ranks.generos[words[0]]) {
      f.genero.value = words[0]; f.especie.value = words[1]; fillParents();
    } else if (words.length === 1 && dict.ranks && dict.ranks.generos[words[0]]) {
      f.genero.value = words[0]; fillParents();
    } else if (prefill) {
      f.nombre_comun.value = prefill.trim().charAt(0).toUpperCase() + prefill.trim().slice(1);
    }
    (f.genero.value ? f.nombre_comun : f.genero).focus();
  }

  // Un genero, familia u orden conocido completa los niveles de arriba.
  function fillParents() {
    const f = $("dictForm"), r = dict.ranks;
    if (!r) return;
    const g = r.generos[f.genero.value.trim().toLowerCase()];
    if (g) { [f.clase.value, f.orden.value, f.familia.value] = g; return; }
    const fa = r.familias[f.familia.value.trim().toLowerCase()];
    if (fa) { [f.clase.value, f.orden.value] = fa; return; }
    const o = r.ordenes[f.orden.value.trim().toLowerCase()];
    if (o) f.clase.value = o;
  }

  async function saveSpecies(e) {
    e.preventDefault();
    const f = $("dictForm");
    const who = $("spReviewer").value.trim();
    if (!who) { toast("Escriba su nombre de revisor: queda registrado quién agregó la especie.", true); return; }
    const body = { reviewer: who };
    ["clase", "orden", "familia", "genero", "especie", "nombre_comun", "nota"].forEach((k) => (body[k] = f[k].value.trim()));
    try {
      const t = await api("/api/species/dictionary/add", { method: "POST", body });
      toast(`${t.nombre_comun} agregada al diccionario`);
      dict.ranks = null;
      f.hidden = true;
      $("dictSearch").value = t.nombre_comun;
      await loadDictionary();
      if (dict.fromReview && current()) {
        // vuelve a la verificacion con la especie nueva ya elegida
        $("dictDialog").close();
        $("spSearch").value = "";
        fillSelect(current(), t);
        setChosen(t, "busqueda");
      }
    } catch (err) { toast(err.message, true); }
  }

  async function removeSpecies(uuid, name) {
    if (!confirm(`¿Quitar «${name}» del diccionario?`)) return;
    const body = { uuid, data_folder: folder() };
    try {
      await api("/api/species/dictionary/delete", { method: "POST", body });
    } catch (err) {
      if (!/asignada/.test(err.message)) { toast(err.message, true); return; }
      if (!confirm(`${err.message} Esos recortes conservan su clasificación completa. ¿Quitarla igual del diccionario?`)) return;
      try { await api("/api/species/dictionary/delete", { method: "POST", body: { ...body, force: true } }); }
      catch (err2) { toast(err2.message, true); return; }
    }
    toast(`«${name}» se quitó del diccionario`);
    dict.ranks = null;
    loadDictionary();
  }

  // ------------------------------------------------------------ eventos
  $("spThreshold").addEventListener("change", savePrefs);
  $("spThreshold").addEventListener("input", () => { showThreshold(); store.set("craix.sp.threshold", $("spThreshold").value); updateStart(); });
  $("spCountry").addEventListener("change", () => { store.set("craix.sp.country", $("spCountry").value); savePrefs(); updateStart(); });
  $("spCountryBtn").addEventListener("click", () => ($("spCountryPop").hidden ? openCountry() : closeCountry()));
  $("spCountrySearch").addEventListener("input", renderCountryList);
  $("spCountrySearch").addEventListener("keydown", (e) => {
    const n = (sp.countryList || []).length;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      sp.countryIdx = Math.min(Math.max(sp.countryIdx + (e.key === "ArrowDown" ? 1 : -1), 0), n - 1);
      $("spCountryList").querySelectorAll("li[data-i]").forEach((li) => li.classList.toggle("on", +li.dataset.i === sp.countryIdx));
      const on = $("spCountryList").querySelector("li.on"); if (on) on.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") { e.preventDefault(); pickCountry(sp.countryIdx); }
    else if (e.key === "Escape") { e.preventDefault(); closeCountry(); $("spCountryBtn").focus(); }
  });
  document.addEventListener("mousedown", (e) => { if (!$("spCountryPick").contains(e.target)) closeCountry(); });
  $("spDictBtn").addEventListener("click", () => openDictionary("", false));
  $("spAddBtn").addEventListener("mousedown", (e) => e.preventDefault());
  $("spAddBtn").addEventListener("click", () => { hideSuggest(); openDictionary($("spSearch").value.trim(), true); });
  // Solo un clic del usuario en la cabecera cuenta como preferencia (no el plegado automatico).
  const openCfg = () => { if (!$("spConfigDlg").open) $("spConfigDlg").showModal(); };
  $("spCfgChip").addEventListener("click", openCfg);
  $("spCfgClose").addEventListener("click", () => $("spConfigDlg").close());
  $("dictClose").addEventListener("click", () => $("dictDialog").close());
  $("dictNew").addEventListener("click", () => showForm($("dictSearch").value));
  $("dictCancel").addEventListener("click", () => { $("dictForm").hidden = true; });
  $("dictForm").addEventListener("submit", saveSpecies);
  ["genero", "familia", "orden"].forEach((k) => $("dictForm")[k].addEventListener("change", fillParents));
  $("dictSearch").addEventListener("input", () => { clearTimeout(dict.timer); dict.timer = setTimeout(loadDictionary, 200); });
  document.querySelectorAll("#dictFilter button").forEach((b) => b.addEventListener("click", () => {
    dict.origin = b.dataset.v;
    document.querySelectorAll("#dictFilter button").forEach((x) => x.classList.toggle("on", x === b));
    loadDictionary();
  }));
  $("spStart").addEventListener("click", () => start());
  $("spCfgDone").addEventListener("click", () => $("spConfigDlg").close());
  $("spApply").addEventListener("click", applyParams);
  $("spRedo").addEventListener("click", () => { $("spOther").hidden = true; start(true); });
  $("spViews").addEventListener("change", async () => {
    try { await api("/api/species/preferencias", { method: "POST", body: { country: $("spCountry").value, threshold: parseFloat($("spThreshold").value), views: +$("spViews").value } }); sp.cfg.views = +$("spViews").value; await loadStatus(); }
    catch (e) { $("spViews").value = sp.cfg.views; toast(e.message, true); }
  });
  $("spCancel").addEventListener("click", () => api("/api/species/cancel", { method: "POST" }));
  $("spRefresh").addEventListener("click", (e) => { spin(e.currentTarget); refresh(); });
  $("spStatusFilter").addEventListener("change", () => applyFilters(sp.selected));
  $("spCameraFilter").addEventListener("change", () => applyFilters(sp.selected));

  $("spSearch").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(search, 180); });
  $("spSearch").addEventListener("blur", () => setTimeout(hideSuggest, 150));
  $("spSearch").addEventListener("keydown", (e) => {
    const ul = $("spSuggest");
    if (ul.hidden || !sp.suggest || !sp.suggest.length) { if (e.key === "Escape") e.target.blur(); return; }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      sp.suggestIdx = Math.min(Math.max(sp.suggestIdx + (e.key === "ArrowDown" ? 1 : -1), 0), sp.suggest.length - 1);
      ul.querySelectorAll("li[data-i]").forEach((li) => li.classList.toggle("on", +li.dataset.i === sp.suggestIdx));
    } else if (e.key === "Enter") { e.preventDefault(); pickSuggestion(sp.suggestIdx); }
    else if (e.key === "Escape") { hideSuggest(); }
  });
  $("spAccept").addEventListener("click", save);
  $("spAll").addEventListener("change", () => { $("spAllWrap").classList.toggle("on", $("spAll").checked); $("spAll").blur(); });
  $("spReopen").addEventListener("click", reopen);
  $("spDiscard").addEventListener("click", (e) => { e.currentTarget.blur(); discard(); });
  $("spPrev").addEventListener("click", (e) => { step(-1); e.currentTarget.blur(); });
  $("spNext").addEventListener("click", (e) => { step(1); e.currentTarget.blur(); });
  $("spBulk").addEventListener("click", bulk);
  $("spExport").addEventListener("click", exportCsv);
  $("spTrace").addEventListener("click", () => window.traceView.abrir({ fase: "especies" }));
  $("spOkOpen").addEventListener("click", openConfirm);
  $("spOkClose").addEventListener("click", () => $("spOkDlg").close());
  $("spOkYes").addEventListener("click", () => answerConfirm(true));
  $("spOkNo").addEventListener("click", () => answerConfirm(false));
  $("spOkSkip").addEventListener("click", () => { if (!quick.busy) { quick.at++; drawConfirm(); } });
  $("spOkDlg").addEventListener("close", () => { if (quick.changed) { quick.changed = false; loadItems(true); } });
  $("spOkDlg").addEventListener("keydown", (e) => {
    const b = { s: "spOkYes", n: "spOkNo", arrowright: "spOkSkip" }[e.key.toLowerCase()];
    if (b && !e.repeat && !e.ctrlKey && !e.metaKey) { e.preventDefault(); $(b).click(); }
  });
  $("dictXlsx").addEventListener("click", () => window.downloadTable("diccionario", "xlsx"));
  $("dictCsv").addEventListener("click", () => window.downloadTable("diccionario", "csv"));
  $("nextFromSpecies").addEventListener("click", () => showView("viewSummary"));
  $("spUndo").addEventListener("click", (e) => { undo(); e.currentTarget.blur(); });
  $("spZoomIn").addEventListener("click", () => zoom(1.4));
  $("spZoomOut").addEventListener("click", () => zoom(1 / 1.4));
  $("spZoomFit").addEventListener("click", () => zoom(0));
  $("spFull").addEventListener("click", () => {
    const m = $("spMedia").querySelector("video, img");
    if (m && m.requestFullscreen) m.requestFullscreen().catch(() => {});
  });
  $("spOnlyPend").addEventListener("change", () => { const it = current(); if (it) renderIndividuals(it); });
  $("spHero").addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    if (b.dataset.act === "sp-config") openCfg();
    if (b.dataset.act === "sp-start") {
      // Identificar directamente con la configuracion actual; si falta algo, se abre la configuracion.
      if (!$("spStart").disabled) start(); else { openCfg(); toast($("spStart").textContent); }
    }
    if (b.dataset.act === "sp-table") exportCsv();
    if (b.dataset.act === "sp-summary") showView("viewSummary");
    if (b.dataset.act === "sp-pend") {
      $("spStatusFilter").value = "pendiente"; $("spCameraFilter").value = "";
      applyFilters();
    }
  });
  $("spAll").addEventListener("change", () => { if (sp.chosen) setChosen(sp.chosen, sp.origin); else { drawOverlay(); refreshIndPreview(); } });
  ["spShowBoxes", "spShowLabels"].forEach((id) => {
    const k = id === "spShowBoxes" ? "boxes" : "labels";
    $(id).checked = CB.pref.get(k);
    $(id).addEventListener("change", (e) => { CB.pref.set(k, e.target.checked); drawOverlay(); e.target.blur(); });
  });
  $("spRedo").addEventListener("click", (e) => { redo(); e.currentTarget.blur(); });
  $("spReviewer").addEventListener("input", (e) => {
    e.target.classList.remove("need");
    store.set("craix.reviewer", e.target.value.trim());
    if ($("reviewerInput")) $("reviewerInput").value = e.target.value;
  });
  document.querySelectorAll("#spViewSeg button").forEach((b) => b.addEventListener("click", () => {
    sp.view = b.dataset.v; store.set("craix.sp.view", sp.view);
    const it = current(); if (it) showMedia(it); b.blur();
  }));

  document.addEventListener("keydown", (e) => {
    if (currentView !== "viewSpecies" || document.querySelector("dialog[open]")) return;
    const tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "select" || tag === "textarea") return;
    const k = e.key.toLowerCase();
    const it = current();
    const onVideo = (e.target.tagName || "").toLowerCase() === "video";
    if (k === "arrowdown" || k === "j" || (k === "arrowright" && !onVideo)) { e.preventDefault(); step(1); }
    else if (k === "arrowup" || k === "k" || (k === "arrowleft" && !onVideo)) { e.preventDefault(); step(-1); }
    else if (["1", "2", "3", "4", "5"].includes(k)) { e.preventDefault(); chooseTop(+k - 1); }
    else if (["6", "7", "8"].includes(k)) { e.preventDefault(); chooseLike(+k - 6); }
    else if (k === "a" || k === "enter") { e.preventDefault(); save(); }
    else if (k === "r" && it && it.status !== "pendiente") { e.preventDefault(); reopen(); }
    else if (k === "x" && !e.ctrlKey && !e.metaKey && !e.repeat) { e.preventDefault(); discard(); }
    else if (k === "/") { e.preventDefault(); $("spSearch").focus(); }
    else if ((e.ctrlKey || e.metaKey) && (k === "y" || (k === "z" && e.shiftKey))) { e.preventDefault(); redo(); }
    else if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); undo(); }
    else if (k === "t" && !$("spAllWrap").hidden) { e.preventDefault(); $("spAll").click(); }
  });

  async function open() {
    try {
      await loadConfig();
      if (!sp.loaded) { sp.loaded = true; }
      $("spReviewer").value = store.get("craix.reviewer") || $("spReviewer").value;
      await loadStatus();
      await loadItems(true);
    } catch (e) { toast(e.message, true); }
  }
  async function refresh() { try { await loadStatus(); await loadItems(true); } catch (e) { /* silencioso */ } }

  // Recorte que mira el agente: se muestra como si la persona lo hubiera elegido.
  async function show(id) {
    if (!sp.items.some((i) => i.id === id)) await loadItems(true);
    const it = sp.items.find((i) => i.id === id);
    if (!it || sp.selected === id) return;
    if (!sp.filtered.some((i) => i.id === id)) { $("spStatusFilter").value = "todos"; $("spCameraFilter").value = ""; applyFilters(id); }
    else select(id, "follow");
  }

  // Enlace de una propuesta: el video con el recuadro, que ya dice la especie propuesta (sin guardar nada). Falso si ese recorte no está identificado.
  async function visit(d) {
    const id = String(d.recorte || d.id || "").replaceAll("\\", "/");
    if (!d.recorte && !/\/ROI_/i.test(id)) return false;
    if (sp.pendFolder !== folder() || !sp.items.some((i) => i.id === id)) await loadItems(true);      // dos campañas pueden tener el mismo archivo
    const it = sp.items.find((i) => i.id === id);
    if (!it) return false;
    sp.named = null;
    sp.proposed = d.especie ? Object.fromEntries([id, ...(d.recortes || [])].map((c) => [c, d.especie])) : {};
    const second = d.segundo != null ? d.segundo : it.second;
    sp.at = it.kind === "video" && second != null ? { id, second } : null;
    if (it.video_id && sp.view !== "video") { sp.view = "video"; store.set("craix.sp.view", "video"); }
    if (currentView !== "viewSpecies") showView("viewSpecies", true);
    if (sp.selected === id) select(id, "follow"); else await show(id);
    return true;
  }

  // Enlace a un video o foto (no a un recorte): si alguno de sus animales ya tiene especie, se abre aquí con el nombre en el recuadro.
  // Con varios, el que se nombra junto al enlace; si no, el más cercano al instante pedido. Falso si nadie tiene especie todavía.
  async function visitFile(id, d) {
    const mine = () => sp.items.filter((i) => { const t = i.final || i.prediction; return i.video_id === id && t && ![BLANK, VEHICLE].includes(t.uuid) && !["ninguno", "reino"].includes(t.nivel); });
    if (sp.pendFolder !== folder() || !mine().length) await loadItems(true);
    const plain = (x) => String(x || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    const said = [plain(d.texto), plain(d.mensaje)];
    const names = (i) => { const t = i.final || i.prediction, com = plain(t.nombre_comun), sci = plain(t.nombre_cientifico);
      const n = said.findIndex((x) => (com && x.includes(com)) || (sci && x.includes(sci))); return n < 0 ? 2 : n; };
    const far = (i) => (d.segundo != null && i.second != null ? Math.abs(i.second - d.segundo) : d.cuadro ? Math.abs((i.frame_number || 0) - d.cuadro) : 0);
    const best = mine().sort((a, b) => names(a) - names(b) || far(a) - far(b) || (a.status === "pendiente") - (b.status === "pendiente") || (b.score || 0) - (a.score || 0))[0];
    if (!best || !(await visit({ recorte: best.id, segundo: d.segundo }))) return false;
    sp.named = id; drawOverlay();
    return true;
  }

  // Repaso rápido: todas las especies, desde la primera de la lista.
  function all() { $("spStatusFilter").value = "todos"; $("spCameraFilter").value = ""; }
  async function first() {
    await loadItems(true);
    if (!sp.items.length) return false;
    if (currentView !== "viewSpecies") showView("viewSpecies", true);
    all(); sp.selected = null;
    applyFilters(sp.items[0].id); $("spList").scrollTop = 0;
    return true;
  }
  const place = () => ({ id: sp.selected, i: sp.filtered.findIndex((i) => i.id === sp.selected), n: sp.filtered.length });
  function leave() { if (!sp.items.length) return; $("spStatusFilter").value = "pendiente"; applyFilters(sp.selected); }

  window.speciesView = { now: () => (current() || {}).video_id, open, refresh, show, visit, visitFile, all, first, place, leave, config: () => config().catch(() => {}), marks: () => { if (sp.loaded && current()) renderIndividuals(current()); } };
})();
